"""Audio: clean the voice, assemble the cut, add sound design and music, master to -14 LUFS / -1 dBTP."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from .media import write_wav
from .util import log, run

SR = 48000


def voice_chain(denoise: str = "light") -> str:
    nr = {"off": "", "light": "afftdn=nr=10:nf=-50:tn=1,", "strong": "afftdn=nr=18:nf=-42:tn=1,"}.get(denoise, "")
    # high-pass rumble, denoise, gentle presence lift, de-ess, compress
    return (f"highpass=f=80,{nr}equalizer=f=200:t=q:w=1:g=-1.5,equalizer=f=3500:t=q:w=1.2:g=2,"
            f"deesser=i=0.35,acompressor=threshold=-20dB:ratio=3:attack=6:release=120:makeup=3")


def assemble(voice: np.ndarray, segs: list[dict], fps: int) -> np.ndarray:
    """Concatenate source ranges, exact to the video frame grid, with short fades at every cut (no clicks)."""
    fade = int(SR * 0.012)
    ramp = np.sin(np.linspace(0, np.pi / 2, fade, dtype=np.float32)) ** 2
    parts = []
    for s in segs:
        n = int(round((s["src_end"] - s["src"]) * fps)) * SR // fps
        a = int(round(s["src"] * SR))
        chunk = voice[a:a + n].copy()
        if len(chunk) < n:
            chunk = np.pad(chunk, (0, n - len(chunk)))
        chunk[:fade] *= ramp
        chunk[-fade:] *= ramp[::-1]
        parts.append(chunk)
    return np.concatenate(parts) if parts else np.zeros(SR, np.float32)


# --------------------------------------------------------------------------- synthesized sound effects (no licences)

def _whoosh(dur=0.42, seed=1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * dur)
    noise = rng.standard_normal(n).astype(np.float32)
    t = np.linspace(0, 1, n, dtype=np.float32)
    # band-pass sweep: one-pole filters with a moving cutoff
    out = np.zeros(n, np.float32)
    lp = hp = 0.0
    for i in range(n):
        fc = 300 + 4200 * max(0.0, float(np.sin(np.pi * t[i]))) ** 1.5
        a = 1 - np.exp(-2 * np.pi * fc / SR)
        lp += a * (noise[i] - lp)
        b = 1 - np.exp(-2 * np.pi * 150 / SR)
        hp += b * (lp - hp)
        out[i] = lp - hp
    env = np.sin(np.pi * t) ** 2 * (1 - 0.3 * t)
    out *= env
    return out / (np.abs(out).max() + 1e-9) * 0.5


def _pop(dur=0.09) -> np.ndarray:
    n = int(SR * dur)
    t = np.arange(n) / SR
    f = 900 * np.exp(-t * 30) + 380
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t * 55)
    s[: int(SR * 0.002)] *= np.linspace(0, 1, int(SR * 0.002))
    return (s / np.abs(s).max() * 0.5).astype(np.float32)


def sfx_track(cues: list[dict], total: float) -> np.ndarray:
    out = np.zeros(int(total * SR) + SR, np.float32)
    lib = {"whoosh": [_whoosh(seed=s) for s in (1, 2, 3)], "pop": [_pop()]}
    gain = {"whoosh": 10 ** (-20 / 20), "pop": 10 ** (-24 / 20)}  # well under the voice
    count = {}
    for c in cues:
        k = c["kind"]
        clips = lib.get(k)
        if not clips:
            continue
        snd = clips[count.get(k, 0) % len(clips)] * gain[k]
        count[k] = count.get(k, 0) + 1
        # the whoosh peaks in its middle: centre it on the cut
        a = int((c["t"] - (len(snd) / SR / 2 if k == "whoosh" else 0)) * SR)
        a = max(0, a)
        b = min(len(out), a + len(snd))
        out[a:b] += snd[: b - a]
    return out[: int(total * SR)]


# --------------------------------------------------------------------------- mix + master

def mix(work: Path, voice_cut: np.ndarray, sfx: np.ndarray | None, music: Path | None, music_db: float,
        total: float, out_wav: Path) -> dict:
    write_wav(work / "voice_cut.wav", voice_cut, SR)
    inputs = ["-i", "voice_cut.wav"]
    chains = ["[0:a]aformat=sample_rates=48000:channel_layouts=mono[v]"]
    mixins = ["[v]"]
    idx = 1
    if sfx is not None and np.abs(sfx).max() > 0:
        write_wav(work / "sfx.wav", sfx, SR)
        inputs += ["-i", "sfx.wav"]
        chains.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=mono[s]")
        mixins.append("[s]")
        idx += 1
    if music and music.exists():
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        chains[0] = "[0:a]aformat=sample_rates=48000:channel_layouts=mono,asplit[v][vk]"
        chains.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=mono,volume={music_db}dB,atrim=0:{total:.3f},"
                      f"afade=t=in:d=0.6,afade=t=out:st={max(0, total - 1.8):.3f}:d=1.8[m0];"
                      f"[m0][vk]sidechaincompress=threshold=0.03:ratio=8:attack=40:release=450[m]")
        mixins.append("[m]")
        idx += 1
    pre = ";".join(chains) + f";{''.join(mixins)}amix=inputs={len(mixins)}:normalize=0:duration=first,pan=stereo|c0=c0|c1=c0"
    gain, measured = 0.0, None
    for _ in range(3):
        # limit at 4x oversampling so inter-sample (true) peaks stay under -1 dBTP after the AAC encode
        chain = f"volume={gain:.2f}dB,aresample=192000,alimiter=limit=0.83:attack=3:release=60:level=false,aresample=48000"
        out = run(["ffmpeg", "-hide_banner", *inputs, "-filter_complex", f"{pre},{chain},ebur128=peak=true[a]",
                   "-map", "[a]", "-f", "null", "-"], cwd=work, capture=True)
        measured = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", out)[-1])
        if abs(measured + 14) < 0.3:
            break
        gain += -14.0 - measured
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", f"{pre},{chain},aresample=48000[a]", "-map", "[a]",
         "-t", f"{total:.3f}", "-c:a", "pcm_s16le", str(out_wav)], cwd=work)
    log(f"mixed audio at {measured:.1f} LUFS")
    return {"lufs": measured}
