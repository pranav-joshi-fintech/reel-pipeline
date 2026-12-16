"""Catalogue the CapCut library assets this machine can use.

Scans every draft in CapCut's project folder for library assets (animations, effects, filters, fonts, stickers,
transitions) and records their resource id, name, kind and whether the asset is in the local cache (so it is sure
to load). Writes .cache/capcut_catalogue.json.

    python -m director.capcut_catalogue
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DRAFTS = Path(os.path.expandvars(r"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft"))
CACHE = Path(os.path.expandvars(r"%LOCALAPPDATA%\CapCut\User Data\Cache\effect"))


def walk(o, kind, out):
    """Collect every dict with a resource id, labelled with the materials list it came from."""
    if isinstance(o, dict):
        rid = o.get("resource_id") or o.get("effect_id")
        if rid and o.get("name"):
            e = out.setdefault(str(rid), {"name": o["name"], "kinds": set(), "types": set(), "category": o.get("category_name", "")})
            e["kinds"].add(kind)
            if o.get("type"):
                e["types"].add(o["type"])
        for v in o.values():
            walk(v, kind, out)
    elif isinstance(o, list):
        for v in o:
            walk(v, kind, out)


def build() -> dict:
    out: dict = {}
    for f in DRAFTS.glob("*/draft_content.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue  # encrypted or partial
        for kind, items in (d.get("materials") or {}).items():
            walk(items, kind, out)
    cached = {p.name for p in CACHE.iterdir()} if CACHE.exists() else set()
    return {rid: {"name": e["name"].strip(), "kinds": sorted(e["kinds"]), "types": sorted(e["types"]),
                  "category": e["category"].strip(), "cached": rid in cached} for rid, e in sorted(out.items())}


if __name__ == "__main__":
    cat = build()
    dst = Path(__file__).resolve().parents[1] / ".cache" / "capcut_catalogue.json"
    dst.parent.mkdir(exist_ok=True)
    dst.write_text(json.dumps(cat, indent=1, ensure_ascii=False), encoding="utf-8")
    by = {}
    for e in cat.values():
        by.setdefault(e["kinds"][0], []).append(e["name"] + ("" if e["cached"] else "*"))
    for k, names in sorted(by.items()):
        print(f"{k:24} {len(names):3}  {', '.join(names[:8])}")
    print(f"{len(cat)} assets -> {dst}  (* = not in local cache)")
