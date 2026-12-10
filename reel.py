"""Turn a folder of clips + plain-text instructions into a finished vertical reel.

    python reel.py <job folder> [--no-claude] [--model MODEL]

Pipeline (all local except the optional planning call):
  1. probe clips, pick the voice track, tell facecam from screen recording (face detection)
  2. sync clips by audio cross-correlation
  3. transcribe with faster-whisper (word timestamps, CUDA if available)
  4. ask Claude (`claude -p`, no tools) to turn instructions + transcript into an edit plan (JSON)
  5. cut silences/fillers on word boundaries, reframe to 9:16 (stack / pip / face / screen)
  6. audio: high-pass, denoise, compress, music ducking, two-pass loudnorm to -14 LUFS
  7. video: auto exposure/colour on the face, punch-ins on jump cuts, word-by-word captions
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
W, H, FPS, SR = 1080, 1920, 30, 48000
FILLERS = {"um", "uh", "erm", "uhm", "umm", "hmm", "mm", "ah"}


def log(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def run(cmd: list[str], cwd: Path | None = None, capture: bool = False) -> str:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr[-3000:]}")
    return p.stdout + (p.stderr if capture else "")


# --------------------------------------------------------------------------- probing

@dataclass
class Clip:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    audio_streams: list[int]
    voice_stream: int | None = None
    voice_level: float = -99.0
    role: str = "screen"           # "face", "screen" or "combined"
    face_box: tuple | None = None  # (x, y, w, h) in source pixels, median over samples
    cam_rect: tuple | None = None  # webcam overlay rectangle inside a combined recording
    offset: float = 0.0            # clip_time = master_time + offset
    luma: float = 0.45


def probe(path: Path) -> Clip:
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    audio = [i for i, s in enumerate(s for s in info["streams"] if s["codec_type"] == "audio")]
    clip = Clip(path, float(info["format"]["duration"]), int(v["width"]), int(v["height"]), fps, audio)
    if audio:
        # OBS writes several tracks, some silent: use the loudest one.
        args = ["ffmpeg", "-hide_banner", "-t", "120", "-i", str(path)]
        for i in audio:
            args += ["-map", f"0:a:{i}", "-af", "volumedetect", "-f", "null", "-"]
        out = run(args, capture=True)
        levels = [float(x) for x in re.findall(r"mean_volume: (-?[\d.]+) dB", out)]
        if levels:
            best = int(np.argmax(levels))
            clip.voice_stream, clip.voice_level = audio[best], levels[best]
    return clip


def sample_frames(clip: Clip, n: int, scale: int) -> list[np.ndarray]:
    """n evenly spaced grayscale frames, downscaled by `scale`."""
    import cv2
    cap = cv2.VideoCapture(str(clip.path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or int(clip.duration * clip.fps)
    frames = []
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int((k + 0.5) * total / n))
        ok, f = cap.read()
        if ok:
            frames.append(cv2.resize(f, (clip.width // scale, clip.height // scale), interpolation=cv2.INTER_AREA))
    cap.release()
    return frames


def analyse_faces(clip: Clip) -> None:
    import cv2
    frames = sample_frames(clip, 16, 1)
    if not frames:
        return
    det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    boxes = []
    for f in frames:
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        found = det.detectMultiScale(g, 1.1, 6, minSize=(max(40, clip.height // 25),) * 2)
        if len(found):
            boxes.append(max(found, key=lambda b: b[2] * b[3]))
    if len(boxes) >= max(3, len(frames) // 4):
        clip.face_box = tuple(int(v) for v in np.median(np.array(boxes), axis=0))
        x, y, w, h = clip.face_box
        clip.role = "face" if w / clip.width > 0.12 else "combined"
        face = np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[y:y + h, x:x + w] for f in frames])
        clip.luma = float(face.mean() / 255)
    if clip.role == "combined":
        clip.cam_rect = find_cam_rect(clip, frames)


def find_cam_rect(clip: Clip, frames: list[np.ndarray]) -> tuple:
    """A webcam overlay is the region that never stops changing (sensor noise, movement)."""
    import cv2
    s = 4
    g = np.stack([cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (clip.width // s, clip.height // s)).astype(np.float32)
                  for f in frames])
    moving = (np.abs(np.diff(g, axis=0)) > 2.5).mean(axis=0) > 0.6
    moving = cv2.morphologyEx(moving.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(moving)
    x, y, w, h = clip.face_box
    lab = labels[min((y + h // 2) // s, labels.shape[0] - 1), min((x + w // 2) // s, labels.shape[1] - 1)]
    if lab:
        rx, ry, rw, rh, _ = stats[lab]
        rect = (rx * s, ry * s, rw * s, rh * s)
        if rw * s >= w * 1.5 and rh * s >= h * 1.5:
            return rect
    return (max(0, x - w), max(0, y - h), min(clip.width, 3 * w), min(clip.height, 3 * h))


# --------------------------------------------------------------------------- audio helpers

def extract_audio(clip: Clip, out: Path, rate: int, filters: str = "") -> np.ndarray:
    af = ["-af", filters] if filters else []
    run(["ffmpeg", "-v", "error", "-y", "-i", str(clip.path), "-map", f"0:a:{clip.voice_stream}", "-ac", "1",
         "-ar", str(rate), *af, "-c:a", "pcm_s16le", str(out)])
    with wave.open(str(out)) as wf:
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def write_wav(path: Path, data: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.clip(data, -1, 1) * 32767).astype(np.int16).tobytes())


def find_offset(master: np.ndarray, other: np.ndarray, rate: int) -> float:
    """Seconds to add to master time to get the same moment in `other` (FFT cross-correlation of envelopes)."""
    def env(x):
        x = np.abs(x[: rate * 120])
        k = rate // 100
        return x[: len(x) // k * k].reshape(-1, k).mean(axis=1)
    a, b = env(master), env(other)
    a, b = a - a.mean(), b - b.mean()
    n = 1 << int(math.ceil(math.log2(len(a) + len(b))))
    corr = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
    lag = int(np.argmax(corr))
    if lag > n // 2:
        lag -= n
    return lag / 100


# --------------------------------------------------------------------------- transcription

def transcribe(wav: Path, prompt: str) -> list[dict]:
    try:
        import nvidia  # pip CUDA libs: make their DLLs visible to ctranslate2 on Windows
        for d in Path(list(nvidia.__path__)[0]).glob("*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    except Exception:
        pass
    from faster_whisper import WhisperModel
    with wave.open(str(wav)) as wf:  # pass samples directly: no PyAV decoding involved
        audio = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    try:
        model = WhisperModel("large-v3-turbo", device="cuda", compute_type="float16")
        log("Whisper large-v3-turbo on GPU")
        segs, _ = model.transcribe(audio, word_timestamps=True, initial_prompt=prompt or None, beam_size=5)
        segs = list(segs)
    except Exception as e:  # no usable GPU
        log(f"GPU transcription unavailable ({str(e).splitlines()[0][:80]}), using CPU")
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = model.transcribe(audio, word_timestamps=True, initial_prompt=prompt or None)
        segs = list(segs)
    del model
    words = []
    for s in segs:
        for w in s.words or []:
            if w.word.strip():
                words.append({"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)})
    return words


# --------------------------------------------------------------------------- planning (Claude)

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "layout": {"enum": ["stack", "pip", "face", "screen"]},
        "face_on": {"enum": ["top", "bottom"]},
        "keep": {"type": "array", "items": {"type": "object", "properties": {
            "start": {"type": "number"}, "end": {"type": "number"}}, "required": ["start", "end"]}},
        "max_pause": {"type": "number"},
        "remove_fillers": {"type": "boolean"},
        "captions": {"type": "boolean"},
        "caption_words": {"type": "integer"},
        "uppercase": {"type": "boolean"},
        "highlight_color": {"type": "string"},
        "key_terms": {"type": "array", "items": {"type": "string"}},
        "replacements": {"type": "object", "additionalProperties": {"type": "string"}},
        "title": {"type": "string"},
        "music": {"type": "string"},
        "music_db": {"type": "number"},
        "denoise": {"enum": ["off", "light", "strong"]},
        "brightness": {"type": "number"},
        "saturation": {"type": "number"},
        "punch_in": {"type": "boolean"},
        "screen_zoom": {"type": "number"},
        "roles": {"type": "object", "additionalProperties": {"enum": ["face", "screen"]}},
        "notes": {"type": "string"},
    },
    "required": ["layout", "keep", "notes"],
}

DEFAULTS = {
    "layout": "stack", "face_on": "bottom", "keep": [], "max_pause": 0.35, "remove_fillers": True,
    "captions": True, "caption_words": 3, "uppercase": True, "highlight_color": "#FFD400", "key_terms": [],
    "replacements": {}, "title": "", "music": "", "music_db": -22, "denoise": "light", "brightness": 0.0,
    "saturation": 1.08, "punch_in": True, "screen_zoom": 1.0, "roles": {}, "notes": "",
}

PLAN_PROMPT = """You are the editor of a short vertical reel (1080x1920). A script does the rendering; you only decide the edit.

Creator's instructions:
<<<
{instructions}
>>>

Clips (times in seconds of the master timeline; {master} carries the voice):
{clips}
Other files in the folder: {extras}

Transcript, one line per word: start end word
{transcript}

Return the edit plan as JSON:
- layout: "stack" (screen recording on top, face below; default when there is a face and a screen), "pip" (screen full frame, round face bubble), "face" (face only), "screen" (screen only).
- face_on: "bottom" (default) or "top" for stack.
- keep: ordered list of {{start, end}} ranges of the master timeline to use. Drop setup chatter, countdowns, "is this recording" talk, false starts and retakes (keep the LAST good take), tangents, and the sign-off/stop-recording tail, and anything the instructions say to cut. Put ranges out of order only if the instructions ask for a different hook. Cut on word boundaries (use the word start/end times). Pauses inside a range are removed automatically, so do not split ranges just to cut pauses.
- max_pause: longest silence to keep, seconds (0.25 tight, 0.35 normal, 0.6 relaxed).
- remove_fillers: drop um/uh.
- captions, caption_words (words on screen at once, 1-4), uppercase, highlight_color (hex, colour of the word being spoken).
- key_terms: words to show in a second accent colour every time (the important terms).
- replacements: map of misheard word -> correct spelling for captions (single words, as transcribed, case-insensitive).
- title: optional hook text shown for the first 3 seconds; empty unless asked for or clearly helpful.
- music: filename of a music file from the folder if the instructions want music, else "". music_db: music level under the voice (default -22).
- denoise: "off", "light" (default), "strong" (noisy room, fan, hum).
- brightness (-0.1..0.1, 0 = automatic exposure only), saturation (1.0 = none, default 1.08).
- punch_in: alternate zoom on cuts to hide jump cuts (default true).
- screen_zoom: 1.0 default; >1 zooms further into the busiest part of the screen, <1 shows more of it.
- roles: only if a clip's detected role is wrong, map filename -> "face" or "screen".
- notes: 2-5 short sentences: what you cut and why, and anything you could not do.
"""


def make_plan(job: Path, instructions: str, clips: list[Clip], master: Clip, words: list[dict],
              extras: list[str], use_claude: bool, model: str | None) -> dict:
    plan = dict(DEFAULTS)
    plan["keep"] = [{"start": 0.0, "end": master.duration}]
    music = [e for e in extras if Path(e).suffix.lower() in AUDIO_EXT]
    if not use_claude or not shutil.which("claude"):
        if use_claude:
            log("claude CLI not found: using defaults (no instruction-based cuts)")
        if music and re.search(r"music", instructions, re.I):
            plan["music"] = music[0]
        return plan
    clip_lines = "\n".join(
        f"- {c.path.name}: detected {c.role}, {c.width}x{c.height}, {c.duration:.1f}s, offset {c.offset:+.2f}s"
        for c in clips)
    transcript = "\n".join(f"{w['s']:.2f} {w['e']:.2f} {w['w']}" for w in words) or "(no speech)"
    prompt = PLAN_PROMPT.format(instructions=instructions.strip() or "(none: make a clean, tight reel)",
                                master=master.path.name, clips=clip_lines, extras=", ".join(extras) or "none",
                                transcript=transcript)
    cmd = ["claude", "-p", "--output-format", "json", "--tools", "", "--no-session-persistence",
           "--disable-slash-commands", "--strict-mcp-config", "--json-schema", json.dumps(PLAN_SCHEMA)]
    if model:
        cmd += ["--model", model]
    log("Planning the edit with Claude")
    p = subprocess.run(cmd, input=prompt, cwd=job, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        result = json.loads(p.stdout)
        if result.get("is_error"):
            raise RuntimeError(result.get("result"))
        got = result.get("structured_output")
        if got is None:
            text = result.get("result", "")
            got = json.loads(text[text.find("{"): text.rfind("}") + 1])
        plan.update({k: v for k, v in got.items() if v is not None})
    except Exception as e:
        log(f"Claude planning failed ({e or p.stderr[-300:]}), using defaults. If it is a login problem run: claude login")
    return plan


# --------------------------------------------------------------------------- cutting

def build_segments(plan: dict, words: list[dict], voice: np.ndarray, rate: int, duration: float) -> list[tuple]:
    """Ranges of master time to play, in order. Pauses longer than max_pause and filler words are cut."""
    hop = rate // 100
    rms = np.sqrt(np.mean(voice[: len(voice) // hop * hop].reshape(-1, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    floor = np.percentile(db, 15)
    loud = db > max(floor + 12, -50)

    def trim(s, e, ws, we):  # shrink silent edges to where there is sound, never into the words
        a, b = int(s * 100), int(e * 100)
        idx = np.nonzero(loud[a:b])[0]
        if not len(idx):
            return s, e
        return (max(s, min(ws - 0.04, (a + idx[0]) / 100 - 0.06)),
                min(e, max(we + 0.06, (a + idx[-1] + 1) / 100 + 0.12)))

    max_pause = float(plan["max_pause"])
    segments = []
    for r in plan["keep"]:
        ks, ke = max(0.0, float(r["start"])), min(duration, float(r["end"]))
        if ke - ks < 0.2:
            continue
        inside = [w for w in words if (w["s"] + w["e"]) / 2 >= ks and (w["s"] + w["e"]) / 2 <= ke]
        if plan["remove_fillers"]:
            inside = [w for w in inside if re.sub(r"[^a-z]", "", w["w"].lower()) not in FILLERS]
        if not inside:
            segments.append((ks, ke))
            continue
        run_s, run_e = inside[0]["s"], inside[0]["e"]
        for w in inside[1:]:
            if w["s"] - run_e > max_pause:
                segments.append(trim(max(ks, run_s - 0.15), min(ke, run_e + 0.25), run_s, run_e))
                run_s = w["s"]
            run_e = w["e"]
        segments.append(trim(max(ks, run_s - 0.15), min(ke, run_e + 0.25), run_s, run_e))
    # snap to the output frame grid so audio and video cut at identical points; merge overlaps
    out = []
    for s, e in segments:
        s, e = round(s * FPS) / FPS, round(e * FPS) / FPS
        if out and s <= out[-1][1] + 1e-6 and s >= out[-1][0]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        elif e - s >= 2 / FPS:
            out.append((s, e))
    return out


# --------------------------------------------------------------------------- framing

def activity_crop(clip: Clip, aspect: float, zoom: float, exclude: tuple | None) -> tuple:
    """Crop window (x, y, w, h) with the given aspect over the busiest part of a screen recording."""
    import cv2
    s = 8
    frames = sample_frames(clip, 12, s)
    gw, gh = clip.width // s, clip.height // s
    edges = np.zeros((gh, gw), np.float32)
    change = np.zeros((gh, gw), np.float32)
    prev = None
    for f in frames:
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
        edges += np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1))  # text/detail
        if prev is not None:
            change = np.maximum(change, np.abs(g - prev))  # typing, scrolling, cursor
        prev = g
    changed = cv2.dilate((change > 8).astype(np.uint8), np.ones((15, 15), np.uint8)).astype(np.float32)
    score = edges * (0.2 + changed) + 1e-3
    if exclude:
        x, y, w, h = (v // s for v in exclude)
        score[y:y + h, x:x + w] = 0
    # base window: as wide as the frame allows for this aspect, then zoom in (default ~60% width)
    cw = min(clip.width, clip.height * aspect) * min(1.0, 0.62 / max(zoom, 0.3) * (clip.width / max(clip.width, clip.height * aspect)))
    cw = max(cw, min(clip.width, 540))
    ch = cw / aspect
    if ch > clip.height:
        ch, cw = clip.height, clip.height * aspect
    ww, wh = max(1, int(cw / s)), max(1, int(ch / s))
    integ = cv2.integral(score)
    sums = integ[wh:, ww:] - integ[:-wh, ww:] - integ[wh:, :-ww] + integ[:-wh, :-ww]
    # many windows tie (a wide window covers everything busy); take the near-best one centred on the action
    ys, xs = np.mgrid[0:gh, 0:gw]
    cy, cx = (score * ys).sum() / score.sum(), (score * xs).sum() / score.sum()
    cand_y, cand_x = np.nonzero(sums >= 0.97 * sums.max())
    k = int(np.argmin((cand_y + wh / 2 - cy) ** 2 + (cand_x + ww / 2 - cx) ** 2))
    yy, xx = cand_y[k], cand_x[k]
    return even((xx * s, yy * s, cw, ch), clip)


def face_crop(clip: Clip, aspect: float, zoom: float = 1.0) -> tuple:
    bound = clip.cam_rect or (0, 0, clip.width, clip.height)
    bx, by, bw, bh = bound
    if clip.face_box is None:
        ch = min(bh, bw / aspect)
        return even((bx + (bw - ch * aspect) / 2, by + (bh - ch) / 2, ch * aspect, ch), clip)
    x, y, w, h = clip.face_box
    ch = min(bh, bw / aspect, h * (3.2 if clip.role == "face" else 2.6) / zoom)
    cw = ch * aspect
    cx, cy = x + w / 2, y + h * 0.55  # eyes a bit above centre
    left = min(max(cx - cw / 2, bx), bx + bw - cw)
    top = min(max(cy - ch / 2, by), by + bh - ch)
    return even((left, top, cw, ch), clip)


def even(r, clip: Clip) -> tuple:
    x, y, w, h = (int(round(v)) // 2 * 2 for v in r)
    w, h = min(w, clip.width - x), min(h, clip.height - y)
    return x, y, w, h


def color_filter(clip: Clip, plan: dict) -> str:
    # bring the face towards a mid exposure, gently; plus a small saturation lift
    gamma = 1.0
    if clip.face_box is not None:
        gamma = float(np.clip(math.log(0.5) / math.log(max(clip.luma, 0.05)), 0.75, 1.5)) if clip.luma < 0.4 or clip.luma > 0.62 else 1.0
    return (f"eq=gamma={gamma:.3f}:brightness={float(plan['brightness']):.3f}:contrast=1.04:"
            f"saturation={float(plan['saturation']):.3f}")


# --------------------------------------------------------------------------- captions

def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_color(hex_rgb: str) -> str:
    h = hex_rgb.lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = "FFD400"
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def remap_words(words: list[dict], segments: list[tuple]) -> list[dict]:
    out, t = [], 0.0
    for s, e in segments:
        for w in words:
            if s <= (w["s"] + w["e"]) / 2 <= e:
                out.append({"w": w["w"], "s": t + max(0, w["s"] - s), "e": t + min(e, w["e"]) - s})
        t += e - s
    return out


def write_ass(path: Path, words: list[dict], plan: dict, y_center: int, total: float) -> None:
    rep = {k.lower(): v for k, v in plan["replacements"].items()}
    keys = {re.sub(r"\W", "", k.lower()) for k in plan["key_terms"] for k in k.split()}
    hi, key = ass_color(plan["highlight_color"]), "&H0066FF66"
    toks = []
    for w in words:
        bare = re.sub(r"^\W+|\W+$", "", w["w"])
        if not bare or re.sub(r"[^a-z]", "", bare.lower()) in FILLERS and plan["remove_fillers"]:
            continue
        text = w["w"]
        for k, v in rep.items():
            if bare.lower() == k:
                text = text.replace(bare, v)
        text = text.rstrip(",.") if not text.endswith("?") else text
        toks.append({**w, "t": text.upper() if plan["uppercase"] else text,
                     "key": re.sub(r"\W", "", bare.lower()) in keys})
    n = max(1, min(4, int(plan["caption_words"])))
    groups, cur = [], []
    for t in toks:
        if cur and (len(cur) >= n or t["s"] - cur[-1]["e"] > 0.5 or re.search(r"[.?!,]$", cur[-1]["w"])):
            groups.append(cur)
            cur = []
        cur.append(t)
    if cur:
        groups.append(cur)
    lines = []
    for gi, g in enumerate(groups):
        g_end = min(g[-1]["e"] + 0.4, groups[gi + 1][0]["s"] if gi + 1 < len(groups) else total)
        for wi, w in enumerate(g):
            s = w["s"] if wi else g[0]["s"]
            e = g[wi + 1]["s"] if wi + 1 < len(g) else g_end
            if e - s < 0.02:
                continue
            parts = []
            for wj, o in enumerate(g):
                col = hi if wj == wi else (key if o["key"] else "&H00FFFFFF")
                pop = r"\t(0,80,\fscx108\fscy108)" if wj == wi else ""
                parts.append(f"{{\\c{col}{pop}}}{o['t']}")
            lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{{\\pos(540,{y_center})}}" + " ".join(parts))
    if plan["title"]:
        lines.append(f"Dialogue: 1,{ass_time(0)},{ass_time(min(3, total))},Title,,0,0,0,,{{\\fad(150,250)}}{plan['title']}")
    path.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Poppins ExtraBold,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1
Style: Title,Poppins ExtraBold,72,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,-1,0,0,0,100,100,0,0,3,18,0,8,80,80,140,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(lines) + "\n", encoding="utf-8")


def write_srt(path: Path, words: list[dict]) -> None:
    out, cur = [], []
    for w in words + [None]:
        if cur and (w is None or len(cur) >= 7 or re.search(r"[.?!]$", cur[-1]["w"])):
            out.append(f"{len(out) + 1}\n{srt_t(cur[0]['s'])} --> {srt_t(cur[-1]['e'])}\n{' '.join(x['w'] for x in cur)}\n")
            cur = []
        if w:
            cur.append(w)
    path.write_text("\n".join(out), encoding="utf-8")


def srt_t(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


# --------------------------------------------------------------------------- rendering

def render_segment(i: int, seg: tuple, panels: list[dict], work: Path) -> Path:
    """One cut segment, all panels composed to 1080x1920, video only."""
    s, e = seg
    dur = e - s
    args = ["ffmpeg", "-v", "error", "-y"]
    for p in panels:
        start = s + p["clip"].offset
        args += ["-ss", f"{max(0.0, start):.3f}", "-t", f"{dur + 0.5:.3f}", "-i", str(p["clip"].path)]
    chains = []
    for k, p in enumerate(panels):
        start = s + p["clip"].offset
        pad = f"tpad=start_duration={-start:.3f}:start_mode=clone," if start < 0 else ""
        x, y, w, h = p["crop"]
        if p.get("punch") and i % 2 == 1:  # zoom in ~10% around the face on every other cut
            nw, nh = int(w / 1.1) // 2 * 2, int(h / 1.1) // 2 * 2
            x, y, w, h = x + (w - nw) // 2, y + (h - nh) // 3, nw, nh
        f = f"[{k}:v]{pad}fps={FPS},crop={w}:{h}:{x}:{y},scale={p['w']}:{p['h']}:flags=lanczos,setsar=1"
        if p.get("color"):
            f += "," + p["color"]
        if p.get("mask"):  # round bubble for picture-in-picture
            r = p["w"] // 2
            f += f",format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='if(lte(hypot(X-{r},Y-{r}),{r}),255,0)'"
        chains.append(f + f"[p{k}]")
    base = "color=c=black:s=1080x1920:r=30[bg]"
    layer, prev = [base], "bg"
    for k, p in enumerate(panels):
        layer.append(f"[{prev}][p{k}]overlay={p['x']}:{p['y']}:shortest=1[l{k}]")
        prev = f"l{k}"
    n = round(dur * FPS)
    graph = ";".join(chains + layer) + f";[{prev}]trim=end_frame={n},setpts=PTS-STARTPTS[v]"
    out = work / f"seg{i:04d}.mkv"
    args += ["-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
             "-pix_fmt", "yuv420p", str(out)]
    run(args)
    return out


def build_panels(plan: dict, face: Clip | None, screen: Clip | None) -> tuple[list[dict], int]:
    """Panels to draw and the caption y position."""
    layout = plan["layout"]
    if face is None and screen is None:
        raise RuntimeError("no usable clips")
    if face is None:
        layout = "screen"
    if screen is None:
        layout = "face"
    zoom = float(plan["screen_zoom"])
    if layout == "stack":
        top_h = 960
        sp = {"clip": screen, "w": W, "h": top_h, "x": 0,
              "crop": activity_crop(screen, W / top_h, zoom, screen.cam_rect)}
        fp = {"clip": face, "w": W, "h": H - top_h, "x": 0, "crop": face_crop(face, W / (H - top_h)),
              "color": color_filter(face, plan), "punch": plan["punch_in"]}
        if plan["face_on"] == "top":
            fp["y"], sp["y"] = 0, H - top_h
        else:
            sp["y"], fp["y"] = 0, top_h
        return [sp, fp], top_h
    if layout == "pip":
        sp = {"clip": screen, "w": W, "h": H, "x": 0, "y": 0, "crop": activity_crop(screen, W / H, zoom * 0.7, screen.cam_rect)}
        fp = {"clip": face, "w": 400, "h": 400, "x": W - 440, "y": H - 700, "crop": face_crop(face, 1.0),
              "color": color_filter(face, plan), "mask": True}
        return [sp, fp], 1250
    if layout == "screen":
        return [{"clip": screen, "w": W, "h": H, "x": 0, "y": 0,
                 "crop": activity_crop(screen, W / H, zoom * 0.7, None)}], 1400
    c = face or screen
    return [{"clip": c, "w": W, "h": H, "x": 0, "y": 0, "crop": face_crop(c, W / H, 0.55),
             "color": color_filter(c, plan), "punch": plan["punch_in"]}], 1400


def audio_chain(plan: dict) -> str:
    nr = {"off": "", "light": "afftdn=nr=10:nf=-50:tn=1,", "strong": "afftdn=nr=20:nf=-40:tn=1,"}[plan.get("denoise", "light")]
    return f"highpass=f=80,{nr}acompressor=threshold=-22dB:ratio=3.5:attack=5:release=120:makeup=4"


def assemble_audio(voice: np.ndarray, segments: list[tuple], rate: int) -> np.ndarray:
    fade = int(rate * 0.012)
    ramp = np.linspace(0, 1, fade, dtype=np.float32)
    parts = []
    for s, e in segments:
        n = round((e - s) * FPS) * rate // FPS
        a = int(round(s * rate))
        chunk = voice[a:a + n].copy()
        if len(chunk) < n:
            chunk = np.pad(chunk, (0, n - len(chunk)))
        chunk[:fade] *= ramp
        chunk[-fade:] *= ramp[::-1]
        parts.append(chunk)
    return np.concatenate(parts) if parts else np.zeros(rate, np.float32)


def loudnorm_args(src: list[str], graph_pre: str, work: Path) -> str:
    """Gain to -14 LUFS integrated with a -1.5 dBTP limiter; measured twice because limiting costs loudness."""
    gain = 0.0
    for _ in range(3):
        chain = f"volume={gain:.2f}dB,alimiter=limit=0.84:attack=2:release=60:level=false"
        out = run(["ffmpeg", "-hide_banner", *src, "-filter_complex", f"{graph_pre},pan=stereo|c0=c0|c1=c0,{chain},ebur128[a]",
                   "-map", "[a]", "-f", "null", "-"], cwd=work, capture=True)
        measured = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", out)[-1])
        if abs(measured + 14) < 0.3:
            break
        log(f"  loudness {measured:.1f} LUFS, adjusting")
        gain += -14.0 - measured
    return chain


# --------------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="Edit a folder of clips into a vertical reel.")
    ap.add_argument("job", type=Path)
    ap.add_argument("--no-claude", action="store_true", help="skip the planning call; defaults only")
    ap.add_argument("--model", help="Claude model for planning, e.g. sonnet")
    ap.add_argument("--plan", type=Path, help="use this edit plan (JSON, e.g. an edited out/plan.json) instead of asking Claude")
    args = ap.parse_args()
    job = args.job.resolve()
    out_dir = job / "out"
    work = out_dir / "work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    files = sorted(p for p in job.iterdir() if p.is_file())
    vids = [p for p in files if p.suffix.lower() in VIDEO_EXT]
    if not vids:
        raise SystemExit(f"No video files in {job}")
    instr_files = [p for p in files if p.suffix.lower() in {".txt", ".md"}]
    instructions = "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in instr_files)
    extras = [p.name for p in files if p.suffix.lower() in AUDIO_EXT]

    log(f"Analysing {len(vids)} clip(s)")
    clips = [probe(p) for p in vids]
    for c in clips:
        analyse_faces(c)
    for c in clips:  # filename hints win when face detection is unsure
        n = c.path.stem.lower()
        if c.role == "screen" and re.search(r"face|cam|webcam|selfie|talking", n):
            c.role = "face"
        if c.role == "face" and re.search(r"screen|display|desktop|obs", n) and not re.search(r"face|cam", n):
            c.role = "screen"

    voiced = [c for c in clips if c.voice_stream is not None]
    if not voiced:
        raise SystemExit("None of the clips has audio.")
    faces = [c for c in clips if c.role == "face"]
    master = max(faces or voiced, key=lambda c: (c.voice_stream is not None, c.voice_level))
    if master.voice_stream is None:
        master = max(voiced, key=lambda c: c.voice_level)

    log(f"Voice from {master.path.name}; syncing")
    sync_rate = 8000
    m_audio = extract_audio(master, work / "sync_master.wav", sync_rate)
    for c in clips:
        if c is not master and c.voice_stream is not None:
            c.offset = find_offset(m_audio, extract_audio(c, work / f"sync_{c.path.stem}.wav", sync_rate), sync_rate)
            log(f"  {c.path.name}: offset {c.offset:+.2f}s")

    log("Transcribing")
    extract_audio(master, work / "voice16k.wav", 16000)
    words = transcribe(work / "voice16k.wav", instructions[:400])
    (out_dir / "transcript.txt").write_text(" ".join(w["w"] for w in words), encoding="utf-8")

    (out_dir / "words.json").write_text(json.dumps(words), encoding="utf-8")
    if args.plan:
        plan = {**DEFAULTS, **json.loads(args.plan.read_text(encoding="utf-8"))}
    else:
        plan = make_plan(job, instructions, clips, master, words, extras, not args.no_claude, args.model)
    for name, role in (plan.get("roles") or {}).items():
        for c in clips:
            if c.path.name == name:
                c.role = role
    if not plan["keep"]:
        plan["keep"] = [{"start": 0.0, "end": master.duration}]
    (out_dir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")

    face = next((c for c in clips if c.role in ("face", "combined")), None)
    screen = next((c for c in clips if c.role in ("screen", "combined") and c is not face), None)
    if screen is None and face is not None and face.role == "combined":
        screen = face
    if face is None and screen is None:
        screen = clips[0]
    voice_hi = extract_audio(master, work / "voice.wav", SR, audio_chain(plan))
    segments = build_segments(plan, words, voice_hi, SR, master.duration)
    total = sum(e - s for s, e in segments)
    log(f"Cut {master.duration:.1f}s -> {total:.1f}s ({len(segments)} segments), layout {plan['layout']}")

    panels, cap_y = build_panels(plan, face, screen)
    log("Rendering segments")
    with ThreadPoolExecutor(max_workers=4) as pool:
        seg_files = list(pool.map(lambda a: render_segment(a[0], a[1], panels, work), enumerate(segments)))
    (work / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in seg_files), encoding="utf-8")
    write_wav(work / "voice_cut.wav", assemble_audio(voice_hi, segments, SR), SR)

    cap_words = remap_words(words, segments)
    fonts = work / "fonts"
    fonts.mkdir()
    for f in (ROOT / "fonts").glob("*.ttf"):
        shutil.copy(f, fonts)
    write_ass(work / "captions.ass", cap_words, plan, cap_y, total)
    write_srt(out_dir / "reel.srt", cap_words)

    log("Mixing audio")
    src = ["-i", "voice_cut.wav"]
    pre = "[0:a]anull"
    music = plan.get("music") and (job / plan["music"])
    if music and music.exists():
        src += ["-stream_loop", "-1", "-i", str(music)]
        pre = (f"[0:a]asplit[v1][v2];[1:a]aformat=sample_rates={SR}:channel_layouts=mono,volume={float(plan['music_db'])}dB,"
               f"atrim=0:{total:.3f}[m];[m][v1]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[duck];"
               f"[v2][duck]amix=inputs=2:normalize=0:duration=first,afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5")
    norm = loudnorm_args(src, pre, work)
    afilter = f"{pre},pan=stereo|c0=c0|c1=c0,{norm},aresample={SR}[a]"

    log("Final render")
    vf = f"[{len(src) // 2 if not (music and music.exists()) else 2}:v]" + ("ass=captions.ass:fontsdir=fonts," if plan["captions"] or plan["title"] else "") + "format=yuv420p[v]"
    reel = out_dir / "reel.mp4"
    run(["ffmpeg", "-v", "error", "-y", *src, "-f", "concat", "-safe", "0", "-i", "concat.txt",
         "-filter_complex", f"{afilter};{vf}", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
         "-crf", "19", "-profile:v", "high", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
         "-shortest", str(reel)], cwd=work)

    # verify the result and leave a contact sheet to eyeball
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(reel)]))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    dur = float(info["format"]["duration"])
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", run(["ffmpeg", "-hide_banner", "-i", str(reel), "-af", "ebur128",
                                                    "-f", "null", "-"], capture=True))
    run(["ffmpeg", "-v", "error", "-y", "-i", str(reel), "-vf",
         f"fps={6 / max(dur, 1):.4f},scale=270:-1,tile=6x1:padding=6:color=white", "-frames:v", "1",
         str(out_dir / "preview.jpg")])
    ok = v["width"] == W and v["height"] == H and has_audio and abs(dur - total) < 0.5
    summary = (f"# Reel\n\n- Output: reel.mp4, {v['width']}x{v['height']}, {dur:.1f}s "
               f"(from {master.duration:.1f}s), loudness {lufs[-1] if lufs else '?'} LUFS\n"
               f"- Layout: {plan['layout']}, {len(segments)} cuts, voice from {master.path.name}\n"
               f"- Clips: " + ", ".join(f"{c.path.name} ({c.role}, {c.offset:+.2f}s)" for c in clips) + "\n"
               f"- Notes: {plan.get('notes') or 'default edit (no instructions plan)'}\n")
    (out_dir / "report.md").write_text(summary, encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    print(summary)
    if not ok:
        print("WARNING: output check failed (size, audio or duration)", file=sys.stderr)
        return 1
    log(f"Done: {reel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
