"""Caption editing: decide, beat by beat, HOW a line is captioned, the way a video-essay editor would.

Modes (renderer/src/Captions.tsx draws them):
- phrase: 2-3 words at a time, the default rhythm.
- word:   one word alone and big, on a beat (an emphasised word followed by a pause).
- hold:   a short line builds word by word and stays on screen to land (impact, a punchline, a number).
- stack:  a fast or list-like run piles up and fills the frame until there is no room left (overwhelm, a rush of
          information); older words dim, the frame darkens as it fills.

The director can set beats explicitly (plan.caption_beats: [{from, to, mode}] by word index) and mark asides
(plan.asides: [{from, to}], drawn smaller and quieter). Everything else is chosen here from the speech itself.
"""
from __future__ import annotations

import math
import re

FPS = 30
TAIL = {"phrase": 6, "word": 9, "hold": 16, "stack": 10}  # frames a page lingers after its last word
CHAR_W = 0.55          # average advance of Inter 600, in em
LINE_H = 1.12


def fr(t: float) -> int:
    return int(round(t * FPS))


def sentences(toks: list[dict]) -> list[list[dict]]:
    out, cur = [], []
    for k, t in enumerate(toks):
        cur.append(t)
        nxt = toks[k + 1] if k + 1 < len(toks) else None
        if t["stop"] or nxt is None or nxt["a"] - t["b"] >= 0.55:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def auto_mode(sent: list[dict], keys: set, last_stack_t: float, is_last: bool, gap_after: float,
              base_rate: float = 3.0) -> str:
    """phrase by default; hold for a short line that lands; stack only for a real rush: faster than this speaker's own
    usual pace, long enough to fill a screen, and never the opening line (the hook is read, not skimmed)."""
    n = len(sent)
    dur = max(0.2, sent[-1]["b"] - sent[0]["a"])
    rate = n / dur
    commas = sum(1 for t in sent[:-1] if t["comma"])
    has_key = any(t["i"] in keys for t in sent)
    if n <= 5 and (has_key or gap_after >= 0.3 or is_last or any(re.search(r"\d", t["text"]) for t in sent)):
        return "hold"
    rushed = rate >= max(3.3, 1.15 * base_rate)
    if sent[0]["a"] > 3.0 and sent[0]["a"] - last_stack_t > 6 and ((n >= 12 and rushed) or (commas >= 2 and n >= 10 and rate >= base_rate)):
        return "stack"
    return "phrase"


def chunk_phrase(sent: list[dict], keys: set, max_words: int, crosses) -> list[tuple[str, list[dict]]]:
    """Split a phrase-mode run into pages; an emphasised word on a beat gets a page of its own."""
    pages, cur = [], []
    for k, t in enumerate(sent):
        nxt = sent[k + 1] if k + 1 < len(sent) else None
        gap = (nxt["a"] - t["b"]) if nxt else 1.0
        beat = t["i"] in keys and (gap >= 0.22 or t["comma"] or t["stop"])
        if beat and len(sent) > 2:
            if cur:
                pages.append(("phrase", cur))
                cur = []
            pages.append(("word", [t]))
            continue
        if cur and (len(cur) >= max_words or sum(len(x["text"]) + 1 for x in cur) + len(t["text"]) > 22
                    or t["a"] - cur[-1]["b"] > 0.3 or cur[-1]["comma"] or crosses(cur[0]["a"], t["a"] + 0.05)):
            pages.append(("phrase", cur))
            cur = []
        cur.append(t)
    if cur:
        pages.append(("phrase", cur))
    return pages


def fit_size(chars: int, w: float, h: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, math.sqrt(w * h / (LINE_H * CHAR_W * max(chars, 1)))))


def stack_region(layout: str, face_on: str, W: int, H: int, split_top: int, wide: bool = False) -> dict:
    if wide:  # landscape: over the screen side of a split, else a centred block
        if layout in ("split", "splitgraphic"):
            x0 = 0 if face_on == "bottom" else W - split_top
            return {"x": x0 + 70, "y": 90, "w": split_top - 140, "h": H - 300}
        return {"x": 240, "y": 90, "w": W - 480, "h": H - 300}
    if layout in ("split", "splitgraphic"):
        if face_on == "bottom":
            return {"x": 80, "y": split_top + 70, "w": W - 160, "h": H - split_top - 330}
        return {"x": 80, "y": 220, "w": W - 160, "h": H - split_top - 300}
    return {"x": 80, "y": 290 if H > W else 120, "w": W - 160, "h": (H - 290 - 470) if H > W else H - 240}


def build_pages(toks: list[dict], plan: dict, emph: set, layout_at, lay_frames: list[int], nfr: int, face_on: str,
                style: str, cap: dict, caption_y, W: int, H: int, split_top: int, base_size: int,
                land: bool = False) -> list[dict]:
    if not toks or not cap.get("enabled", True):
        return []
    max_words = max(1, min(4, int(cap.get("words", 3))))
    if style == "clean":
        max_words = min(max_words, 3)
    forced = {}
    for b in plan.get("caption_beats") or []:
        m = b.get("mode")
        if m in TAIL:
            for i in range(int(b["from"]), int(b["to"]) + 1):
                forced[i] = (m, int(b["from"]))
    asides = set()
    for r in plan.get("asides") or []:
        asides.update(range(int(r["from"]), int(r["to"]) + 1))

    def crosses(a, b):
        return any(fr(a) < f <= fr(b) for f in lay_frames)

    # the speaker's usual pace (median over sentences), so "rushed" is relative to them
    rates = sorted(len(x) / max(0.2, x[-1]["b"] - x[0]["a"]) for x in sentences(toks) if len(x) >= 4)
    base_rate = rates[len(rates) // 2] if rates else 3.0

    # beats: director-forced runs first, the rest sentence by sentence
    beats: list[tuple[str, list[dict]]] = []
    free: list[dict] = []

    def flush_free():
        nonlocal free
        if not free:
            return
        sents = sentences(free)
        for k, s in enumerate(sents):
            nxt_a = sents[k + 1][0]["a"] if k + 1 < len(sents) else None
            gap = (nxt_a - s[-1]["b"]) if nxt_a is not None else 1.0
            last_stack = max([b[1][-1]["b"] for b in beats if b[0] == "stack"], default=-99)
            beats.append((auto_mode(s, emph, last_stack, nxt_a is None and t_is_last(s), gap, base_rate), s))
        free = []

    last_i = toks[-1]["i"]

    def t_is_last(s):
        return s[-1]["i"] == last_i

    cur_forced = None
    for t in toks:
        f = forced.get(t["i"])
        if f:
            flush_free()
            if cur_forced == f and beats and beats[-1][0] == f[0]:
                beats[-1][1].append(t)
            else:
                beats.append((f[0], [t]))
            cur_forced = f
        else:
            cur_forced = None
            free.append(t)
    flush_free()

    # beats never straddle a layout change (the caption's place depends on the layout)
    split_beats = []
    for mode, run in beats:
        cur = []
        for t in run:
            if cur and crosses(cur[0]["a"], t["a"] + 0.05):
                split_beats.append((mode, cur))
                cur = []
            cur.append(t)
        if cur:
            split_beats.append((mode, cur))

    raw_pages: list[tuple[str, list[dict]]] = []
    for mode, run in split_beats:
        if mode == "phrase":
            raw_pages += chunk_phrase(run, emph, max_words, crosses)
        elif mode == "stack":
            # fill the region, then start a fresh screen; never shrink below a readable size
            lay = layout_at(fr(run[0]["a"]) + 2)
            reg = stack_region(lay, face_on, W, H, split_top, land)
            budget = int(reg["w"] * reg["h"] / (LINE_H * CHAR_W * (48 if land else 62) ** 2))
            cur, chars = [], 0
            for t in run:
                if cur and chars + len(t["text"]) + 1 > budget:
                    raw_pages.append(("stack", cur))
                    cur, chars = [], 0
                cur.append(t)
                chars += len(t["text"]) + 1
            if cur:
                raw_pages.append(("stack", cur))
        elif mode == "hold" and sum(len(t["text"]) + 1 for t in run) > 70:
            # too long to hold in one block: hold the first part, then the rest
            half = len(run) // 2
            raw_pages += [("hold", run[:half]), ("hold", run[half:])]
        else:
            raw_pages.append((mode, run))

    # a word stranded alone by a layout change for a blink reads as a glitch: give it to the next page
    k = 0
    while k + 1 < len(raw_pages):
        mode, pg = raw_pages[k]
        nmode, npg = raw_pages[k + 1]
        if mode == "phrase" and nmode == "phrase" and len(pg) == 1 and npg[0]["a"] - pg[0]["a"] < 0.3:
            raw_pages[k + 1] = (nmode, pg + npg)
            del raw_pages[k]
            continue
        k += 1

    pages = []
    for k, (mode, pg) in enumerate(raw_pages):
        a = max(0, fr(pg[0]["a"]) - 1)
        nxt = max(0, fr(raw_pages[k + 1][1][0]["a"]) - 1) if k + 1 < len(raw_pages) else nfr
        b = min(nxt, fr(pg[-1]["b"]) + TAIL[mode])
        b = max(b, min(nxt, a + 12))
        ws = []
        for j, t in enumerate(pg):
            wa = fr(t["a"])
            wb = fr(pg[j + 1]["a"]) if j + 1 < len(pg) else b
            key = t["i"] in emph or (mode in ("hold", "word") and bool(re.search(r"\d", t["text"])))
            w = {"text": t["text"], "from": wa, "to": max(wa + 1, wb), "key": key}
            if t["i"] in asides:
                w["tone"] = "aside"
            ws.append(w)
        span = range(a, max(a + 1, b))
        lays = [layout_at(f) for f in span[::2]] or [layout_at(a)]
        major = max(set(lays), key=lays.count)
        page = {"from": a, "to": max(a + 1, b), "y": caption_y(major, face_on), "words": ws, "mode": mode}
        chars = sum(len(w["text"]) + 1 for w in ws)
        band = (split_top - 120 if major in ("split", "splitgraphic") else W - 520) if land else W - 120
        if mode == "word":  # big, but a long word (a URL) must still fit the width
            wide = 1.18 * 0.48 if ws[0]["key"] else CHAR_W
            page["size"] = round(min(base_size * 1.55, (band - 60) / (wide * max(chars, 1))))
        elif mode == "hold":
            # as big as the line allows on at most three lines: a short line lands big
            page["size"] = round(max(base_size * 0.85, min(base_size * 1.3, (2 if land else 3) * (band - 20) / (CHAR_W * max(chars, 1)))))
        elif mode == "stack":
            reg = stack_region(major, face_on, W, H, split_top, land)
            page["region"] = reg
            page["size"] = round(fit_size(chars, reg["w"], reg["h"] * 0.92, 48 if land else 62, 104 if land else 132))
            page["align"] = "left"
        pages.append(page)
    return pages
