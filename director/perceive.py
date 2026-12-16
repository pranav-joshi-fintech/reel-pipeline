"""Perception: what is said (words), where the face is, and what happens on the screen (changes, text, keyframes)."""
from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np

from .media import Clip, detect_faces, frame_stream, read_frames, read_wav
from .util import log

FILLER_PROMPT = "Umm, so, uh, let me think, like, hmm. Okay, so I'm, uh, I'm going to show you this."
FILLERS = {"um", "uh", "erm", "uhm", "umm", "hmm", "mm", "ah", "er", "mhm"}


# --------------------------------------------------------------------------- speech

def _cuda_dlls():
    cuda = os.environ.get("CUDA_PATH")  # a CUDA toolkit install provides cuBLAS: no pip wheel needed
    if cuda and (Path(cuda) / "bin").is_dir():
        os.add_dll_directory(str(Path(cuda) / "bin"))
    try:
        import nvidia
        for d in Path(list(nvidia.__path__)[0]).glob("*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    except Exception:
        pass


def transcribe(wav16k: Path, hint: str = "") -> list[dict]:
    """Word list [{i, w, s, e, p}], in a child process: CTranslate2's thread pool would otherwise fight onnxruntime's
    (OCR ran ~20x slower after Whisper in the same process), and the child frees the GPU when it exits."""
    import json
    import subprocess
    import sys
    out = wav16k.with_suffix(".words.json")
    code = ("import json,sys; from pathlib import Path; from director.perceive import _transcribe; "
            "json.dump(_transcribe(Path(sys.argv[1]), sys.argv[2]), open(sys.argv[3], 'w'))")
    p = subprocess.run([sys.executable, "-c", code, str(wav16k), hint, str(out)], cwd=str(Path(__file__).parent.parent))
    if p.returncode != 0 or not out.exists():
        raise RuntimeError("transcription failed")
    return json.loads(out.read_text())


def _transcribe(wav16k: Path, hint: str = "") -> list[dict]:
    _cuda_dlls()
    from faster_whisper import WhisperModel
    audio = read_wav(wav16k)
    prompt = (FILLER_PROMPT + " " + hint).strip()[:600]
    try:
        model = WhisperModel("large-v3-turbo", device="cuda", compute_type="float16")
        segs, _ = model.transcribe(audio, word_timestamps=True, initial_prompt=prompt, beam_size=5, language="en",
                                   vad_filter=False, condition_on_previous_text=False)
        segs = list(segs)
    except Exception as e:
        log(f"GPU transcription unavailable ({str(e).splitlines()[0][:80]}); CPU small model")
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = model.transcribe(audio, word_timestamps=True, initial_prompt=prompt, language="en")
        segs = list(segs)
    words = []
    for s in segs:
        for w in s.words or []:
            if w.word.strip():
                words.append({"i": len(words), "w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3),
                              "p": round(float(w.probability), 2)})
    return refine_word_times(words, audio, 16000)


def refine_word_times(words: list[dict], audio: np.ndarray, rate: int) -> list[dict]:
    """Whisper word ends drift into the following silence; pull starts/ends to where the energy actually is."""
    hop = rate // 100
    n = len(audio) // hop
    rms = np.sqrt(np.mean(audio[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    floor = np.percentile(db, 10)
    voiced = db > max(floor + 10, -55)
    for k, w in enumerate(words):
        a, b = int(w["s"] * 100), min(n, int(w["e"] * 100) + 1)
        idx = np.nonzero(voiced[a:b])[0]
        if len(idx):
            ns, ne = (a + idx[0]) / 100, (a + idx[-1] + 1) / 100
            # only tighten, and never shrink a word below 60 ms
            if ne - ns >= 0.06:
                w["s"], w["e"] = round(max(w["s"], ns - 0.02), 3), round(min(w["e"], ne + 0.03), 3)
    return words


def is_filler(w: str) -> bool:
    return re.sub(r"[^a-z]", "", w.lower()) in FILLERS


def speech_activity(wav: Path, rate: int) -> list[tuple[float, float]]:
    """Voiced spans (seconds), for dead-air checks."""
    a = read_wav(wav)
    hop = rate // 100
    n = len(a) // hop
    db = 20 * np.log10(np.sqrt(np.mean(a[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12))
    v = db > max(np.percentile(db, 10) + 10, -55)
    spans, start = [], None
    for i, on in enumerate(v):
        if on and start is None:
            start = i
        if not on and start is not None:
            spans.append((start / 100, i / 100))
            start = None
    if start is not None:
        spans.append((start / 100, n / 100))
    return spans


# --------------------------------------------------------------------------- face

def face_track(clip: Clip, master_dur: float, fps: float = 3.0) -> list[list[float]]:
    """[t_master, cx, cy, w, h, eye_y] samples (source px), gaps filled, lightly smoothed."""
    import cv2
    region = clip.cam_rect if clip.role == "combined" and clip.cam_rect else [0, 0, clip.width, clip.height]
    rx, ry, rw, rh = region
    up = 2.0 if rw < 800 else 1.0  # small webcam overlays: upscale so YuNet sees a big enough face
    out = []
    n = max(2, int(master_dur * fps))
    times = [k / fps for k in range(n)]
    # one decode pass in colour at modest res
    width = min(1280, clip.width)
    sc = width / clip.width
    import subprocess
    h = int(round(clip.height * sc / 2)) * 2
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{max(0, clip.offset):.3f}", "-i", clip.path,
                          "-t", f"{master_dur:.3f}", "-vf", f"fps={fps},scale={width}:{h}", "-f", "rawvideo",
                          "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    det = None
    for t in times:
        buf = p.stdout.read(width * h * 3)
        if len(buf) < width * h * 3:
            break
        img = np.frombuffer(buf, np.uint8).reshape(h, width, 3)
        x0, y0, x1, y1 = int(rx * sc), int(ry * sc), int((rx + rw) * sc), int((ry + rh) * sc)
        crop = img[y0:y1, x0:x1]
        if up != 1.0:
            crop = cv2.resize(crop, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
        if det is None:
            from .media import face_detector
            det = face_detector(crop.shape[1], crop.shape[0])
        _, f = det.detect(crop)
        if f is not None and len(f):
            b = max(f, key=lambda r: r[2] * r[3] * r[14])
            k = 1 / (up * sc)
            fx, fy, fw, fh = b[0] * k + rx, b[1] * k + ry, b[2] * k, b[3] * k
            eye = (b[5] + b[7]) / 2 * k + ry
            out.append([t, fx + fw / 2, fy + fh / 2, fw, fh, eye])
    p.stdout.close()
    p.wait()
    if not out:
        return []
    arr = np.array(out)
    # median-smooth (robust to a missed/false detection)
    sm = arr.copy()
    for c in range(1, 6):
        for i in range(len(arr)):
            lo, hi = max(0, i - 3), min(len(arr), i + 4)
            sm[i, c] = np.median(arr[lo:hi, c])
    return [[round(float(v), 2) for v in row] for row in sm]


# --------------------------------------------------------------------------- screen

def screen_analysis(clip: Clip, master_dur: float, sample_fps: float = 5.0) -> dict:
    """Change events, scene cuts and keyframe times on the master timeline (boxes in source px)."""
    import cv2
    width = 960
    sc = clip.width / width
    exclude = None
    if clip.cam_rect:
        x, y, w, h = clip.cam_rect
        pad = 12
        exclude = [int((x - pad) / sc), int((y - pad) / sc), int((w + 2 * pad) / sc), int((h + 2 * pad) / sc)]
    prev = None
    tpls = _cursor_templates()
    samples = []   # (t, changed fraction, [boxes])
    cursor = []    # (t, x, y) tiny moving blobs
    for t_clip, g in frame_stream(clip.p, max(0, clip.offset), master_dur, sample_fps, width):
        t = t_clip - clip.offset
        if exclude:
            x, y, w, h = exclude
            g = g.copy()
            g[max(0, y):y + h, max(0, x):x + w] = 0
        if prev is None:
            prev = g
            samples.append((t, 0.0, []))
            continue
        d = cv2.absdiff(g, prev)
        prev = g
        m = (d > 22).astype(np.uint8)
        frac = float(m.mean())
        boxes = []
        if frac > 0:
            m2 = cv2.dilate(m, np.ones((5, 9), np.uint8))
            n, lab, st, _ = cv2.connectedComponentsWithStats(m2)
            for k in range(1, n):
                bx, by, bw, bh, area = st[k]
                if bw * bh < 30:  # caret blink, compression noise
                    continue
                full = [int(bx * sc), int(by * sc), int(bw * sc), int(bh * sc)]
                if bw <= 40 and bh <= 44:
                    hit = _find_cursor(g, (bx, by, bw, bh), tpls)
                    if hit:  # the mouse pointer moved: track it, it is not screen activity
                        cursor.append((round(t, 2), int(hit[0] * sc), int(hit[1] * sc)))
                        continue
                boxes.append(full)
        samples.append((t, frac, boxes))

    # scene changes: big fraction of the frame changed at once
    scenes = [round(t, 2) for t, f, _ in samples if f > 0.25]
    # events: track separate changing regions over time (a selection on line 30 and the cursor near the toolbar
    # are two events, not one screen-sized box)
    events, open_ev = [], []
    for t, f, boxes in samples:
        for e in [e for e in open_ev if t - e["t1"] > 0.8]:
            open_ev.remove(e)
            events.append(e)
        if f > 0.12:  # scrolling / big redraw: one content-wide event
            boxes = [[min(b[0] for b in boxes), min(b[1] for b in boxes),
                      max(b[0] + b[2] for b in boxes) - min(b[0] for b in boxes),
                      max(b[1] + b[3] for b in boxes) - min(b[1] for b in boxes)]] if boxes else []
            kind = "scroll"
        else:
            boxes = _cluster(boxes, 40)
            kind = None
        for b in boxes:
            hit = None
            for e in open_ev:
                if _near(e["box"], b, 40):
                    u = _union(e["box"], b)
                    if u[2] * u[3] <= max(e["box"][2] * e["box"][3] * 2.5, 700 * 300) or kind == "scroll" == e["kind"]:
                        hit = e
                        break
            if hit:
                hit["box"] = _union(hit["box"], b)
                hit["t1"] = t
                hit["n"] += 1
                hit["area"] = max(hit["area"], f)
                hit["trail"].append([round(t, 2), b[0] + b[2] // 2, b[1] + b[3] // 2])
            else:
                open_ev.append({"t0": t, "t1": t, "box": list(b), "n": 1, "area": f, "kind": kind,
                                "trail": [[round(t, 2), b[0] + b[2] // 2, b[1] + b[3] // 2]]})
    events += open_ev
    events.sort(key=lambda e: e["t0"])
    out_events = []
    for e in events:
        if e["n"] < 2 and e["area"] < 0.002 and not (e["box"][2] >= 120 and 10 <= e["box"][3] <= 200):
            continue  # a one-off speck; a line of text appearing at once (command output) is kept
        bw, bh = e["box"][2], e["box"][3]
        if bh < 40 and e["box"][1] > clip.height * 0.9:
            continue  # status bar readouts (cursor position, memory) tick constantly
        kind = e["kind"] or ("typing" if bh < 90 and e["n"] >= 3 else "change")
        out_events.append({"id": f"A{len(out_events) + 1}", "t0": round(e["t0"] - 0.2, 2), "t1": round(e["t1"], 2),
                           "box": e["box"], "kind": kind, "trail": e["trail"][::2][:40]})

    # keyframes: start, after each scene change, after each event, and at least every 4 s
    kf = {0.3}
    for s in scenes:
        kf.add(round(s + 0.6, 2))
    for e in out_events:
        kf.add(round(min(master_dur - 0.1, e["t1"] + 0.4), 2))
    t = 0.3
    while t < master_dur:
        if not any(abs(t - k) < 2.0 for k in kf):
            kf.add(round(t, 2))
        t += 4.0
    keyframes = sorted(k for k in kf if k < master_dur - 0.05)
    # thin out to <= 36 keyframes
    while len(keyframes) > 36:
        gaps = [keyframes[i + 1] - keyframes[i] for i in range(len(keyframes) - 1)]
        keyframes.pop(int(np.argmin(gaps)) + 1)
    return {"scenes": scenes, "events": out_events, "keyframes": keyframes,
            "cursor": cursor[::3][:400], "activity": [[round(t, 2), round(f, 4)] for t, f, _ in samples]}


def _cursor_templates():
    """Arrow pointer (white with a dark outline, like the Windows default) drawn at full resolution for 100-200% DPI,
    then downscaled to the 960-wide analysis frame the same way the video is, so the blur matches."""
    import cv2
    out = []
    pts = np.array([[1, 1], [1, 25], [7, 19], [11, 29], [15, 27], [11, 18], [19, 18]], np.float32)
    for dpi in (1.0, 1.25, 1.5, 2.0):
        for bg in (30, 230):
            k = 4  # supersample
            w, h = int(22 * dpi * k) + 8 * k, int(32 * dpi * k) + 8 * k
            img = np.full((h, w), bg, np.uint8)
            p = (pts * dpi * k + 2 * k).astype(np.int32)
            cv2.fillPoly(img, [p], 255)
            cv2.polylines(img, [p], True, 0, max(1, int(1.4 * k * dpi)), cv2.LINE_AA)
            mask = np.zeros((h, w), np.uint8)
            cv2.fillPoly(mask, [p], 255)
            mask = cv2.dilate(mask, np.ones((3 * k, 3 * k), np.uint8))
            f = 0.5 / k  # full-res 1920 -> 960 analysis frame
            out.append((cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA),
                        (cv2.resize(mask, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) > 127).astype(np.uint8) * 255))
    return out


def _find_cursor(g, blob, tpls):
    """Is there an arrow pointer in/around this changed blob? Returns its tip (960-scale px) or None."""
    import cv2
    bx, by, bw, bh = blob
    x0, y0 = max(0, bx - 12), max(0, by - 12)
    roi = g[y0:by + bh + 12, x0:bx + bw + 12]
    best = None
    for img, mask in tpls:
        if roi.shape[0] < img.shape[0] or roi.shape[1] < img.shape[1]:
            continue
        r = cv2.matchTemplate(roi, img, cv2.TM_CCOEFF_NORMED, mask=mask)
        r[~np.isfinite(r)] = 0
        _, mx, _, loc = cv2.minMaxLoc(r)
        if mx > 0.8 and (best is None or mx > best[0]):
            best = (mx, x0 + loc[0] + 1, y0 + loc[1] + 1)
    return (best[1], best[2]) if best else None


def _union(a, b):
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    return [x0, y0, max(a[0] + a[2], b[0] + b[2]) - x0, max(a[1] + a[3], b[1] + b[3]) - y0]


def _cluster(boxes, pad):
    boxes = [list(b) for b in boxes]
    merged = True
    while merged:
        merged = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if _near(boxes[i], boxes[j], pad):
                    boxes[i] = _union(boxes[i], boxes[j])
                    boxes.pop(j)
                    merged = True
                    break
            if merged:
                break
    return boxes


def _near(a, b, pad):
    return not (b[0] > a[0] + a[2] + pad or b[0] + b[2] < a[0] - pad or b[1] > a[1] + a[3] + pad or b[1] + b[3] < a[1] - pad)


def ocr_keyframes(clip: Clip, keyframes: list[float], outdir: Path) -> dict:
    """OCR each keyframe. Text gets a stable id across keyframes (same text = same id), boxes per keyframe."""
    import cv2
    from rapidocr import RapidOCR
    import logging
    logging.getLogger("RapidOCR").setLevel(logging.WARNING)
    engine = RapidOCR(params={"Global.log_level": "warning"}) if _accepts_params() else RapidOCR()
    outdir.mkdir(parents=True, exist_ok=True)
    ids: dict[str, str] = {}
    texts: dict[str, str] = {}
    frames = []
    imgs = read_frames(clip.p, [k + clip.offset for k in keyframes])
    heights, inks = [], []
    for k, (t, img) in enumerate(zip(keyframes, imgs)):
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        r = engine(img)
        items = []
        for box, txt, score in zip(r.boxes if r.boxes is not None else [], r.txts or [], r.scores or []):
            if score < 0.6 or not txt.strip() or re.fullmatch(r"\d{1,4}", txt.strip()):
                continue  # (gutter line numbers are noise for the director)
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            bx = [int(min(xs)), int(min(ys)), int(max(xs) - min(xs)), int(max(ys) - min(ys))]
            if clip.cam_rect and _inside(bx, clip.cam_rect):
                continue
            norm = re.sub(r"\s+", " ", txt.strip())
            tid = ids.get(norm) or _match_id(norm, bx, ids, texts, frames)
            if tid is None:
                tid = f"T{len(texts) + 1}"
                texts[tid] = norm
            ids.setdefault(norm, tid)
            ih = _ink_height(gray, bx)
            items.append({"id": tid, "box": bx, "ih": ih})
            heights.append(bx[3])
            inks.append(ih)
        frames.append({"k": k, "t": t, "items": items})
        cv2.imwrite(str(outdir / f"kf{k:02d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return {"frames": frames, "texts": texts, "text_h": float(np.median(heights)) if heights else 20.0,
            "ink_h": float(np.median(inks)) if inks else 12.0}


def _ink_height(gray, box) -> int:
    """Height of the glyphs themselves (ascender to descender) inside an OCR box, which pads differently per font:
    the rows whose pixels differ clearly from the box's background."""
    x, y, w, h = box
    crop = gray[max(0, y):y + h, max(0, x):x + w].astype(np.int16)
    if crop.size == 0:
        return max(1, int(h * 0.62))
    bg = int(np.median(crop))
    ink = np.abs(crop - bg) > 45
    rows = np.nonzero(ink.mean(axis=1) > 0.015)[0]
    return int(rows[-1] - rows[0] + 1) if len(rows) else max(1, int(h * 0.62))


def _match_id(norm: str, box: list, ids: dict, texts: dict, frames: list) -> str | None:
    """Same line read slightly differently by OCR: reuse its id (same place and similar text, or near-identical text)."""
    from rapidfuzz import fuzz
    if frames:
        for it in frames[-1]["items"]:
            b = it["box"]
            if abs(b[1] - box[1]) < 8 and abs(b[0] - box[0]) < 30 and fuzz.ratio(texts[it["id"]], norm) >= 70:
                return it["id"]
    if len(norm) >= 6:
        best, score = None, 0
        for tid, t in texts.items():
            if abs(len(t) - len(norm)) <= max(3, len(norm) // 8):
                r = fuzz.ratio(t, norm)
                if r > score:
                    best, score = tid, r
        if score >= 90:
            return best
    return None


def _accepts_params() -> bool:
    try:
        import inspect
        from rapidocr import RapidOCR
        return "params" in inspect.signature(RapidOCR.__init__).parameters
    except Exception:
        return False


def _inside(b, r, tol=0.6):
    ix = max(0, min(b[0] + b[2], r[0] + r[2]) - max(b[0], r[0]))
    iy = max(0, min(b[1] + b[3], r[1] + r[3]) - max(b[1], r[1]))
    return ix * iy > tol * b[2] * b[3]


def content_bounds(clip: Clip, ocr: dict) -> list[int]:
    """Screen area worth showing: drop the Windows taskbar (found by its clock) if present."""
    bottom = clip.height
    for fr in ocr["frames"]:
        for it in fr["items"]:
            txt = ocr["texts"][it["id"]]
            b = it["box"]
            if b[1] > clip.height * 0.85 and re.search(r"\d{1,2}:\d{2}\s*(AM|PM)?|\d{1,2}/\d{1,2}/\d{2,4}", txt, re.I):
                bottom = min(bottom, b[1] - 10)
    if bottom < clip.height:  # the taskbar is a uniform strip: find its top edge just above the clock
        bottom = max(int(clip.height * 0.85), bottom - 14)
    return [0, 0, clip.width, bottom]


def annotate_keyframe(img_path: Path, items: list[dict], out: Path, max_w: int = 1600) -> None:
    """Set-of-marks image for the director: every OCR box drawn with its id."""
    import cv2
    img = cv2.imread(str(img_path))
    if img is None:
        return
    sc = min(1.0, max_w / img.shape[1])
    if sc < 1:
        img = cv2.resize(img, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA)
    for it in items:
        x, y, w, h = (int(v * sc) for v in it["box"])
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 230), 1)
        cv2.putText(img, it["id"], (x + w + 3, y + h - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 3, cv2.LINE_AA)
        cv2.putText(img, it["id"], (x + w + 3, y + h - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
