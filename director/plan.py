"""The director's plan: what the AI decides. Everything references word indices and on-screen ids, never pixels or seconds."""
from __future__ import annotations

import re

LAYOUTS = ["face", "split", "screen", "pip", "graphic", "splitgraphic"]

_items = {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "at": {"type": "integer"}},
                                      "required": ["text", "at"]}}

SCHEMA = {
    "type": "object",
    "properties": {
        "notes": {"type": "string", "description": "What you cut and why, the structure, anything you could not do."},
        "hook": {"type": "string", "description": "On-screen hook text for the first ~2.5 s, <= 7 words, or empty."},
        "keep": {"type": "array", "description": "Word ranges to keep, in output order (inclusive word indices).",
                 "items": {"type": "object", "properties": {"from": {"type": "integer"}, "to": {"type": "integer"},
                                                            "why": {"type": "string"}}, "required": ["from", "to"]}},
        "drop_words": {"type": "array", "items": {"type": "integer"},
                       "description": "Single words inside kept ranges to remove (stutters, repeated words). Fillers (um/uh) are removed automatically."},
        "shots": {"type": "array", "description": "Visual plan. Each shot starts at a kept word and lasts until the next shot.",
                  "items": {"type": "object", "properties": {
                      "at": {"type": "integer"},
                      "layout": {"enum": LAYOUTS},
                      "focus": {"type": "string", "description": "Screen target: a text id (T12), an activity id (A3), 'follow:A3' to track it, or 'overview'."},
                      "zoom": {"enum": ["tight", "medium", "wide"]},
                      "graphic": {"type": "string", "description": "graphic id for graphic/splitgraphic layouts"},
                      "why": {"type": "string"}}, "required": ["at", "layout"]}},
        "spotlights": {"type": "array", "items": {"type": "object", "properties": {
            "at": {"type": "integer"}, "to": {"type": "integer"}, "target": {"type": "string"}, "label": {"type": "string"}},
            "required": ["at", "to", "target"]}},
        "keywords": {"type": "array", "items": {"type": "object", "properties": {
            "at": {"type": "integer"}, "to": {"type": "integer"}, "text": {"type": "string"}}, "required": ["at", "to", "text"]}},
        "graphics": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string"},
            "kind": {"enum": ["flow", "list", "compare", "statement", "code", "browser", "media", "stat", "chapter", "chart"]},
            "value": {"type": "string", "description": "stat: the number as written, e.g. 1,000 or 3.5"},
            "prefix": {"type": "string"}, "suffix": {"type": "string"}, "label": {"type": "string"},
            "number": {"type": "string", "description": "chapter: e.g. 01"},
            "unit": {"type": "string"},
            "bars": {"type": "array", "items": {"type": "object", "properties": {
                "label": {"type": "string"}, "value": {"type": "number"}, "at": {"type": "integer"},
                "highlight": {"type": "boolean"}}, "required": ["label", "value", "at"]}},
            "url": {"type": "string", "description": "browser: the site to record"},
            "file": {"type": "string", "description": "media: inserts/<file> (image, GIF or clip)"},
            "caption": {"type": "string"},
            "title": {"type": "string"},
            "direction": {"enum": ["down", "right"]},
            "nodes": {"type": "array", "items": {"type": "object", "properties": {
                "id": {"type": "string"}, "label": {"type": "string"}, "at": {"type": "integer"}, "icon": {"type": "string"}},
                "required": ["id", "label", "at"]}},
            "edges": {"type": "array", "items": {"type": "object", "properties": {
                "from": {"type": "string"}, "to": {"type": "string"}, "at": {"type": "integer"}}, "required": ["from", "to", "at"]}},
            "items": _items,
            "numbered": {"type": "boolean"},
            "left": {"type": "object", "properties": {"title": {"type": "string"}, "items": _items}},
            "right": {"type": "object", "properties": {"title": {"type": "string"}, "items": _items}},
            "text": {"type": "string"}, "sub": {"type": "string"}, "at": {"type": "integer"},
            "lines": {"type": "array", "items": {"type": "string"}},
            "highlight": {"type": "array", "items": {"type": "object", "properties": {
                "line": {"type": "integer"}, "at": {"type": "integer"}}, "required": ["line", "at"]}},
        }, "required": ["id", "kind"]}},
        "caption_beats": {"type": "array", "description": "Caption effect for a run of words; unlisted words are captioned automatically.",
                          "items": {"type": "object", "properties": {"from": {"type": "integer"}, "to": {"type": "integer"},
                                                                     "mode": {"enum": ["phrase", "word", "hold", "stack"]}},
                                    "required": ["from", "to", "mode"]}},
        "background_blur": {"type": "boolean", "description": "soften the room behind the speaker (shallow depth of field)"},
        "lower_thirds": {"type": "array", "items": {"type": "object", "properties": {
            "at": {"type": "integer"}, "to": {"type": "integer"}, "title": {"type": "string"}, "sub": {"type": "string"}},
            "required": ["at", "title"]}},
        "asides": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "integer"}, "to": {"type": "integer"}},
                                              "required": ["from", "to"]}},
        "emphasis": {"type": "array", "items": {"type": "integer"}, "description": "word indices shown in the second accent colour"},
        "replacements": {"type": "object", "additionalProperties": {"type": "string"}},
        "caption_style": {"enum": ["clean", "bold"], "description": "clean (default): white sans, 1-2 words, emphasis words in a serif italic; bold: outlined, coloured active word (meme / high-energy)"},
        "captions": {"type": "object", "properties": {"enabled": {"type": "boolean"}, "words": {"type": "integer"},
                                                      "upper": {"type": "boolean"}}},
        "accent": {"type": "string"},
        "music": {"type": "string"},
        "music_db": {"type": "number"},
        "sfx": {"type": "boolean"},
        "face_on": {"enum": ["top", "bottom"]},
    },
    "required": ["notes", "keep", "shots"],
}

DEFAULTS = {"notes": "", "hook": "", "keep": [], "drop_words": [], "shots": [], "spotlights": [], "keywords": [],
            "graphics": [], "emphasis": [], "replacements": {}, "caption_style": "clean", "captions": {"enabled": True, "words": 3, "upper": False},
            "accent": "#FFD400", "music": "", "music_db": -24, "sfx": True, "face_on": "bottom"}


def normalize(plan: dict, words: list[dict], has_face: bool, has_screen: bool, text_ids: set, act_ids: set) -> tuple[dict, list[str]]:
    """Fill defaults and repair what can be repaired. Returns (plan, problems) so the director can be told."""
    p = {**DEFAULTS, **{k: v for k, v in plan.items() if v is not None}}
    p["captions"] = {**DEFAULTS["captions"], **(p.get("captions") or {})}
    problems = []
    n = len(words)
    keep = []
    for r in p["keep"]:
        a, b = int(r["from"]), int(r["to"])
        if a > b:
            a, b = b, a
        a, b = max(0, a), min(n - 1, b)
        if n and a <= b:
            keep.append({**r, "from": a, "to": b})
    if not keep and n:
        keep = [{"from": 0, "to": n - 1, "why": "default"}]
        problems.append("keep was empty: kept everything")
    p["keep"] = keep
    kept = set()
    for r in keep:
        kept.update(range(r["from"], r["to"] + 1))
    allowed = set(LAYOUTS)
    if not has_face:
        allowed -= {"face", "split", "pip"}
    if not has_screen:
        allowed -= {"screen", "split", "pip"}
    graph_ids = {g["id"] for g in p["graphics"]}
    shots = []
    for s in sorted(p["shots"], key=lambda s: order_of(s["at"], keep)):
        if s["at"] not in kept:
            near = nearest_kept(s["at"], keep)
            if near is None:
                continue
            problems.append(f"shot at word {s['at']} is not in a kept range; moved to {near}")
            s = {**s, "at": near}
        lay = s.get("layout", "split")
        if lay in ("graphic", "splitgraphic") and s.get("graphic") not in graph_ids:
            problems.append(f"shot at {s['at']}: graphic '{s.get('graphic')}' does not exist; using split")
            lay = "split"
        if lay == "splitgraphic" and not has_face:
            lay = "graphic"
        if lay not in allowed:
            fallback = "face" if "face" in allowed else "screen" if "screen" in allowed else "graphic"
            if lay in ("split", "pip", "face") and "screen" in allowed and not has_face:
                fallback = "screen"
            problems.append(f"shot at {s['at']}: layout {lay} needs a clip that is missing; using {fallback}")
            lay = fallback
        f = s.get("focus") or ""
        fid = f.split(":")[-1]
        if f and f != "overview" and fid not in text_ids and fid not in act_ids:
            problems.append(f"shot at {s['at']}: unknown focus '{f}'; using overview")
            f = "overview"
        shots.append({**s, "layout": lay, "focus": f or "overview", "zoom": s.get("zoom") or "medium"})
    if not shots:
        first = keep[0]["from"] if keep else 0
        lay = "split" if has_face and has_screen else "face" if has_face else "screen"
        shots = [{"at": first, "layout": lay, "focus": "overview", "zoom": "wide"}]
    if order_of(shots[0]["at"], keep) != 0:
        shots[0] = {**shots[0], "at": keep[0]["from"]}
    p["shots"] = shots
    for k in ("spotlights", "keywords"):
        good = []
        for o in p[k]:
            if o["at"] not in kept:
                problems.append(f"{k[:-1]} at word {o['at']} is not kept; dropped")
                continue
            if k == "spotlights" and o["target"] not in text_ids and o["target"] not in act_ids:
                problems.append(f"spotlight target {o['target']} unknown; dropped")
                continue
            good.append(o)
        p[k] = good
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(p.get("accent", ""))):
        p["accent"] = DEFAULTS["accent"]
    return p, problems


def order_of(i: int, keep: list[dict]) -> float:
    """Position of word i in output order (for sorting); words not kept sort by nearest kept."""
    pos = 0
    for r in keep:
        if r["from"] <= i <= r["to"]:
            return pos + (i - r["from"])
        pos += r["to"] - r["from"] + 1
    near = nearest_kept(i, keep)
    return order_of(near, keep) if near is not None and near != i else 1e9


def nearest_kept(i: int, keep: list[dict]):
    best = None
    for r in keep:
        for c in (r["from"], r["to"]):
            if best is None or abs(c - i) < abs(best - i):
                best = c
        if r["from"] <= i <= r["to"]:
            return i
    return best
