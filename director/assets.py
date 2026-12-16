"""Assets a plan asks for that are not clips: live website recordings and inserted media (memes, GIFs, pictures).

Both end up in the job's media (Remotion public) dir; the graphic gets `src` plus its pixel size.
Recordings are cached in <repo>/.cache/browser by URL and length, so re-renders don't re-record.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from .util import ROOT, log

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MOVING_EXT = {".gif", ".mp4", ".mov", ".webm", ".m4v"}


def _probe(path: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    w, h = out.split(",")[:2]
    return int(w), int(h)


def scan_site(url: str) -> dict:
    """The site's outline as a viewer sees it (headings, buttons, links, page height), cached for a day. {} if offline."""
    if not url.startswith("http"):
        url = "https://" + url
    cache = ROOT / ".cache" / "browser"
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / f"{hashlib.sha1(url.encode()).hexdigest()[:12]}.outline.json"
    import time
    if f.exists() and time.time() - f.stat().st_mtime < 86400:
        return json.loads(f.read_text(encoding="utf-8"))
    p = subprocess.run(["node", str(ROOT / "renderer" / "browser.mjs"), url, "--scan"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=90)
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}
    f.write_text(json.dumps(out), encoding="utf-8")
    return out


def record_site(url: str, seconds: float, device: str = "desktop", script: list | None = None,
                aspect: float | None = None) -> tuple[Path, dict]:
    if not url.startswith("http"):
        url = "https://" + url
    sj = json.dumps(script or [], sort_keys=True)
    key = hashlib.sha1(f"{url}|{seconds:.1f}|{device}|{sj if script else ''}|{aspect or ''}".encode()).hexdigest()[:12]
    cache = ROOT / ".cache" / "browser"
    cache.mkdir(parents=True, exist_ok=True)
    mp4, meta = cache / f"{key}.mp4", cache / f"{key}.json"
    if not (mp4.exists() and meta.exists()):
        log(f"browser: recording {url} ({seconds:.1f}s)")
        extra = [f"--aspect={aspect}"] if aspect else []
        if script:
            sf = cache / f"{key}.steps.json"
            sf.write_text(sj, encoding="utf-8")
            extra.append(f"--script={sf}")
        p = subprocess.run(["node", str(ROOT / "renderer" / "browser.mjs"), url, str(mp4), f"--seconds={seconds:.2f}",
                            f"--device={device}", *extra], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode != 0:
            raise RuntimeError(f"recording {url} failed:\n{(p.stderr or p.stdout)[-1500:]}")
        meta.write_text(p.stdout.strip().splitlines()[-1], encoding="utf-8")
    return mp4, json.loads(meta.read_text(encoding="utf-8"))


def prepare(props: dict, job: Path, media: Path) -> list[str]:
    """Fill in src/size for browser and media graphics. Returns problems (a graphic that could not be made is dropped
    from its shots by turning them into a statement card would be worse: the caller reports and keeps going)."""
    issues = []
    fps = props["fps"]
    for g in props.get("graphics", []):
        try:
            if g["kind"] == "browser" and not g.get("src"):
                seconds = g.get("frames", 4 * fps) / fps + 1.0
                mp4, meta = record_site(g["url"], seconds, script=g.get("script"), aspect=g.get("aspect"))
                name = f"browser_{mp4.stem}.mp4"
                if not (media / name).exists():
                    shutil.copy(mp4, media / name)
                g.update(src=name, vw=meta["width"], vh=meta["height"])
                g.setdefault("title", meta.get("title", ""))
            elif g["kind"] == "media" and not g.get("src"):
                f = (job / g.get("file", "")).resolve()
                if not f.is_file() or job.resolve() not in f.parents:
                    issues.append(f"media graphic {g['id']}: file {g.get('file')!r} not found in the job folder")
                    continue
                ext = f.suffix.lower()
                if ext in IMAGE_EXT:
                    name = f"insert_{g['id']}{ext}"
                    shutil.copy(f, media / name)
                    w, h = _probe(f)
                    g.update(src=name, mw=w, mh=h, video=False)
                elif ext in MOVING_EXT:
                    # GIFs and odd codecs become a short silent H.264 clip the renderer can seek frame-exactly
                    name = f"insert_{g['id']}.mp4"
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-an", "-vf",
                                    "scale='min(1280,iw)':-2:flags=lanczos,fps=30,format=yuv420p", "-c:v", "libx264",
                                    "-crf", "18", "-movflags", "+faststart", str(media / name)], check=True)
                    w, h = _probe(media / name)
                    g.update(src=name, mw=w, mh=h, video=True)
                else:
                    issues.append(f"media graphic {g['id']}: unsupported file type {ext}")
        except Exception as e:  # a missing site or file must not sink the whole render
            issues.append(f"{g['kind']} graphic {g['id']}: {e}")
    return issues
