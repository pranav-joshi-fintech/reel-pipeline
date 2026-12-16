"""Generate realistic test jobs: narration (Kokoro TTS) with deliberate mistakes, a screen recording of a scripted fake
desktop (Chrome via Playwright, frame-exact), a facecam, and instructions.

    python testgen/make.py <scenario|all> [--out jobs] [--face jobs/test reel/<clip>.mp4]

The facecam is the webcam region cut out of a real OBS recording (looped), so face detection and framing see a real
face; lips do not match the synthetic voice, which is fine for testing the editing.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from director.media import write_wav  # noqa: E402
from testgen.scenarios import SCENARIOS  # noqa: E402

SR = 24000


def tts(lines: list[dict], voice: str, speed: float) -> tuple[np.ndarray, list[dict]]:
    """Speak each beat; returns audio and the start/end time of every beat."""
    from kokoro_onnx import Kokoro
    k = Kokoro(str(ROOT / ".cache/kokoro/kokoro-v1.0.onnx"), str(ROOT / ".cache/kokoro/voices-v1.0.bin"))
    out, t, beats = [], 0.0, []
    rng = np.random.default_rng(7)
    for b in lines:
        if b.get("say"):
            a, sr = k.create(b["say"], voice=voice, speed=b.get("speed", speed), lang="en-us")
            assert sr == SR
            # trim the model's own leading/trailing silence so pauses are under our control
            nz = np.nonzero(np.abs(a) > 0.01)[0]
            a = a[max(0, nz[0] - 240): nz[-1] + 1200] if len(nz) else a
        else:
            a = np.zeros(0, np.float32)
        beats.append({"start": t, "end": t + len(a) / SR, **{k2: v for k2, v in b.items() if k2 != "say"}, "say": b.get("say", "")})
        out.append(a.astype(np.float32))
        t += len(a) / SR
        pause = b.get("pause", 0.35) + float(rng.uniform(-0.05, 0.08))
        out.append(np.zeros(int(pause * SR), np.float32))
        t += pause
    return np.concatenate(out), beats


def roomify(voice: np.ndarray, seed: int, noise_db: float = -52) -> np.ndarray:
    """A laptop-mic feel: slight hiss, a touch of hum, mild colour."""
    rng = np.random.default_rng(seed)
    n = len(voice)
    hiss = rng.standard_normal(n).astype(np.float32) * 10 ** (noise_db / 20)
    t = np.arange(n) / SR
    hum = (np.sin(2 * np.pi * 60 * t) * 10 ** ((noise_db - 6) / 20)).astype(np.float32)
    return voice * 0.8 + hiss + hum


def screen_actions(beats: list[dict]) -> list[dict]:
    """Beat-relative actions -> absolute times."""
    acts = []
    for b in beats:
        for a in b.get("do", []):
            a = dict(a)
            rel = a.pop("at", 0.0)
            a["t"] = round(b["start"] + (rel if rel >= 0 else (b["end"] - b["start"]) + rel), 3)
            if a.get("d") == "beat":
                a["d"] = max(0.3, b["end"] - a["t"] - 0.1)
            acts.append(a)
    acts.sort(key=lambda a: a["t"])
    return acts


def record_screen(scene: dict, duration: float, out: Path, size=(1920, 1080), fps=30) -> None:
    from playwright.sync_api import sync_playwright
    html = (ROOT / "testgen" / "desktop.html").as_uri()
    w, h = size
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg",
                           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", str(out)],
                          stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        page.goto(html)
        page.evaluate("s => window.setup(s)", scene)
        n = int(duration * fps)
        for i in range(n):
            page.evaluate(f"window.render({i / fps})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
        b.close()
    ff.stdin.close()
    ff.wait()


def facecam(src: Path, cam_rect: list, duration: float, out: Path, start: float = 4.0, end: float = 34.0) -> None:
    """Webcam region of a real recording, ping-pong looped to `duration`, as a 1280x720 'webcam' clip."""
    x, y, w, h = cam_rect
    seg = end - start
    loops = int(duration / (2 * seg)) + 1
    tmp = out.with_suffix(".pp.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(start), "-t", str(seg), "-i", str(src), "-filter_complex",
                    f"[0:v]crop={w}:{h}:{x}:{y},scale=1280:720:flags=lanczos,fps=30,split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0",
                    "-an", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", str(tmp)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", str(loops), "-i", str(tmp), "-t", f"{duration:.3f}",
                    "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-an", str(out)], check=True)
    tmp.unlink()


def mux(video: Path, wav: Path, out: Path, audio_delay: float = 0.0, extra_tracks: list[Path] = ()) -> None:
    args = ["ffmpeg", "-v", "error", "-y", "-i", str(video)]
    for t in extra_tracks:
        args += ["-i", str(t)]
    args += ["-itsoffset", f"{audio_delay:.3f}", "-i", str(wav)]
    maps = ["-map", "0:v"]
    for i in range(len(extra_tracks)):
        maps += ["-map", f"{i + 1}:a"]
    maps += ["-map", f"{len(extra_tracks) + 1}:a"]
    subprocess.run(args + maps + ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(out)], check=True)


def build(name: str, out_root: Path, face_src: Path, cam_rect: list) -> Path:
    sc = SCENARIOS[name]
    job = out_root / f"gen-{name}"
    job.mkdir(parents=True, exist_ok=True)
    print(f"== {name}: narration")
    voice, beats = tts(sc["beats"], sc.get("voice", "am_michael"), sc.get("speed", 1.0))
    dur = len(voice) / SR + 0.6
    voice = np.pad(voice, (0, int(0.6 * SR)))
    mic = roomify(voice, 1, sc.get("noise_db", -52))
    write_wav(job / "_mic.wav", mic, SR)
    (job / "_truth.json").write_text(json.dumps({"beats": beats, "duration": dur}, indent=1), encoding="utf-8")
    kind = sc["kind"]  # face+screen | combined | screen | face
    if kind != "face":
        scene = {**sc["scene"], "actions": screen_actions(beats)}
        print(f"== {name}: screen recording {dur:.1f}s")
        lead = sc.get("screen_lead", 1.7)  # the screen recorder started earlier than the camera
        sscene = {**scene, "actions": [{**a, "t": a["t"] + lead} for a in scene["actions"]]}
        record_screen(sscene, dur + lead, job / "_screen.mp4", tuple(sc.get("size", (1920, 1080))))
    if kind != "screen":
        print(f"== {name}: facecam")
        facecam(face_src, cam_rect, dur, job / "_face.mp4")
    if kind == "face+screen":
        mux(job / "_face.mp4", job / "_mic.wav", job / "facecam.mp4")
        # OBS: desktop audio track (silent) + a quieter copy of the mic, delayed by the lead
        quiet = job / "_mic_quiet.wav"
        write_wav(quiet, mic * 0.35, SR)
        silent = job / "_silent.wav"
        write_wav(silent, np.zeros(int((dur + lead) * SR), np.float32), SR)
        mux(job / "_screen.mp4", quiet, job / "screen-recording.mp4", audio_delay=lead, extra_tracks=[silent])
    elif kind == "combined":
        lead = sc.get("screen_lead", 1.7)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(job / "_screen.mp4"), "-itsoffset", f"{lead:.3f}",
                        "-i", str(job / "_face.mp4"), "-filter_complex",
                        "[1:v]scale=560:315[c];[0:v][c]overlay=W-w-40:H-h-90:eof_action=pass[v]", "-map", "[v]",
                        "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", str(job / "_comb.mp4")], check=True)
        mux(job / "_comb.mp4", job / "_mic.wav", job / "obs-capture.mp4", audio_delay=lead)
    elif kind == "screen":
        mux(job / "_screen.mp4", job / "_mic.wav", job / "screen.mp4", audio_delay=sc.get("screen_lead", 1.7))
    elif kind == "face":
        mux(job / "_face.mp4", job / "_mic.wav", job / "talking-head.mp4")
    (job / "instructions.txt").write_text(sc["instructions"].strip() + "\n", encoding="utf-8")
    for f in job.glob("_*"):
        if f.name != "_truth.json":
            f.unlink()
    print(f"== {name}: {job}")
    return job


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    ap.add_argument("--out", type=Path, default=ROOT / "jobs")
    ap.add_argument("--face", type=Path, default=next((ROOT / "jobs" / "test reel").glob("*.mp4"), None))
    ap.add_argument("--cam", default="1290,774,549,306")
    a = ap.parse_args()
    cam = [int(v) for v in a.cam.split(",")]
    names = list(SCENARIOS) if a.scenario == "all" else a.scenario.split(",")
    for n in names:
        build(n, a.out, a.face, cam)


if __name__ == "__main__":
    main()
