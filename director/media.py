"""Ingest: probe clips, pick the voice track, find out which clip is the facecam / the screen, sync them, make proxies."""
from __future__ import annotations

import json
import math
import re
import subprocess
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .util import ROOT, log, run

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".m4v", ".webm", ".avi"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
FPS = 30


@dataclass
class Clip:
    path: str
    id: str
    duration: float
    width: int
    height: int
    fps: float
    audio_streams: list[int]
    voice_stream: int | None = None
    voice_level: float = -99.0
    role: str = "screen"            # face | screen | combined
    face_box: list | None = None    # median face (x, y, w, h), source px
    cam_rect: list | None = None    # webcam overlay rectangle inside a combined recording
    offset: float = 0.0             # clip_time = master_time + offset
    proxy: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def p(self) -> Path:
        return Path(self.path)


def probe(path: Path, idx: int) -> Clip:
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    num, den = (v.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    w, h = int(v["width"]), int(v["height"])
    rot = int((v.get("tags") or {}).get("rotate", 0) or 0)
    for sd in v.get("side_data_list") or []:
        rot = int(sd.get("rotation", rot) or rot)
    if abs(rot) in (90, 270):
        w, h = h, w
    audio = [i for i, _ in enumerate(s for s in info["streams"] if s["codec_type"] == "audio")]
    clip = Clip(str(path), f"c{idx}", float(info["format"]["duration"]), w, h, fps, audio)
    if audio:
        # OBS writes several tracks, some silent: use the loudest one. One ffmpeg per track: with several outputs,
        # ffmpeg does not print the volumedetect reports in track order (that picked a silent track once).
        levels = []
        for i in audio:
            rep = run(["ffmpeg", "-hide_banner", "-t", "120", "-i", str(path), "-map", f"0:a:{i}", "-af", "volumedetect",
                       "-f", "null", "-"], capture=True)
            m = re.findall(r"mean_volume: (-?[\d.]+) dB", rep)
            levels.append(float(m[-1]) if m else -99.0)
        if levels:
            best = int(np.argmax(levels))
            clip.voice_stream, clip.voice_level = audio[best], levels[best]
    return clip


def read_frames(path: Path, times: list[float], width: int | None = None) -> list[np.ndarray]:
    """BGR frames at the given clip times (seconds). Seeks with ffmpeg so VFR files are handled."""
    import cv2
    out = []
    for t in times:
        vf = ["-vf", f"scale={width}:-2"] if width else []
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", str(path), "-frames:v", "1", *vf,
                            "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
        img = cv2.imdecode(np.frombuffer(p.stdout, np.uint8), cv2.IMREAD_COLOR) if p.stdout else None
        out.append(img)
    return out


def frame_stream(path: Path, start: float, dur: float, fps: float, width: int):
    """Yield (t, gray frame) at `fps` from clip time `start`, scaled to `width`. One ffmpeg decode, piped."""
    probe_h = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                              "-of", "json", str(path)]))["streams"][0]
    h = int(round(probe_h["height"] * width / probe_h["width"] / 2)) * 2
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{max(0, start):.3f}", "-i", str(path), "-t", f"{dur:.3f}",
           "-vf", f"fps={fps},scale={width}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = 0
    size = width * h
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        yield start + n / fps, np.frombuffer(buf, np.uint8).reshape(h, width)
        n += 1
    p.wait()


def face_detector(w: int, h: int, thresh: float = 0.6):
    import cv2
    return cv2.FaceDetectorYN.create(str(ROOT / ".cache" / "models" / "face_detection_yunet_2023mar.onnx"), "", (w, h), thresh)


def detect_faces(img: np.ndarray, thresh: float = 0.6) -> np.ndarray:
    """YuNet rows: x, y, w, h, 10 landmark coords (eyes, nose, mouth corners), score."""
    det = face_detector(img.shape[1], img.shape[0], thresh)
    _, f = det.detect(img)
    return f if f is not None else np.zeros((0, 15), np.float32)


def classify(clip: Clip) -> None:
    """face (a webcam clip), combined (screen capture with a webcam overlay) or screen."""
    import cv2
    times = [clip.duration * (k + 0.5) / 12 for k in range(12)]
    frames = [f for f in read_frames(clip.p, times) if f is not None]
    boxes = []
    for f in frames:
        found = detect_faces(f)
        if len(found):
            boxes.append(max(found, key=lambda b: b[2] * b[3] * b[14])[:4])
    if len(boxes) >= max(3, len(frames) // 3):
        fb = np.median(np.array(boxes), axis=0)
        clip.face_box = [int(v) for v in fb]
        clip.role = "face" if fb[2] / clip.width > 0.09 else "combined"
    if clip.role == "combined":
        clip.cam_rect = find_cam_rect(clip, frames)
    n = clip.p.stem.lower()  # filename hints win when detection is unsure
    if clip.role == "screen" and re.search(r"face|cam|webcam|selfie|talking", n):
        clip.role = "face"
    if clip.role == "face" and re.search(r"screen|display|desktop|capture", n) and not re.search(r"face|cam", n):
        clip.role = "screen"


def find_cam_rect(clip: Clip, frames: list[np.ndarray]) -> list:
    """A webcam overlay is the region that never stops changing (sensor noise, movement). Fit a rectangle to it."""
    import cv2
    s = 4
    g = np.stack([cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (clip.width // s, clip.height // s)).astype(np.float32)
                  for f in frames])
    moving = (np.abs(np.diff(g, axis=0)) > 2.0).mean(axis=0) > 0.55
    moving = cv2.morphologyEx(moving.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    x, y, w, h = clip.face_box
    n, labels, stats, _ = cv2.connectedComponentsWithStats(moving)
    lab = labels[min((y + h // 2) // s, labels.shape[0] - 1), min((x + w // 2) // s, labels.shape[1] - 1)]
    if lab:
        rx, ry, rw, rh, _ = stats[lab]
        rect = [rx * s, ry * s, rw * s, rh * s]
        # snap edges outward to the strongest straight edges nearby (the overlay border)
        mean = np.mean([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames], axis=0).astype(np.float32)
        rect = snap_rect(mean, rect)
        if rect[2] >= w * 1.5 and rect[3] >= h * 1.5:
            return [int(v) for v in rect]
    return [max(0, x - w), max(0, y - h), min(clip.width, 3 * w), min(clip.height, 3 * h)]


def snap_rect(gray: np.ndarray, rect: list, search: int = 14) -> list:
    import cv2
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0))
    gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1))
    x, y, w, h = rect
    H, W = gray.shape

    def best_col(c, y0, y1):
        lo, hi = max(1, c - search), min(W - 2, c + search)
        if lo >= hi:
            return c
        prof = gx[y0:y1, lo:hi].mean(axis=0)
        return lo + int(np.argmax(prof)) if prof.max() > 8 else c

    def best_row(r, x0, x1):
        lo, hi = max(1, r - search), min(H - 2, r + search)
        if lo >= hi:
            return r
        prof = gy[lo:hi, x0:x1].mean(axis=1)
        return lo + int(np.argmax(prof)) if prof.max() > 8 else r

    l = best_col(x, y, y + h)
    r = best_col(x + w, y, y + h)
    t = best_row(y, x, x + w)
    b = best_row(y + h, x, x + w)
    return [l, t, max(10, r - l), max(10, b - t)]


# --------------------------------------------------------------------------- audio

def extract_audio(clip: Clip, out: Path, rate: int, filters: str = "") -> np.ndarray:
    # keep the audio on the video's clock: an audio stream that starts later than the video (phone files, muxed
    # recordings) gets its leading gap filled with silence instead of being shifted to 0
    align = "aresample=async=1:first_pts=0"
    af = ["-af", align + ("," + filters if filters else "")]
    run(["ffmpeg", "-v", "error", "-y", "-i", clip.path, "-map", f"0:a:{clip.voice_stream}", "-ac", "1",
         "-ar", str(rate), *af, "-c:a", "pcm_s16le", str(out)])
    return read_wav(out)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as wf:
        return np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def write_wav(path: Path, data: np.ndarray, rate: int) -> None:
    data = np.asarray(data, np.float32)
    ch = 1 if data.ndim == 1 else data.shape[1]
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(ch)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes((np.clip(data, -1, 1) * 32767).astype(np.int16).tobytes())


def find_offset(master: np.ndarray, other: np.ndarray, rate: int) -> tuple[float, float]:
    """(seconds to add to master time to get the same moment in `other`, confidence) via envelope cross-correlation."""
    def env(x):
        x = np.abs(x[: rate * 180])
        k = rate // 100
        return x[: len(x) // k * k].reshape(-1, k).mean(axis=1)
    a, b = env(master), env(other)
    a, b = a - a.mean(), b - b.mean()
    n = 1 << int(math.ceil(math.log2(len(a) + len(b))))
    corr = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)
    lag = int(np.argmax(corr))
    conf = float(corr[lag] / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
    if lag > n // 2:
        lag -= n
    return lag / 100, conf


def make_proxy(clip: Clip, out: Path, max_w: int = 2560) -> None:
    """CFR 30 fps, short GOP, no B-frames: frame-accurate and cheap to seek for the renderer. Video only."""
    if out.exists() and out.stat().st_mtime > clip.p.stat().st_mtime:
        return
    scale = f",scale={max_w}:-2:flags=lanczos" if clip.width > max_w else ""
    base = ["ffmpeg", "-v", "error", "-y", "-i", clip.path, "-an", "-vf", f"fps={FPS}{scale},format=yuv420p"]
    try:
        run(base + ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "17", "-g", "15", "-bf", "0", str(out)])
    except RuntimeError:
        run(base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "15", "-bf", "0", str(out)])


def to_dict(c: Clip) -> dict:
    return asdict(c)


def from_dict(d: dict) -> Clip:
    return Clip(**d)
