"""Compile the director's plan into the renderer's timeline. All craft rules that can be computed live here."""
from __future__ import annotations

import math
import re

import numpy as np

from .captions import build_pages as build_caption_pages
from .perceive import is_filler

FPS = 30
W, H = 1080, 1920
SPLIT_TOP = 1056
PAD_BEFORE, PAD_AFTER = 0.08, 0.14   # seconds of air around kept speech
MAX_PAUSE = 0.30                     # longer silences between kept words are cut
MORPH = 11                           # frames for a layout morph
SHRINK = 18                          # the first cut away from the full-frame face: it shrinks to make room
MIN_SHOT = 1.0
GLYPH = 38         # rendered glyph height (ink rows incl. brackets/descenders, output px) that reads well on a phone
SIDE_MARGIN = 64   # output px kept between the frame edge and the start of a code line                       # seconds
LEAD = 0.30                          # camera moves start this long before the word they illustrate


def fr(t: float) -> int:
    return int(round(t * FPS))


# --------------------------------------------------------------------------- panels (must match renderer/src/layout.ts)

# Output formats. Portrait: a Reel / Short (face under the screen). Landscape: a YouTube video (face in a column beside
# the screen). SPLIT_TOP is where the screen panel ends: its height in portrait, its width in landscape.
FORMATS = {
    "portrait": {"W": 1080, "H": 1920, "split": 1056, "glyph": 38, "caption": 76},
    "landscape": {"W": 1920, "H": 1080, "split": 1344, "glyph": 30, "caption": 66},
}
FORMAT = "portrait"


def set_format(name: str) -> None:
    global W, H, SPLIT_TOP, GLYPH, FORMAT
    f = FORMATS[name]
    W, H, SPLIT_TOP, GLYPH, FORMAT = f["W"], f["H"], f["split"], f["glyph"], name


def landscape() -> bool:
    return FORMAT == "landscape"


def panel(layout: str, face_on: str = "bottom") -> dict:
    if layout in ("screen", "graphic"):
        return {"content": (0, 0, W, H), "face": None}
    if layout == "face":
        return {"content": None, "face": (0, 0, W, H)}
    if landscape():
        if layout == "pip":
            d = 300
            return {"content": (0, 0, W, H), "face": (W - 56 - d, H - 56 - d, d, d)}
        # face_on "bottom" means the face takes the trailing side: right in landscape
        if face_on == "top":
            return {"content": (W - SPLIT_TOP, 0, SPLIT_TOP, H), "face": (0, 0, W - SPLIT_TOP, H)}
        return {"content": (0, 0, SPLIT_TOP, H), "face": (SPLIT_TOP, 0, W - SPLIT_TOP, H)}
    if layout == "pip":
        return {"content": (0, 0, W, H), "face": (W - 120 - 330, 230, 330, 330)}
    if face_on == "top":
        return {"content": (0, H - SPLIT_TOP, W, SPLIT_TOP), "face": (0, 0, W, H - SPLIT_TOP)}
    return {"content": (0, 0, W, SPLIT_TOP), "face": (0, SPLIT_TOP, W, H - SPLIT_TOP)}


def render_panels(face_on: str) -> dict:
    """The panel table the renderer animates between (renderer/src/layout.ts): rects as {x,y,w,h}; a panel that is
    off collapses into the edge it leaves through, so morphs read as sliding in and out."""
    r = lambda t: dict(zip("xywh", t))
    out = {}
    for lay in ("face", "screen", "graphic", "pip", "split", "splitgraphic"):
        p = panel(lay, face_on)
        c, f = p["content"], p["face"]
        if c is None:  # the content leaves through the top (portrait) / the leading side (landscape)
            c = (0, 0, 0, H) if landscape() else (0, 0, W, 0)
        if f is None:  # the face leaves through the bottom / the trailing side
            f = (W, 0, 0, H) if landscape() else (0, H, W, 0)
        out[lay] = {"content": r(c), "face": r(f), "faceRadius": (f[2] / 2 if lay == "pip" else 0),
                    "contentOpacity": 0 if lay == "face" else 1, "faceOpacity": 0 if lay in ("screen", "graphic") else 1}
    return out


def text_box(layout: str, face_on: str) -> tuple[int, int]:
    """(x, width) of the band captions and keyword pops are centred in: over the screen side in a landscape split."""
    if landscape():
        if layout in ("split", "splitgraphic"):
            c = panel(layout, face_on)["content"]
            return c[0] + 60, c[2] - 120
        return 260, W - 520
    return 60, W - 120


def shows_screen(layout: str) -> bool:
    return layout in ("split", "screen", "pip")


def shows_face(layout: str) -> bool:
    return layout in ("split", "face", "pip", "splitgraphic")


# --------------------------------------------------------------------------- cutting

def build_segments(plan: dict, words: list[dict], duration: float) -> tuple[list[dict], dict]:
    """Source ranges to play, in order, and word index -> output time (seconds)."""
    drop = set(plan.get("drop_words") or [])
    seq = []
    for r in plan["keep"]:
        run = [i for i in range(r["from"], r["to"] + 1) if i not in drop and not is_filler(words[i]["w"])]
        if run:
            seq.append(run)
    segs = []
    for run in seq:
        cur = [run[0]]
        for i in run[1:]:
            prev = words[cur[-1]]
            if i == cur[-1] + 1 or all(is_filler(words[j]["w"]) or j in drop for j in range(cur[-1] + 1, i)):
                if words[i]["s"] - prev["e"] <= MAX_PAUSE:
                    cur.append(i)
                    continue
            segs.append(cur)
            cur = [i]
        segs.append(cur)
    out = []
    for g in segs:
        a, b = words[g[0]], words[g[-1]]
        s = a["s"] - PAD_BEFORE
        e = b["e"] + PAD_AFTER
        # never let padding pull in a neighbouring word that was cut
        if g[0] > 0:
            s = max(s, words[g[0] - 1]["e"] + 0.02 if words[g[0] - 1]["e"] < a["s"] else s)
        if g[-1] + 1 < len(words) and (g[-1] + 1) not in g:
            nxt = words[g[-1] + 1]
            if nxt["s"] > b["e"]:
                e = min(e, nxt["s"] - 0.02)
        s, e = max(0.0, s), min(duration, max(e, b["e"]))
        s, e = math.floor(s * FPS) / FPS, math.ceil(e * FPS) / FPS
        if e - s >= 3 / FPS:
            out.append({"src": s, "src_end": e, "words": g})
    # merge segments that are contiguous in source (a removed filler with no real gap)
    merged = []
    for sgm in out:
        if merged and abs(sgm["src"] - merged[-1]["src_end"]) < 1e-6:
            merged[-1]["src_end"] = sgm["src_end"]
            merged[-1]["words"] += sgm["words"]
        else:
            merged.append(sgm)
    t = 0.0
    wmap = {}
    for sgm in merged:
        sgm["out"] = t
        for i in sgm["words"]:
            w = words[i]
            wmap[i] = (t + max(0.0, w["s"] - sgm["src"]), t + min(sgm["src_end"], w["e"]) - sgm["src"])
        t += sgm["src_end"] - sgm["src"]
        sgm["out_end"] = t
    return merged, wmap


def out_time(i: int, wmap: dict, words: list[dict], start: bool = True) -> float | None:
    if i in wmap:
        return wmap[i][0 if start else 1]
    # a dropped word: use the next kept one (start) or previous (end)
    keys = sorted(wmap)
    if not keys:
        return None
    if start:
        later = [k for k in keys if k >= i]
        return wmap[later[0]][0] if later else wmap[keys[-1]][1]
    earlier = [k for k in keys if k <= i]
    return wmap[earlier[-1]][1] if earlier else wmap[keys[0]][0]


def out_to_master(t: float, segs: list[dict]) -> float:
    for s in segs:
        if s["out"] <= t < s["out_end"] + 1e-6:
            return s["src"] + (t - s["out"])
    return segs[-1]["src_end"] if segs else 0.0


def master_to_out(m: float, segs: list[dict]) -> float | None:
    for s in segs:
        if s["src"] <= m <= s["src_end"]:
            return s["out"] + (m - s["src"])
    return None


def master_to_out_after(m: float, segs: list[dict]) -> float | None:
    """Output time of master time m, or of the first kept moment after it if m was cut."""
    t = master_to_out(m, segs)
    if t is not None:
        return t
    later = [s for s in segs if s["src"] > m]
    return min(later, key=lambda s: s["src"])["out"] if later else None


# --------------------------------------------------------------------------- screen targets

def resolve_box(target: str, t_master: float, ocr: dict, screen: dict) -> list | None:
    """Box (source px) for a text id or activity id, as it was on screen near time t."""
    if not target or target == "overview":
        return None
    tid = target.split(":")[-1]
    if tid.startswith("A"):
        ev = next((e for e in screen["events"] if e["id"] == tid), None)
        return list(ev["box"]) if ev else None
    best, best_d = None, 1e9
    for frame in ocr["frames"]:
        for it in frame["items"]:
            if it["id"] == tid:
                d = (t_master - frame["t"]) if frame["t"] <= t_master + 0.5 else (frame["t"] - t_master) * 3
                if d < best_d:
                    best, best_d = it["box"], d
    return list(best) if best else None


def keyframe_at(ocr: dict, t_master: float) -> dict | None:
    frames = [f for f in ocr["frames"] if f["t"] <= t_master + 0.3] or ocr["frames"][:1]
    return frames[-1] if frames else None


def text_mass(box: list | None, t_master: float, ocr: dict, bounds: list, height: int) -> list | None:
    """The text that is actually inside `box` (or, for an overview, the main text block on screen).
    A full-width selection bar or a whole-screen change box becomes the lines of text in it, left-aligned."""
    kf = keyframe_at(ocr, t_master)
    if not kf:
        return box
    items = [it["box"] for it in kf["items"]]
    if box is None:  # overview: the body of the window, not the menu bar / status bar / taskbar
        lo, hi = bounds[1] + height * 0.08, bounds[1] + bounds[3] - height * 0.06
        items = [b for b in items if b[1] > lo and b[1] + b[3] < hi]
        if not items:
            return None
        # the densest vertical stretch of text: rows with the most text boxes
        xs0 = sorted(b[0] for b in items)
        x0 = xs0[len(xs0) // 10]
        x1 = sorted(b[0] + b[2] for b in items)[int(len(items) * 0.85)]
        y0 = min(b[1] for b in items)
        y1 = max(b[1] + b[3] for b in items)
        return [x0, y0, max(200, x1 - x0), y1 - y0]
    bx, by, bw, bh = box
    pad = 8
    def vov(b):  # vertical overlap as a fraction of the text line's height
        return max(0, min(b[1] + b[3], by + bh + pad) - max(b[1], by - pad)) / max(1, b[3])
    inside = [b for b in items if b[0] < bx + bw + pad and b[0] + b[2] > bx - pad and vov(b) >= 0.5]
    if not inside:
        return box
    x0 = min(b[0] for b in inside); y0 = min(min(b[1] for b in inside), by)
    x1 = max(b[0] + b[2] for b in inside); y1 = max(max(b[1] + b[3] for b in inside), by + bh)
    if bw > 2 * (x1 - x0):  # e.g. a selection highlight spanning the editor: frame its text, keep a little left margin
        return [max(bx, x0 - 20), y0, x1 - max(bx, x0 - 20), y1 - y0]
    if (x1 - x0) > 1.6 * bw and bw >= 60:  # the change is part of a longer line (text typed at its end): keep its
        lead = min(140, bx - x0)              # span, with a little of what comes before it on the line for context
        return [bx - lead, y0, bw + lead, y1 - y0]
    return [min(bx, x0), y0, max(bx + bw, x1) - min(bx, x0), y1 - y0]


def line_start(box: list, ocr: dict, t_master: float, span: float = 80) -> float | None:
    """x where the code around `box` starts (its column's left edge, e.g. the indentation level of nearby lines), so a
    zoom keeps line starts in view. Only text close to the box counts: a sidebar or file tree is another column."""
    kf = keyframe_at(ocr, t_master)
    if not kf:
        return None
    bx, by, bw, bh = box
    xs = [it["box"][0] for it in kf["items"]
          if it["box"][1] < by + bh + span and it["box"][1] + it["box"][3] > by - span
          and bx - max(260, span * 0.6) <= it["box"][0] <= bx + 20]
    if not xs:
        return None
    # a code column has several lines starting at the same x; a lone item (a menu entry, a tab title) does not count
    own = [it["box"][0] for it in kf["items"] if abs(it["box"][1] - by) < max(bh, 12)
           and bx - max(260, span * 0.6) <= it["box"][0] <= bx + 20]
    col = [x for x in xs if sum(abs(x - y) <= 12 for y in xs) >= 2] + own
    return min(col) if col else None


def screen_em(ocr: dict) -> float:
    """The screen's text size: ink height of a full line (brackets, ascenders and descenders included), so the 75th
    percentile over all OCR lines rather than the median, which short lowercase words pull down."""
    hs = [it["ih"] for fm in ocr.get("frames", []) for it in fm["items"] if it.get("ih")]
    if hs:
        return float(np.percentile(hs, 75))
    return float(ocr.get("ink_h") or (ocr.get("text_h") or 20) * 0.62)


def ink_in(box: list, ocr: dict, t_master: float, default: float) -> float:
    """Glyph height of the text inside `box` (the text being framed, not the screen's median)."""
    kf = keyframe_at(ocr, t_master)
    if not kf:
        return default
    bx, by, bw, bh = box
    hs = [it.get("ih") for it in kf["items"] if it.get("ih")
          and it["box"][0] < bx + bw and it["box"][0] + it["box"][2] > bx
          and it["box"][1] < by + bh and it["box"][1] + it["box"][3] > by]
    return float(np.percentile(hs, 75)) if hs else default


def frame_for(box: list, zoom: str, pnl: tuple, text_h: float, bounds: list, left: float | None = None) -> tuple[float, float, float]:
    """Camera (cx, cy, scale) that frames `box` in panel `pnl`. Legibility first, then context."""
    pw, ph = pnl[2], pnl[3]
    bx, by, bw, bh = box
    want = {"tight": 1.25, "medium": 1.9, "wide": 3.2}[zoom]
    min_w = {"tight": 380, "medium": 720, "wide": 1150}[zoom]
    target_w = max(bw * want, min_w)
    s = pw / target_w
    s = min(s, ph * 0.7 / max(bh, 1))                      # the whole box must fit
    legible = GLYPH / max(text_h, 4)   # text_h here is glyph (ink) height in source px
    if zoom != "wide":
        s = max(s, min(legible, pw * 0.95 / max(bw, 1)))   # read it, unless the box itself would not fit
    if zoom == "wide":  # context, but not a thumbnail of the desktop: text stays at least small-readable
        s = max(s, min(0.62 * legible, pw * 0.98 / max(bw, 1)) if bw < bounds[2] * 0.9 else 0.62 * legible)
    s = min(s, 3.2)
    s = max(s, pw / bounds[2], ph / bounds[3])  # the renderer never shows past the screen's edges ("cover")
    cx = bx + bw / 2
    cy = by + bh / 2
    if bw > pw / s:  # the box is wider than the view (always, for a wide shot in a tall panel): show where lines start
        x0 = min(bx, left) if left is not None else bx
        return x0 + pw / s / 2 - SIDE_MARGIN / s, cy, s
    # a code line is left-aligned: if the box is narrower than the view, keep the line start in view with margin
    view_w = pw / s
    if zoom != "wide":
        x0 = min(bx, left) if left is not None else bx
        need = bx + bw - x0                               # line start .. end of the focus
        s_fit = (pw - 2 * SIDE_MARGIN) / max(need, 1)
        if need >= view_w - 2 * SIDE_MARGIN / s and s_fit >= 0.85 * legible and s_fit >= pw / bounds[2]:
            s, view_w = s_fit, pw / s_fit                 # zoom out a touch rather than cut the starts of lines
        if need < view_w - 2 * SIDE_MARGIN / s + 1:       # the line start and the box both fit: show from the line start
            cx = x0 + view_w / 2 - SIDE_MARGIN / s
        elif bw < view_w:
            cx = max(cx, bx + view_w / 2 - SIDE_MARGIN / s)
    return cx, cy, s


def overview(bounds: list, pnl: tuple) -> tuple[float, float, float]:
    bx, by, bw, bh = bounds
    s = max(pnl[2] / bw, pnl[3] / bh)  # cover; the renderer clamps anyway
    return bx + bw / 2, by + bh / 2, s


def cam_state(cam: dict, f: int) -> dict:
    """Where a camera has settled by frame f (the last key that started by then)."""
    ks = [k for k in cam["keys"] if k["f"] <= f] or cam["keys"][:1]
    return ks[-1]


def label_side(box: list, label: str, f: int, cam: dict | None, layout: str, face_on: str) -> str:
    """Put a spotlight label where it stays inside the panel: right of the box, else left, else above."""
    if not cam or not label:
        return "right"
    k = cam_state(cam, f)
    px, py, pw, ph = panel(layout, face_on)["content"]
    s = k["s"]
    left_out = px + pw / 2 + (box[0] - k["cx"]) * s
    right_out = px + pw / 2 + (box[0] + box[2] - k["cx"]) * s
    lw = 40 * 0.62 * len(label) + 40 + 22   # font 40, padding, gap
    if right_out + lw < px + pw - 24:
        return "right"
    if left_out - lw > px + 24:
        return "left"
    return "top"


# --------------------------------------------------------------------------- face camera

def face_at(track: list, t_master: float) -> list | None:
    if not track:
        return None
    ts = [r[0] for r in track]
    k = int(np.clip(np.searchsorted(ts, t_master), 0, len(track) - 1))
    return track[k]


def face_cam(track: list, t_master: float, pnl: tuple, default_box) -> tuple[float, float, float]:
    f = face_at(track, t_master)
    if f is None:
        if default_box:
            x, y, w, h = default_box
            f = [0, x + w / 2, y + h / 2, w, h, y + h * 0.4]
        else:
            return 0, 0, 0.01
    _, cx, cy, fw, fh, eye = f
    pw, ph = pnl[2], pnl[3]
    frac = 0.30 if ph > 1500 else 0.46 if ph < 500 else 0.40
    s = frac * ph / max(fh, 1)
    eye_target = 0.40 if ph > 1500 else 0.38
    return cx, eye + (0.5 - eye_target) * ph / s, s


# --------------------------------------------------------------------------- main compile

def compile_plan(plan: dict, words: list[dict], ctx: dict) -> dict:
    """ctx: duration, sources {id: {...}}, screen_id, face_id, screen_bounds, face_bounds, cam_mask,
    face_track, face_box, ocr, screen (analysis)."""
    set_format(ctx.get("format") or "portrait")
    segs, wmap = build_segments(plan, words, ctx["duration"])
    if not segs:
        raise RuntimeError("nothing to keep: the plan's keep ranges contain no speech")
    total = segs[-1]["out_end"]
    nfr = max(1, fr(total))
    face_on = plan.get("face_on", "bottom")
    has_face, has_screen = bool(ctx.get("face_id")), bool(ctx.get("screen_id"))
    ocr, screen = ctx.get("ocr") or {"frames": [], "texts": {}, "text_h": 20}, ctx.get("screen") or {"events": []}
    issues = []
    cut_frames = sorted({fr(s["out"]) for s in segs[1:]})

    # ---- shots -> layout keys
    shots = []
    for s in plan["shots"]:
        t = out_time(s["at"], wmap, words)
        if t is None:
            continue
        f = 0 if not shots else fr(t - 0.10)
        near_cut = [c for c in cut_frames if -9 <= c - f <= 5]
        hard = bool(near_cut)
        if near_cut:
            f = min(near_cut, key=lambda c: abs(c - f))
        shots.append({**s, "f": max(0, min(f, nfr - 1)), "hard": hard, "t_word": t})
    shots.sort(key=lambda s: s["f"])
    clean = []
    for s in shots:  # minimum hold
        if clean and s["f"] - clean[-1]["f"] < MIN_SHOT * FPS:
            prev_start = clean[-1]["f"]
            shift = prev_start + int(MIN_SHOT * FPS) - s["f"]
            if shift <= fr(0.6) and prev_start + int(MIN_SHOT * FPS) < nfr - int(MIN_SHOT * FPS):
                # both shots matter: let the earlier one have its minimum and start the later one a moment late
                issues.append(f"shot at word {s['at']} starts {shift / FPS:.2f}s late so the shot before it lasts {MIN_SHOT:.0f}s")
                clean.append({**s, "f": prev_start + int(MIN_SHOT * FPS), "hard": False})
                continue
            if len(clean) == 1 and prev_start == 0 and s["f"] >= 10:
                issues.append(f"shot at word {s['at']} came {s['f'] / FPS:.2f}s after the opening shot; merged")
            else:
                # too short to stand: the later shot is the new idea, so it takes over from where the earlier one began
                if s["f"] != prev_start:
                    issues.append(f"shot at word {clean[-1]['at']} lasted {(s['f'] - prev_start) / FPS:.2f}s; "
                                  f"replaced by the shot at word {s['at']}")
                clean[-1] = {**s, "f": prev_start, "hard": clean[-1]["hard"], "t_word": clean[-1]["t_word"]}
            continue
        if clean and s["layout"] == clean[-1]["layout"] and s.get("focus") == clean[-1].get("focus") \
                and s.get("zoom") == clean[-1].get("zoom") and s.get("graphic") == clean[-1].get("graphic"):
            continue
        clean.append(s)
    shots = clean
    for k, s in enumerate(shots):
        s["end"] = shots[k + 1]["f"] if k + 1 < len(shots) else nfr
    for k, s in enumerate(shots):
        # a shot about an activity (typing, output appearing) should not open on an empty screen while the speaker
        # announces it: start it just before the activity, as long as it still lasts a minimum shot
        fid = (s.get("focus") or "").split(":")[-1]
        if k == 0 or not fid.startswith("A"):
            continue
        ev = next((e for e in screen["events"] if e["id"] == fid), None)
        if not ev:
            continue
        t_act = master_to_out(ev["t0"] - 0.4, segs)
        if t_act is None:
            continue
        f_act = fr(t_act)
        if f_act - s["f"] > fr(0.7) and s["end"] - f_act >= MIN_SHOT * FPS and f_act - shots[k - 1]["f"] >= MIN_SHOT * FPS:
            issues.append(f"shot at word {s['at']} delayed {(f_act - s['f']) / FPS:.1f}s to when {fid} starts on screen")
            s["f"], s["hard"] = f_act, False
            shots[k - 1]["end"] = f_act
    if has_face and has_screen and ocr.get("frames"):
        # a full-height screen shot only works when there is enough content to fill a 1920-tall frame at a readable zoom;
        # a few lines of code would sit in a strip with empty editor around them, so put the face under them instead
        text_h0 = screen_em(ocr)
        sh = ctx["sources"][ctx["screen_id"]]["height"]
        for s in shots:
            if s["layout"] != "screen":
                continue
            t0, t1 = out_to_master(s["f"] / FPS, segs), out_to_master(max(s["f"], s["end"] - 1) / FPS, segs)
            heights = []
            for t in (t0, (t0 + t1) / 2, t1):
                m = text_mass(None, t, ocr, ctx["screen_bounds"], sh)
                heights.append(m[3] if m else 0)
            if max(heights) * GLYPH / text_h0 < 0.5 * H:
                issues.append(f"shot at word {s['at']}: only ~{max(heights):.0f}px of text on screen, not enough for a "
                              f"full-height screen shot; used split")
                s["layout"] = "split"
    # the first time the video leaves the full-frame face for other content, the face does not cut away: it shrinks
    # out of the full frame into part of it (a corner bubble over a screen, its half of a split) and the content
    # grows into the space. Over a full screen / graphic the bubble then leaves once the viewer has made the link.
    if has_face:
        k = next((k for k, s in enumerate(shots) if k and all(x["layout"] == "face" for x in shots[:k])
                  and s["layout"] != "face"), None)
        if k is not None:
            s = shots[k]
            tgt = {"screen": "pip", "graphic": "splitgraphic"}.get(s["layout"])
            if tgt and not (tgt == "pip" and not has_screen):
                if s["end"] - s["f"] >= fr(3.4):
                    first = {**s, "layout": tgt, "shrink": True, "end": s["f"] + fr(1.8)}
                    rest = {**s, "f": first["end"], "hard": False}
                    shots[k:k + 1] = [first, rest]
                else:
                    shots[k] = {**s, "layout": tgt, "shrink": True}
            else:
                shots[k] = {**s, "shrink": True}
    layouts = []
    for k, s in enumerate(shots):
        prev = layouts[-1] if layouts else None
        dur = SHRINK if s.get("shrink") else 0 if (k == 0 or s["hard"] or (prev and prev["layout"] == s["layout"])) else MORPH
        lk = {"f": s["f"], "layout": s["layout"], "dur": dur, "faceOn": face_on}
        if s.get("graphic"):
            lk["graphic"] = s["graphic"]
        layouts.append(lk)

    # ---- screen camera
    screen_cam = None
    if has_screen:
        bounds = ctx["screen_bounds"]
        keys = []
        ink_h = screen_em(ocr)
        for k, s in enumerate(shots):
            if not shows_screen(s["layout"]):
                continue
            pnl = panel(s["layout"], face_on)["content"]
            n_keys = len(keys)
            tm = out_to_master(s["t_word"], segs)
            box = resolve_box(s.get("focus", ""), tm, ocr, screen)
            if box is None and s.get("focus") not in (None, "", "overview"):
                issues.append(f"shot at word {s['at']}: focus {s['focus']} not found on screen near {tm:.1f}s; overview")
            zoom = s.get("zoom", "medium")
            if box is None:
                box, zoom = text_mass(None, tm, ocr, bounds, ctx["sources"][ctx["screen_id"]]["height"]), "wide"
            elif s.get("focus", "").split(":")[-1].startswith("A"):
                box = text_mass(box, tm + 0.5, ocr, bounds, 0)
            left = line_start(box, ocr, tm + 0.5) if box else None
            # the size of the text being framed (pages mix fonts), capped: brackets and braces inflate a line's ink
            text_h = min(ink_in(box, ocr, tm + 0.5, ink_h), ink_h * 1.15) if box else ink_h
            cx, cy, sc = frame_for(box, zoom, pnl, text_h, bounds, left) if box else overview(bounds, pnl)
            if box:  # every line in view should show its start, not just the ones next to the focus
                left2 = line_start(box, ocr, tm + 0.5, span=pnl[3] / sc / 2 - 10)
                if left2 is not None and left2 != left:
                    left = left2
                    cx, cy, sc = frame_for(box, zoom, pnl, text_h, bounds, left)
            prev_lay = shots[k - 1]["layout"] if k else None
            continuous = k > 0 and not s["hard"] and prev_lay == s["layout"]
            if continuous:
                f0 = max(shots[k - 1]["f"] + 6, fr(s["t_word"] - LEAD) - 4)
                keys.append({"f": f0, "cx": cx, "cy": cy, "s": sc, "dur": 17, "ease": "inout"})
            else:
                keys.append({"f": s["f"], "cx": cx, "cy": cy, "s": sc, "dur": MORPH if (k and not s["hard"]) else 0, "ease": "inout"})
            if s.get("focus", "").startswith("follow:"):
                tr = [p for p in follow_trail(screen, s["focus"].split(":")[-1]) if p[0] >= tm - 0.5]
                if tr:  # open where the typing starts, line start in view, not where it will end up
                    x0, y0 = tr[0][1], tr[0][2]
                    vw = pnl[2] / sc
                    lx = min(left, x0) if left is not None and x0 < left + vw - 2 * SIDE_MARGIN / sc else x0
                    x0 = lx + vw / 2 - SIDE_MARGIN / sc  # text is typed rightwards: start of the line at the left margin
                    keys[-1].update(cx=x0, cy=y0)
                keys += follow_keys(s, segs, screen, pnl, sc, cy, left)
            elif zoom == "wide" and (s["end"] - s["f"]) / FPS > 2.4 and box:
                # an establishing shot may be wide for a moment, then pushes in slowly until the text is readable
                tcx, tcy, tsc = frame_for(box, "medium", pnl, text_h, bounds, left)
                push = max(sc * 1.25, min(tsc, GLYPH / max(text_h, 4)))
                keys.append({"f": s["f"] + fr(1.0), "cx": cx * 0.5 + tcx * 0.5, "cy": cy * 0.4 + tcy * 0.6, "s": push,
                             "dur": max(20, s["end"] - s["f"] - fr(1.0)), "ease": "inout"})
            for kk in keys[n_keys:]:  # rendered glyph size, for the checks and the critic
                kk["g"] = round(text_h * kk["s"], 1)
        if not keys:
            cx, cy, sc = overview(bounds, panel("split", face_on)["content"])
            keys = [{"f": 0, "cx": cx, "cy": cy, "s": sc, "dur": 0}]
        keys.sort(key=lambda k: k["f"])
        if keys[0]["f"] > 0:
            keys.insert(0, {**keys[0], "f": 0, "dur": 0})
        screen_cam = {"source": ctx["screen_id"], "bounds": dict(zip("xywh", bounds)), "keys": keys,
                      "masks": ctx.get("cam_mask") or []}

    # ---- face camera
    face_cam_d = None
    if has_face:
        keys = []
        for k, s in enumerate(shots):
            if not shows_face(s["layout"]):
                continue
            pnl = panel("split" if s["layout"] == "splitgraphic" else s["layout"], face_on)["face"]
            tm = out_to_master(fr(s["f"]) / FPS if False else s["f"] / FPS, segs)
            cx, cy, sc = face_cam(ctx.get("face_track") or [], tm, pnl, ctx.get("face_box"))
            if s["layout"] == "face":  # tight = a punch-in close-up, wide = pulled back
                zf = {"tight": 1.28, "wide": 0.86}.get(s.get("zoom"), 1.0)
                cy += (1 - 1 / zf) * 0.06 * pnl[3] / sc if zf > 1 else 0  # keep the eyes high when punching in
                sc *= zf
            prev_lay = shots[k - 1]["layout"] if k else None
            dur = SHRINK if s.get("shrink") else 0 if (k == 0 or s["hard"]) else MORPH
            keys.append({"f": s["f"], "cx": cx, "cy": cy, "s": sc, "dur": dur, "ease": "inout"})
            # drift: follow the face slowly when it leaves a dead zone
            last = (cx, cy)
            for f in range(s["f"] + 45, s["end"], 30):
                ncx, ncy, nsc = face_cam(ctx.get("face_track") or [], out_to_master(f / FPS, segs), pnl, ctx.get("face_box"))
                if abs(ncx - last[0]) * sc > pnl[2] * 0.06 or abs(ncy - last[1]) * sc > pnl[3] * 0.06:
                    keys.append({"f": f, "cx": ncx, "cy": ncy, "s": sc, "dur": 24, "ease": "inout"})
                    last = (ncx, ncy)
        if not keys:
            cx, cy, sc = face_cam(ctx.get("face_track") or [], 0, (0, 0, W, H), ctx.get("face_box"))
            keys = [{"f": 0, "cx": cx, "cy": cy, "s": sc, "dur": 0}]
        if keys[0]["f"] > 0:
            keys.insert(0, {**keys[0], "f": 0, "dur": 0})
        face_cam_d = {"source": ctx["face_id"], "bounds": dict(zip("xywh", ctx["face_bounds"])), "keys": keys}
        blur = next((v for v in (ctx.get("blur_cli"), plan.get("background_blur"), ctx.get("blur")) if v is not None), False)
        if blur and (ctx.get("face_track") or ctx.get("face_box")):
            # the subject follows the face track (sampled every 6 output frames; the renderer interpolates)
            trk, sizes = [], []
            for f in range(0, nfr + 6, 6):
                fa = face_at(ctx.get("face_track") or [], out_to_master(min(f, nfr - 1) / FPS, segs))
                if fa is None:
                    x, y, w_, h_ = ctx["face_box"]
                    fa = [0, x + w_ / 2, y + h_ / 2, w_, h_, 0]
                trk.append({"f": f, "x": round(fa[1], 1), "y": round(fa[2], 1), "w": round(fa[3], 1), "h": round(fa[4], 1)})
                sizes.append(fa[4])
            face_cam_d["blur"] = {"px": round(max(6.0, float(np.median(sizes)) * 0.055), 1), "track": trk}

    # ---- segments (+ punch-ins on facecam jump cuts)
    layout_at = lambda f: next((l["layout"] for l in reversed(layouts) if l["f"] <= f), layouts[0]["layout"])
    out_segs, punch = [], 1.0
    for k, s in enumerate(segs):
        a, b = fr(s["out"]), fr(s["out_end"])
        if k and shows_face(layout_at(a)) and layout_at(a) == layout_at(a - 1) and a not in {l["f"] for l in layouts}:
            punch = 1.0 if punch > 1.0 else 1.12   # a jump cut on the face: alternate the framing
        elif k:
            punch = 1.0
        starts = {}
        for sid, off in ctx["offsets"].items():
            starts[sid] = round(s["src"] + off, 4)
        out_segs.append({"from": a, "to": max(a + 1, b), "starts": starts, "punch": punch})
    out_segs[-1]["to"] = nfr
    for k in range(1, len(out_segs)):
        out_segs[k - 1]["to"] = out_segs[k]["from"]

    # ---- captions
    reps = plan.get("replacements") or {}
    rep = {k.lower(): v for k, v in reps.items() if not k.strip().isdigit()}
    rep_at = {int(k): v for k, v in reps.items() if k.strip().isdigit()}  # one word, by index ("" hides it)
    emph = set(plan.get("emphasis") or [])
    cap = plan.get("captions") or {}
    style = plan.get("caption_style") or "clean"
    toks = []
    for s in segs:
        for i in s["words"]:
            w = words[i]
            raw = w["w"]
            bare = re.sub(r"^\W+|\W+$", "", raw)
            if not bare:
                continue
            txt = raw
            if i in rep_at:
                if not rep_at[i]:
                    continue
                txt = raw.replace(bare, rep_at[i])
            elif bare.lower() in rep:
                txt = raw.replace(bare, rep[bare.lower()])
            txt = re.sub(r"[,.;:]+$", "", txt)
            a, b = wmap[i]
            toks.append({"i": i, "text": txt, "a": a, "b": b, "end_punct": bool(re.search(r"[.?!,;:]$", raw)),
                         "stop": bool(re.search(r"[.?!]$", raw)), "comma": bool(re.search(r"[,;:]$", raw))})
    cap_pages = build_caption_pages(toks, plan, emph, layout_at, sorted(l["f"] for l in layouts), nfr, face_on, style,
                                    cap, caption_y, W, H, SPLIT_TOP,
                                    FORMATS[FORMAT]["caption"] if style == "clean" else round(FORMATS[FORMAT]["caption"] * 0.95),
                                    landscape())
    for pg in cap_pages:  # the band each page is centred in (stack pages carry their own region)
        pg["x"], pg["w"] = text_box(layout_at(pg["from"]), face_on)
        if landscape() and shows_screen(layout_at(pg["from"])) and pg.get("mode") != "stack":
            pg["plate"] = True  # over a light / busy screen a caption needs a backing, like YouTube subtitles

    # ---- overlays
    overlays = []
    if plan.get("hook"):
        # the hook belongs to the opening shot: it must not spill over the first screen cut (it would cover the code)
        first_cut = next((l["f"] for l in layouts if l["f"] > 0), nfr)
        overlays.append({"kind": "title", "from": 0, "to": min(nfr, fr(2.6), max(first_cut - 2, fr(1.2))),
                         "text": plan["hook"], "y": 150 if landscape() else 250, "x": 70 if not landscape() else 360, "w": 940 if not landscape() else W - 720})
    for sp in plan.get("spotlights") or []:
        a, b = out_time(sp["at"], wmap, words), out_time(sp["to"], wmap, words, start=False)
        if a is None or b is None:
            continue
        tm = out_to_master(a, segs)
        box = resolve_box(sp["target"], tm, ocr, screen)
        if box and sp["target"].startswith("A"):
            box = text_mass(box, tm + 0.5, ocr, ctx.get("screen_bounds") or [0, 0, 1, 1], 0)
        if not box:
            issues.append(f"spotlight {sp['target']} not on screen near {tm:.1f}s; dropped")
            continue
        f0, f1 = fr(a) - 3, max(fr(b) + 8, fr(a) + 36)
        if sp["target"].startswith("T"):  # text that is not on screen yet cannot be pointed at
            seen = [fm["t"] for fm in ocr["frames"] if any(it["id"] == sp["target"] for it in fm["items"])]
            first = master_to_out_after(min(seen), segs) if seen else None
            if first is not None and fr(first) > f0:
                if f1 - fr(first) < 24:
                    issues.append(f"spotlight {sp['target']} at word {sp['at']}: the text only appears at the very end; dropped")
                    continue
                f0 = fr(first)
        if not shows_screen(layout_at(f0 + 3)):
            issues.append(f"spotlight {sp['target']} at word {sp['at']} while the screen is not visible; dropped")
            continue
        overlays.append({"kind": "spotlight", "from": max(0, f0), "to": min(nfr, f1), "box": dict(zip("xywh", box)),
                         "label": sp.get("label") or "", "dim": 0.28,
                         "labelSide": label_side(box, sp.get("label") or "", f0 + 6, screen_cam, layout_at(f0 + 6), face_on)})
    for kw in plan.get("keywords") or []:
        a, b = out_time(kw["at"], wmap, words), out_time(kw["to"], wmap, words, start=False)
        if a is None or b is None:
            continue
        f0 = fr(a) - 2
        f1 = max(fr(b) + 6, f0 + 30)
        norm = lambda t: re.sub(r"[^a-z0-9+]", "", t.lower())
        shown = " ".join(norm(w["text"]) for pg in cap_pages if pg["from"] < f1 and pg["to"] > f0 for w in pg["words"])
        if len(kw["text"].split()) <= 2 and norm(kw["text"]) and all(norm(t) in shown.split() for t in kw["text"].split()):
            issues.append(f"keyword '{kw['text']}' at word {kw['at']} only repeats the caption on screen; dropped")
            continue
        kx, kw_ = text_box(layout_at(f0), face_on)
        overlays.append({"kind": "keyword", "from": max(0, f0), "to": min(nfr, f1), "text": kw["text"],
                         "y": keyword_y(layout_at(f0), face_on), "accent": True, "x": kx, "w": kw_})

    for lt in plan.get("lower_thirds") or []:  # name / role tags, bottom-left, clear of the captions
        a = out_time(lt["at"], wmap, words)
        if a is None:
            continue
        b = out_time(lt.get("to", lt["at"]), wmap, words, start=False) or a
        f0 = fr(a)
        overlays.append({"kind": "lowerthird", "from": f0, "to": min(nfr, max(fr(b), f0 + fr(3.2))), "text": lt["title"],
                         "sub": lt.get("sub") or "", "x": 80 if landscape() else 60,
                         "y": H - 400 if landscape() else 1130, "scale": 1.35 if landscape() else 1.15})

    # one spotlight at a time: an earlier one ends (fades) before the next begins
    spots = sorted((o for o in overlays if o["kind"] == "spotlight"), key=lambda o: o["from"])
    for p_, n_ in zip(spots, spots[1:]):
        if p_["to"] > n_["from"] - 2:
            p_["to"] = max(p_["from"] + 12, n_["from"] - 2)
    # captions step out of the way of a spotlighted line (projected through the camera onto the frame)
    if screen_cam:
        for o in spots:
            cams = [c for c in screen_cam["keys"] if c["f"] <= o["from"] + 10] or screen_cam["keys"][:1]
            c = cams[-1]
            lay = layout_at(o["from"] + 3)
            p = panel(lay, face_on)["content"]
            if not p:
                continue
            bd = screen_cam["bounds"]  # the renderer keeps the view inside the recording: clamp like it does
            half = p[3] / 2 / c["s"]
            cy_ = min(max(c["cy"], bd["y"] + half), bd["y"] + bd["h"] - half) if bd["h"] > 2 * half else bd["y"] + bd["h"] / 2
            y0 = p[1] + p[3] / 2 + (o["box"]["y"] - cy_) * c["s"]
            y1 = y0 + o["box"]["h"] * c["s"]
            for pg in cap_pages:
                # a caption near the pointed-at text (or the lines around it) moves well away from it
                if pg["to"] > o["from"] and pg["from"] < o["to"] and y0 - 170 < pg["y"] < y1 + 170:
                    if landscape():
                        cands = [H - 170, 140]
                    elif lay in ("split", "splitgraphic"):
                        cands = [SPLIT_TOP + 190, H - 420] if face_on == "bottom" else [H - SPLIT_TOP - 190, 420]
                    else:
                        cands = [330, 1440, 960]
                    pg["y"] = int(max(cands, key=lambda y: min(abs(y - y0), abs(y - y1))))

    # personal data on screen (student / phone numbers, emails, keys) is blurred wherever OCR saw it
    if screen_cam and plan.get("redact", True) is not False:
        extra = [x.lower() for x in (plan.get("redact") if isinstance(plan.get("redact"), list) else [])]
        bad = {k for k, v in (ocr.get("texts") or {}).items() if is_private(v) or any(x in v.lower() for x in extra)}
        times = sorted(fm["t"] for fm in ocr.get("frames", []))
        seen = {}  # (id, box) -> sample times
        for fm in ocr.get("frames", []):
            for it in fm["items"]:
                if it["id"] in bad:
                    seen.setdefault((it["id"], tuple(it["box"])), []).append(fm["t"])
        for (tid, bx), ts in seen.items():
            ts = sorted(ts)
            runs = [[ts[0], ts[0]]]
            for t in ts[1:]:  # bridge consecutive sightings unless a sample in between lost the text
                if any(runs[-1][1] < u < t for u in times if u not in ts):
                    runs.append([t, t])
                else:
                    runs[-1][1] = t
            x, y, w_, h_ = bx
            for m0, m1 in runs:
                m0, m1 = m0 - 1.0, m1 + 1.0
                for sg in segs:  # each kept piece of [m0, m1]
                    a_, b_ = max(m0, sg["src"]), min(m1, sg["src_end"])
                    if b_ <= a_:
                        continue
                    f0, f1 = fr(sg["out"] + a_ - sg["src"]), fr(sg["out"] + b_ - sg["src"]) + 1
                    overlays.append({"kind": "redact", "from": max(0, f0), "to": min(nfr, f1),
                                     "box": {"x": x - 6, "y": y - 4, "w": w_ + 12, "h": h_ + 8}})
        if bad:
            issues.append(f"blurred personal data on screen: {', '.join(sorted(bad))}")

    # ---- graphics (word indices -> frames)
    def wf(i):
        t = out_time(int(i), wmap, words)
        return fr(t) if t is not None else 0
    graphics = []
    for g in plan.get("graphics") or []:
        g = dict(g)
        if g["kind"] == "flow":
            g["nodes"] = [{**n, "at": wf(n["at"]), "icon": icon_glyph(n.get("icon"))} for n in g.get("nodes", [])]
            g["edges"] = [{**e, "at": wf(e["at"])} for e in g.get("edges", [])]
            g["direction"] = g.get("direction") or "down"
        elif g["kind"] == "list":
            g["items"] = [{**it, "at": wf(it["at"])} for it in g.get("items", [])]
            g["title"] = g.get("title") or ""
        elif g["kind"] == "compare":
            for side in ("left", "right"):
                c = g.get(side) or {"title": "", "items": []}
                g[side] = {"title": c.get("title", ""), "items": [{**it, "at": wf(it["at"])} for it in c.get("items", [])]}
        elif g["kind"] == "statement":
            g["at"] = wf(g.get("at", 0))
            g["text"] = g.get("text", "")
        elif g["kind"] == "code":
            g["at"] = wf(g.get("at", 0))
            g["highlight"] = [{**h, "at": wf(h["at"])} for h in g.get("highlight", [])]
            g["lines"] = g.get("lines", [])
        elif g["kind"] in ("browser", "media", "stat", "chapter"):
            g["at"] = wf(g.get("at", 0))
            if g["kind"] == "stat":
                g["value"] = str(g.get("value", ""))
            if g["kind"] == "chapter":
                g["title"] = g.get("title", "")
            if g["kind"] == "browser" and g.get("steps"):
                g["steps"] = [{**st, "at": wf(st["at"])} for st in g["steps"] if st.get("find")]
        elif g["kind"] == "chart":
            g["bars"] = [{**b, "at": wf(b["at"]), "value": float(b.get("value", 0))} for b in g.get("bars", [])]
        shown = [l["f"] for l in layouts if l.get("graphic") == g["id"]]
        if g["kind"] in ("browser", "media"):
            # how long it is on screen (reel.py records the site / trims the clip to this)
            ends = [next((m["f"] for m in layouts if m["f"] > l["f"] and m.get("graphic") != g["id"]), nfr)
                    for l in layouts if l.get("graphic") == g["id"]]
            g["frames"] = max([e - f for e, f in zip(ends, shown)], default=fr(4.0))
            if g["kind"] == "browser":  # record the page at the shape of the window it is shown in, so it fills it
                l0 = next(l for l in layouts if l.get("graphic") == g["id"]) if shown else {"layout": "graphic", "faceOn": "bottom"}
                c = panel(l0["layout"], l0.get("faceOn", "bottom"))["content"] or (0, 0, W, H)
                pw, ph = c[2], c[3]
                tb = (210 + 560) if ph > 1500 else 230 if pw > 1600 else 0
                m, bar = (120, 64) if pw > 1400 else (34, 58)
                g["aspect"] = round(min(1.9, max(0.6, (pw - 2 * m) / max(1, ph - tb - 2 * m - bar))), 2)
        if shown:  # the graphic must never open empty: its first element is there when its shot starts
            f0 = min(shown) + 4
            if g["kind"] == "stat":  # the label is up from the start; the number counts up on its word
                g["show"] = f0
                g["at"] = max(g["at"], f0)
            elif g["kind"] in ("statement", "code", "browser", "media", "chapter"):
                g["at"] = min(g["at"], f0)
            else:
                groups = [g.get("nodes")] if g["kind"] == "flow" else [g.get("items")] if g["kind"] == "list" \
                    else [g.get("bars")] if g["kind"] == "chart" else [g["left"]["items"], g["right"]["items"]]
                ats = [x["at"] for grp in groups for x in (grp or [])]
                if ats and min(ats) > f0:
                    first = min(ats)
                    for grp in groups:
                        for x in grp or []:
                            if x["at"] == first:
                                x["at"] = f0
        if g["kind"] == "browser" and g.get("steps"):
            # the recording starts playing once the URL is typed (Media.tsx): steps become seconds into the clip
            clip0 = round(g["at"] + 5 + len(re.sub(r"^https?://", "", g.get("url", "")).rstrip("/")) * 1.1)
            g["script"] = [{"t": round(max(0.4, (st["at"] - clip0) / FPS), 2), "find": st["find"],
                            "do": st.get("do", "highlight")} for st in g.pop("steps")]
        graphics.append(g)

    # ---- sound effects
    sfx = []
    last_whoosh = -99.0
    for k, l in enumerate(layouts[1:], 1):
        t = l["f"] / FPS
        changed_kind = group(l["layout"]) != group(layouts[k - 1]["layout"])
        if changed_kind and t - last_whoosh >= 3.5:
            sfx.append({"t": max(0.0, t - 0.12), "kind": "whoosh"})
            last_whoosh = t
    pops = sorted([o["from"] / FPS for o in overlays if o["kind"] in ("keyword", "spotlight")] +
                  [n["at"] / FPS for g in graphics for n in (g.get("nodes") or g.get("items") or [])])
    last = -99.0
    for t in pops:
        if t - last >= 1.2 and all(abs(t - s["t"]) > 0.25 for s in sfx):
            sfx.append({"t": t, "kind": "pop"})
            last = t
    sfx.sort(key=lambda s: s["t"])

    props = {  # (style: see captions)
        "fps": FPS, "width": W, "height": H, "durationInFrames": nfr,
        "sources": ctx["sources"], "screen": screen_cam, "face": face_cam_d, "layouts": layouts, "segments": out_segs,
        "captions": cap_pages, "overlays": overlays, "graphics": graphics, "splitTop": SPLIT_TOP,
        "format": FORMAT, "panels": render_panels(face_on),
        "theme": {"accent": plan.get("accent", "#FFD400"), "accent2": "#5CE1E6", "bg": "#0D1016", "text": "#fff",
                  "font": "Inter" if style == "clean" else "Poppins ExtraBold", "fontSerif": "Instrument Serif",
                  "captionStyle": style, "captionSize": FORMATS[FORMAT]["caption"] if style == "clean" else round(FORMATS[FORMAT]["caption"] * 0.95),
                  "captionUpper": bool(cap.get("upper", False))},
    }
    if props["screen"] is None:
        del props["screen"]
    if props["face"] is None:
        del props["face"]
    meta = {"segments": segs, "wmap": {str(k): v for k, v in wmap.items()}, "shots": shots, "sfx": sfx,
            "issues": issues, "total": total}
    return {"props": props, "meta": meta}


def group(layout: str) -> str:
    return {"face": "face", "graphic": "graphic", "splitgraphic": "graphic"}.get(layout, "screen")


ICONS = {"folder": "📁", "file": "📄", "inbox": "📥", "box": "📦", "check": "✅", "tick": "✅", "x": "❌", "cross": "❌",
         "save": "💾", "disk": "💾", "cloud": "☁️", "server": "🖥️", "computer": "💻", "laptop": "💻", "user": "👤",
         "person": "👤", "bug": "🐞", "fix": "🔧", "wrench": "🔧", "gear": "⚙️", "lock": "🔒", "key": "🔑", "clock": "⏱️",
         "time": "⏱️", "warning": "⚠️", "error": "❌", "idea": "💡", "bulb": "💡", "book": "📘", "code": "⌨️", "git": "🔀",
         "branch": "🔀", "database": "🗄️", "db": "🗄️", "globe": "🌐", "web": "🌐", "phone": "📱", "rocket": "🚀",
         "star": "⭐", "fire": "🔥", "chart": "📈", "search": "🔍", "camera": "📷", "mail": "✉️", "refresh": "🔄",
         "loop": "🔄", "cycle": "🔄", "brain": "🧠", "target": "🎯", "trash": "🗑️"}


PRIVATE = [r"\b\d{7,10}\b", r"[\w.+-]+@[\w-]+\.[\w.]+", r"\b(sk|pk|ghp|gho|xox[bp])[-_][A-Za-z0-9_-]{12,}",
           r"\b[A-Fa-f0-9]{32,}\b", r"\(?\d{3}\)?[ -]\d{3}-\d{4}\b"]


def is_private(text: str) -> bool:
    return any(re.search(p, text or "") for p in PRIVATE)


def icon_glyph(icon):
    """Directors name icons ("folder"); a bare word must never be drawn as text in the node."""
    if not icon:
        return None
    if not re.fullmatch(r"[A-Za-z _-]+", icon):
        return icon  # already a glyph
    return ICONS.get(icon.strip().lower().replace(" ", "_").split("_")[0])


def caption_y(layout: str, face_on: str) -> int:
    if landscape():  # YouTube: the lower third, clear of the player's controls
        return H - 170 if layout != "face" else H - 190
    if layout in ("split", "splitgraphic"):
        return SPLIT_TOP if face_on == "bottom" else H - SPLIT_TOP
    if layout == "face":
        return 1330
    if layout == "graphic":
        return 1470
    return 1440  # screen / pip: below the centred focus, above the platform UI


def keyword_y(layout: str, face_on: str) -> int:
    if landscape():
        return 150
    if layout in ("split", "splitgraphic"):
        # the face half is the speaker's mouth; over the screen, near the top; over a diagram, under it
        if layout == "splitgraphic":
            return 900 if face_on == "bottom" else 1900 - 900
        # over the screen it would sit on the code it names: put it in the room above the speaker's head instead
        return SPLIT_TOP + 140 if face_on == "bottom" else SPLIT_TOP - 140
    if layout == "face":
        return 560
    return 420


def follow_trail(screen: dict, eid: str) -> list:
    """The typing trail of an event plus the typing events just before/after it on the same row: one typing session
    is often split in two by a short pause, and the director may name either half."""
    evs = sorted(screen["events"], key=lambda e: e["t0"])
    ev = next((e for e in evs if e["id"] == eid), None)
    if not ev:
        return []
    def same_row(a, b):
        return min(a["box"][1] + a["box"][3], b["box"][1] + b["box"][3]) - max(a["box"][1], b["box"][1]) > 8
    group = [ev]
    for e in reversed([e for e in evs if e["t0"] < ev["t0"]]):
        if e.get("kind") == "typing" and same_row(e, group[0]) and group[0]["t0"] - e["t1"] < 1.2:
            group.insert(0, e)
    for e in [e for e in evs if e["t0"] > ev["t0"]]:
        if e.get("kind") == "typing" and same_row(e, group[-1]) and e["t0"] - group[-1]["t1"] < 1.2:
            group.append(e)
    # a trail point is the centre of what changed: it follows a caret, but for a whole line redrawn at once (a paste,
    # a file reload, a selection bar) it is just the middle of the row, which is not where anything happens
    return [p for e in group if e["box"][2] < 600 for p in (e.get("trail") or [])]


def follow_keys(shot: dict, segs: list[dict], screen: dict, pnl: tuple, sc: float, cy0: float, left=None) -> list[dict]:
    """Track an activity (typing, cursor) inside a shot with a dead zone: move only when it leaves the middle 50%."""
    trail = follow_trail(screen, shot["focus"].split(":")[-1])
    keys, cam = [], None
    for t, x, y in trail:
        to = master_to_out(t, segs)
        if to is None:
            continue
        f = fr(to)
        if f <= shot["f"] or f >= shot["end"]:
            continue
        if cam is None:
            cam = [x, y]
            continue
        vw, vh = pnl[2] / sc, pnl[3] / sc
        if left is not None:  # never scroll the line start out of view while the typing still fits beside it
            x = max(x, left + vw / 2 - SIDE_MARGIN / sc) if x + vw * 0.2 < left + vw else x
        if abs(x - cam[0]) > vw * 0.25 or abs(y - cam[1]) > vh * 0.25:
            cam = [x, y]
            keys.append({"f": f, "cx": x, "cy": y, "s": sc, "dur": 18, "ease": "inout"})
    return keys
