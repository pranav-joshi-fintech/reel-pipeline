"""The critic: measurable checks on the compiled timeline and the render, plus review sheets for a vision pass."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .compile import FPS, H, SPLIT_TOP, W, panel, shows_screen
from .util import run

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "number", "description": "0-10: would a professional editor ship this?"},
        "verdict": {"type": "string"},
        "issues": {"type": "array", "items": {"type": "object", "properties": {
            "t": {"type": "number"}, "severity": {"enum": ["high", "medium", "low"]},
            "problem": {"type": "string"}, "fix": {"type": "string"}}, "required": ["severity", "problem", "fix"]}},
        "revised_plan": {"type": "object", "description": "The complete corrected plan (same format as the input plan)."},
    },
    "required": ["score", "verdict", "issues", "revised_plan"],
}

CRITIC_RUBRIC = """\
Review like a demanding senior editor. You are looking at frames from the RENDERED reel. Check, with timestamps:
(The sheets show each 1080x1920 frame at 40%: judge text size from the shot list's glyph numbers, where ~30 px and up
reads well on a phone and under ~22 px does not, not from how small it looks in a tile.)
- Hook: is the first 2 s strong (a face or the payoff, a clear claim)? Any setup chatter, countdown or sign-off left in?
- Story: does every kept sentence make sense? Any cut mid-thought, missing context, retake left in, repeated line?
- Camera: is the zoom on the thing being talked about? Is on-screen text readable on a phone? Any shot that frames empty space, a toolbar or the wrong line? Zoom too tight (cut-off text) or too wide (unreadable)?
- Layout: face shown when it should be (hook, opinion, takeaway); screen when the narration points at it? Is the facecam well framed (eyes ~1/3 from top, not cut off)?
- Rhythm: anything static too long (> 5 s)? Anything too busy (> 2 things entering at once, pops every second)?
- Overlays: does every spotlight/keyword/graphic match what is said at that moment? Is any caption covering a face, the zoomed text or a spotlight? Diagrams readable and tasteful?
- Overall: does it look edited by a professional, or like an AI template? Name the 3 cheapest-looking moments.
Then return the COMPLETE revised plan that fixes the high and medium issues (keep everything that works; word indices refer to the same transcript)."""


def shot_table(props: dict, ink_h: float) -> str:
    """What each shot is, measured: the critic sees thumbnails, so it gets real sizes in numbers."""
    rows = []
    lay = props["layouts"]
    nfr = props["durationInFrames"]
    keys = (props.get("screen") or {}).get("keys") or []
    for k, l in enumerate(lay):
        end = lay[k + 1]["f"] if k + 1 < len(lay) else nfr
        desc = f"- {l['f'] / FPS:5.1f}-{end / FPS:5.1f}s {l['layout']}"
        if l.get("graphic"):
            desc += f" (graphic {l['graphic']})"
        if l["layout"] in ("split", "screen", "pip") and keys:
            ks = [kk for kk in keys if kk["f"] <= l["f"] + 2] or keys[:1]
            g0 = ks[-1].get("g") or ink_h * ks[-1]["s"]
            gs = [kk.get("g") or ink_h * kk["s"] for kk in keys if l["f"] < kk["f"] < end]
            gmax = max([g0] + gs)
            desc += f", screen zoom {ks[-1]['s']:.2f}x, glyphs ~{g0:.0f}px" + (f" (up to ~{gmax:.0f}px as it moves)" if gmax > g0 * 1.05 else "")
        rows.append(desc)
    return "\n".join(rows)


def auto_checks(props: dict, meta: dict, words: list[dict], text_h: float, mix: dict | None) -> list[dict]:
    out = []

    def add(t, sev, msg):
        out.append({"t": round(t, 2), "severity": sev, "problem": msg, "source": "auto"})

    nfr = props["durationInFrames"]
    total = nfr / FPS
    # hook: first word
    first = min((v[0] for v in meta["wmap"].values()), default=0)
    if first > 0.4:
        add(0, "medium", f"first word starts at {first:.2f}s; trim the lead-in")
    # visual changes timeline
    events = sorted({l["f"] for l in props["layouts"]} |
                    {k["f"] for cam in (props.get("screen"), props.get("face")) if cam for k in cam["keys"] if k.get("dur", 0) or k["f"]} |
                    {o["from"] for o in props["overlays"]} |
                    {s["from"] for s in props["segments"] if s["punch"] != 1.0} |
                    {n["at"] for g in props["graphics"] for n in (g.get("nodes") or g.get("items") or g.get("highlight") or [])})
    events = [e for e in events if 0 <= e < nfr] + [nfr]
    prev = 0
    for e in events:
        if (e - prev) / FPS > 5.5:
            add(prev / FPS, "medium", f"nothing changes visually for {(e - prev) / FPS:.1f}s ({prev / FPS:.1f}-{e / FPS:.1f}s)")
        prev = e
    # shots
    lay = props["layouts"]
    for k, l in enumerate(lay):
        end = lay[k + 1]["f"] if k + 1 < len(lay) else nfr
        if (end - l["f"]) / FPS < 0.9:
            add(l["f"] / FPS, "medium", f"{l['layout']} shot lasts only {(end - l['f']) / FPS:.2f}s")
    # legibility of zoomed screen shots
    if props.get("screen"):
        for k, l in enumerate(lay):
            if not shows_screen(l["layout"]):
                continue
            end = lay[k + 1]["f"] if k + 1 < len(lay) else nfr
            keys = [c for c in props["screen"]["keys"] if l["f"] <= c["f"] < end] or \
                   [max((c for c in props["screen"]["keys"] if c["f"] <= l["f"]), key=lambda c: c["f"], default=None)]
            p = panel(l["layout"], l.get("faceOn", "bottom"))["content"]
            b = props["screen"]["bounds"]
            cover = max(p[2] / b["w"], p[3] / b["h"])
            gl = [(c.get("g") or text_h * c["s"]) * max(1.0, cover / c["s"]) for c in keys if c is not None]
            if gl and max(gl) < 26 and (end - l["f"]) / FPS > 1.6:  # never gets readable during the shot
                add(l["f"] / FPS, "medium", f"screen glyphs render ~{max(gl):.0f}px tall at {l['f'] / FPS:.1f}s: hard to read on a phone for {(end - l['f']) / FPS:.1f}s (zoom in, or keep a wide shot short)")
    # caption collisions with spotlights (projected roughly through the camera)
    for o in props["overlays"]:
        if o["kind"] != "spotlight" or not props.get("screen"):
            continue
        cams = [c for c in props["screen"]["keys"] if c["f"] <= o["from"] + 10]
        if not cams:
            continue
        c = cams[-1]
        l = max((x for x in lay if x["f"] <= o["from"] + 3), key=lambda x: x["f"])
        p = panel(l["layout"], l.get("faceOn", "bottom"))["content"]
        if not p:
            continue
        bd = props["screen"]["bounds"]
        s = max(c["s"], p[2] / bd["w"], p[3] / bd["h"])
        hh = p[3] / 2 / s
        cy = min(max(c["cy"], bd["y"] + hh), bd["y"] + bd["h"] - hh)  # as the renderer clamps it
        y0 = p[1] + p[3] / 2 + (o["box"]["y"] - cy) * s
        y1 = y0 + o["box"]["h"] * s
        for pg in props["captions"]:
            if pg.get("region"):  # stack / region captions occupy a box, not a line
                r = pg["region"]
                hit = r["y"] < y1 + 20 and r["y"] + r["h"] > y0 - 20
            else:
                hit = y0 - 60 < pg["y"] < y1 + 60
            if pg["to"] > o["from"] and pg["from"] < o["to"] and hit:
                add(pg["from"] / FPS, "medium", "caption overlaps the spotlighted text")
                break
        if y1 < p[1] or y0 > p[1] + p[3]:
            add(o["from"] / FPS, "high", f"spotlight on {o.get('label') or 'target'} is outside the visible screen area")
    # overlays busy
    kws = sorted(o["from"] for o in props["overlays"] if o["kind"] == "keyword")
    for a, b in zip(kws, kws[1:]):
        if (b - a) / FPS < 2.5:
            add(b / FPS, "low", "keyword pops less than 2.5 s apart")
    # dead air inside the output
    ws = sorted(meta["wmap"].values())
    for (a0, a1), (b0, b1) in zip(ws, ws[1:]):
        if b0 - a1 > 0.6:
            add(a1, "low", f"{b0 - a1:.1f}s pause between words")
    if ws and total - ws[-1][1] > 0.9:
        add(ws[-1][1], "low", f"{total - ws[-1][1]:.1f}s of tail after the last word")
    if mix and abs(mix.get("lufs", -14) + 14) > 1:
        add(0, "medium", f"loudness {mix['lufs']:.1f} LUFS (target -14)")
    return out + [{"t": 0, "severity": "low", "problem": i, "source": "compile"} for i in meta.get("issues", [])]


def review_frames(props: dict, meta: dict) -> list[tuple[int, str]]:
    """Frames worth looking at: each shot (early + late), every spotlight/graphic peak, cuts, the first and last frame."""
    nfr = props["durationInFrames"]
    picks = {0: "first frame", max(0, nfr - 2): "last frame"}
    lay = props["layouts"]
    for k, l in enumerate(lay):
        end = lay[k + 1]["f"] if k + 1 < len(lay) else nfr
        picks.setdefault(min(nfr - 1, l["f"] + max(l["dur"], 0) + 12), f"{l['layout']} start")
        if end - l["f"] > 90:
            picks.setdefault((l["f"] + end) // 2, f"{l['layout']} middle")
    for o in props["overlays"]:
        if o["kind"] in ("spotlight", "keyword"):
            picks.setdefault(min(nfr - 1, o["from"] + 14), o["kind"])
    for g in props["graphics"]:
        ats = [n["at"] for n in (g.get("nodes") or g.get("items") or [])] or [g.get("at", 0)]
        picks.setdefault(min(nfr - 1, max(ats) + 15), f"graphic {g['id']}")
    for s in props["segments"][1:]:
        picks.setdefault(s["from"] + 1, "after cut")
    fs = sorted(picks)
    # thin to <= 48 frames
    while len(fs) > 48:
        gaps = [fs[i + 1] - fs[i] for i in range(len(fs) - 1)]
        fs.pop(gaps.index(min(gaps)) + 1)
    return [(f, picks[f]) for f in fs]


def contact_sheets(video: Path, frames: list[tuple[int, str]], outdir: Path, per_sheet: int = 8) -> list[Path]:
    """Tiles of rendered frames with the timestamp and reason burned in (2 rows x 4)."""
    outdir.mkdir(parents=True, exist_ok=True)
    sheets = []
    for k in range(0, len(frames), per_sheet):
        chunk = frames[k:k + per_sheet]
        sel = "+".join(f"eq(n\\,{f})" for f, _ in chunk)
        out = outdir / f"sheet{k // per_sheet + 1:02d}.jpg"
        labels = ",".join(
            f"drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='{f / FPS:.1f}s':x=16:y=16:fontsize=64:fontcolor=white:box=1:boxcolor=black@0.7:boxborderw=10:enable='eq(n\\,{j})'"
            for j, (f, _) in enumerate(chunk))
        run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf",
             f"select='{sel}',{labels},scale=432:-1,tile={min(4, len(chunk))}x{(len(chunk) + 3) // 4}:padding=8:color=white",
             "-frames:v", "1", "-fps_mode", "vfr", str(out)])
        sheets.append(out)
    return sheets


def measure_output(video: Path) -> dict:
    out = run(["ffmpeg", "-hide_banner", "-i", str(video), "-af", "ebur128=peak=true", "-f", "null", "-"], capture=True)
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(video)]))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    return {"lufs": float(lufs[-1]) if lufs else None, "true_peak": float(peak[-1]) if peak else None,
            "width": v["width"], "height": v["height"], "duration": float(info["format"]["duration"]),
            "has_audio": any(s["codec_type"] == "audio" for s in info["streams"])}
