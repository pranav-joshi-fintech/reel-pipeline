"""An automatic director: a complete plan from perception alone, no LLM.

It is what the pipeline falls back to when Claude is unavailable, the baseline the eval scores Claude against, and a
cross-check on Claude's plan (anything Claude keeps that the ear is sure is junk gets reported).

Editorial logic, in order:
- cuts: setup chatter, sign-offs, abandoned takes, retakes (keep the last), tangents, stutters (director/speech.py);
- shots: the hook and the takeaway on the face; screen activity shown while it is talked about (zoomed on it);
  text that is named is framed; nothing held longer than ~6 s without a change; graphics where the instructions ask;
- graphics: a flow for "a -> b -> c" in the instructions, a numbered list when the speaker counts ("one... two..."),
  a browser recording when a website is named;
- emphasis: what the instructions say to highlight, plus words the speaker stresses; the takeaway held on screen.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from .perceive import is_filler
from .speech import norm

MAX_SHOT = 6.0
NUMS = {"one": 1, "first": 1, "1": 1, "two": 2, "second": 2, "2": 2, "three": 3, "third": 3, "3": 3,
        "four": 4, "fourth": 4, "4": 4, "five": 5, "fifth": 5, "5": 5}


def keep_plan(words: list[dict], an: dict, instructions: str = "", min_conf: float = 0.7) -> dict:
    """keep ranges + drop_words from the speech analysis."""
    n = len(words)
    tangent_ok = bool(re.search(r"\btangent|side ?note|off.topic|story about|co-?op\b", instructions, re.I))
    cut = set()
    for c in an["candidates"]:
        if "words" in c:
            continue
        conf = c["conf"] + (0.25 if c["kind"] == "tangent" and tangent_ok else 0)
        if conf >= min_conf:
            cut.update(range(c["from"], c["to"] + 1))
    drop = sorted({i for c in an["candidates"] if "words" in c and c["conf"] >= min_conf for i in c["words"]} - cut)
    keep, cur = [], None
    for i in range(n):
        if i in cut:
            if cur:
                keep.append(cur)
                cur = None
            continue
        if cur is None:
            cur = {"from": i, "to": i}
        else:
            cur["to"] = i
    if cur:
        keep.append(cur)
    # a kept range made only of fillers is noise
    keep = [r for r in keep if any(not is_filler(words[i]["w"]) for i in range(r["from"], r["to"] + 1))]
    return {"keep": keep, "drop_words": drop}


def _kept_ids(plan: dict) -> list[int]:
    out = []
    for r in plan["keep"]:
        out += [i for i in range(r["from"], r["to"] + 1) if i not in set(plan["drop_words"])]
    return out


def _find_phrase(words, ids, label, after=-1):
    """The kept word where `label` is spoken (first after word `after`): windows of the label's length, spaces and
    punctuation ignored, so "useState" matches "use state" and "re-render" matches "re -renders"."""
    target = "".join(norm(x) for x in re.split(r"[\s\-_/]+", label) if norm(x))
    if not target:
        return None
    n_t = max(1, len(re.split(r"[\s\-_/]+", label.strip())))
    best, best_i = 0, None
    for k, i in enumerate(ids):
        if i <= after:
            continue
        for L in range(max(1, n_t - 1), n_t + 3):
            cand = "".join(norm(words[j]["w"]) for j in ids[k:k + L])
            if not cand:
                continue
            sc = fuzz.ratio(target, cand[:len(target) + 2])
            if sc > best:
                best, best_i = sc, i
        if best >= 92:
            break
    return best_i if best >= 82 else None


def _flows(instructions: str) -> list[list[str]]:
    out = []
    for line in re.split(r"[\n.;]", instructions):
        if "->" in line or "→" in line:
            parts = [p.strip(" :\"'") for p in re.split(r"->|→", line)]
            if len(parts) >= 2:
                parts[0] = re.sub(r"^.*?(?:diagram|flow|cycle|chart)[^:]*:\s*", "", parts[0], flags=re.I).strip() or parts[0]
                parts[0] = parts[0].split(":")[-1].strip()
                out.append([p for p in parts if p])
    return out


def _highlights(instructions: str) -> list[str]:
    out = []
    for m in re.finditer(r"\b(?:highlight|emphasi[sz]e|stress)\s+([^.\n]+)", instructions, re.I):
        for part in re.split(r",|\band\b", m.group(1)):
            p = part.strip(" \"'")
            if p and len(p) < 40:
                out.append(p)
    out += re.findall(r"\"([^\"]{2,30})\"", instructions)
    return out


BREAK = set("before after like because so while when if and but which that to than with".split())


def _clause(words, ids):
    """The first clause of these words: up to punctuation or a joining word, at most 5 words."""
    out = []
    for i in ids:
        w = words[i]["w"]
        if is_filler(w):
            continue
        if out and norm(w) in BREAK:
            break
        out.append(re.sub(r"[.,!?;:]+$", "", w))
        if re.search(r"[.,!?;:]$", w) or len(out) >= 5:
            break
    while out and norm(out[-1]) in ("the", "a", "an", "your", "you", "my"):
        out.pop()
    txt = " ".join(out)
    return txt[:1].upper() + txt[1:]


def _counted_items(words, ids, sents):
    """Speaker counts: "One. Do X. ... Two. Y ..." -> [{text, at}] (needs at least two counted items)."""
    idset = set(ids)
    found, want = [], 1
    for k, s in enumerate(sents):
        real = [i for i in range(s["from"], s["to"] + 1) if i in idset and not is_filler(words[i]["w"])]
        if not real or NUMS.get(norm(words[real[0]]["w"])) != want:
            continue
        label = _clause(words, real[1:])
        if not label and k + 1 < len(sents):
            nxt = sents[k + 1]
            label = _clause(words, [i for i in range(nxt["from"], nxt["to"] + 1) if i in idset])
        found.append({"text": label or f"#{want}", "at": real[0]})
        want += 1
    return found if len(found) >= 2 else []


SMALL = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "a": 1, "an": 1}
SCALE = {"hundred": 100, "thousand": 1000, "million": 1_000_000, "billion": 1_000_000_000}
APPROX = {"about", "around", "roughly", "nearly", "almost", "over", "like", "maybe", "approximately"}


def _numbers(words, ids, sents):
    """Numbers that carry a point: >= 10, a percentage or a multiplier ("3x"), said as digits or words.
    Returns [{at, value, prefix, suffix, label, sent}] (one per sentence at most)."""
    idset, out = set(ids), []
    for s in sents:
        sids = [i for i in range(s["from"], s["to"] + 1) if i in idset]
        k = 0
        while k < len(sids):
            n0 = norm(words[sids[k]]["w"])
            val, j = None, k
            m = re.fullmatch(r"(\d[\d,]*\.?\d*)(x|%)?", words[sids[k]]["w"].strip(".,!?").lower())
            if m:
                val, j = float(m.group(1).replace(",", "")), k + 1
                suffix = m.group(2) or ""
            elif n0 in SMALL and k + 1 < len(sids) and norm(words[sids[k + 1]]["w"]) in SCALE:
                val, j, suffix = SMALL[n0] * SCALE[norm(words[sids[k + 1]]["w"])], k + 2, ""
            elif n0 in SMALL and SMALL[n0] >= 10:
                val, j, suffix = SMALL[n0], k + 1, ""
            if val is None:
                k += 1
                continue
            while j < len(sids) and norm(words[sids[j]]["w"]) in SCALE:  # "two thousand", "3 million"
                val *= SCALE[norm(words[sids[j]]["w"])]
                j += 1
            if j < len(sids) and norm(words[sids[j]]["w"]) in ("percent", "times"):
                suffix = "%" if norm(words[sids[j]]["w"]) == "percent" else "x"
                j += 1
            if val >= 10 or suffix:
                before = [words[i]["w"].strip(".,!?") for i in sids[:k]]
                approx = bool(before) and norm(before[-1]) in APPROX
                while before and norm(before[-1]) in APPROX | {"a", "an", "the"}:
                    before.pop()
                after = [words[i]["w"].strip(".,!?") for i in sids[j:j + 4] if not is_filler(words[i]["w"])]
                label = " ".join(before[-5:] + (["…"] if before and after else []) + after).strip()
                out.append({"at": sids[k], "value": f"{val:,.0f}" if val == int(val) else f"{val:g}",
                            "prefix": "~" if approx else "", "suffix": suffix, "label": label[:1].upper() + label[1:], "sent": s})
                break
            k = j
    return out


def _sites(words, ids, instructions):
    from .brief import websites
    sites = websites(instructions)
    out = []
    for site in sites:
        base = site.split("/")[0].rsplit(".", 1)[0]
        at = _find_phrase(words, ids, re.sub(r"([a-z])([A-Z])", r"\1 \2", base).replace(".", " "))
        if at is None:
            # spoken as separate words: "learn with zero dot com"
            joined = [(i, "".join(norm(words[j]["w"]) for j in ids[k:k + 4])) for k, i in enumerate(ids)]
            at = next((i for i, j in joined if base.replace("-", "") in j), None)
        if at is not None:
            out.append((site, at))
    return out


def _site_steps(site, words, ids, at, end, instructions):
    """While a site is on screen, steer the recording to what is being said: a spoken phrase that matches a heading or
    button on the page (or one quoted in the instructions) gets the cursor and a highlight ring."""
    from .assets import scan_site
    try:
        outline = scan_site(site)
    except Exception:
        return []
    legal = re.compile(r"cookie|privacy|terms|skip to|sign in|log in|download", re.I)
    items = [it for it in outline.get("items", []) if it["y"] >= 0 and len(it["text"].split()) >= 2 and not legal.search(it["text"])]
    if not items:
        return []
    span = [i for i in ids if at <= i <= end]
    spoken = [norm(words[i]["w"]) for i in span]
    steps, last_t = [], -1e9
    for it in sorted(items, key=lambda it: it["y"]):
        want = [x for x in (norm(v) for v in it["text"].split()) if x]
        quoted = it["text"].lower().rstrip(".") in instructions.lower()
        best, sc = None, 0
        n = len(want)
        for k in range(len(span)):
            for m in (n - 1, n, n + 1):  # a word dropped or added when spoken
                if m < 2 or k + m > len(span):
                    continue
                v = fuzz.ratio(" ".join(want), " ".join(spoken[k:k + m]))
                if v > sc:
                    best, sc = span[k], v
        if best is not None and (sc >= 80 or (quoted and sc >= 70)) and words[best]["s"] - last_t > 1.2:
            steps.append({"at": best, "find": it["text"].rstrip(".").strip(), "do": "highlight"})
            last_t = words[best]["s"]
    steps.sort(key=lambda s: s["at"])
    return steps[:4]


def cold_open(plan: dict, words: list[dict], sents: list[dict], instructions: str) -> str | None:
    """"Start with the payoff: X" -> play the sentence that says X first (a cold open), then the video in order."""
    m = re.search(r"\b(?:start|open|begin|lead)\s+with\s+(?:the\s+)?(?:payoff|punchline|result|answer|conclusion|hook)?[:\s,-]*([^\n.]*)",
                  instructions, re.I)
    if not m:
        return None
    want = m.group(1).strip().lower()
    kept = set()
    for r in plan["keep"]:
        kept.update(range(r["from"], r["to"] + 1))
    best, sc = None, 0
    for s in sents[1:]:
        if not all(i in kept for i in range(s["from"], s["to"] + 1)):
            continue
        txt = " ".join(norm(words[i]["w"]) for i in range(s["from"], s["to"] + 1))
        v = fuzz.token_set_ratio(want, txt) if want else 0
        if v > sc:
            best, sc = s, v
    if best is None or sc < 60:
        return None
    keep = []
    for r in plan["keep"]:  # take the sentence out of its place
        if r["to"] < best["from"] or r["from"] > best["to"]:
            keep.append(r)
            continue
        if r["from"] < best["from"]:
            keep.append({**r, "to": best["from"] - 1})
        if r["to"] > best["to"]:
            keep.append({**r, "from": best["to"] + 1})
    plan["keep"] = [{"from": best["from"], "to": best["to"], "why": "cold open: the payoff first"}] + keep
    return best["text"]


def autoplan(words: list[dict], an: dict, per: dict, has_face: bool, has_screen: bool, instructions: str = "") -> dict:
    notes = []
    plan = keep_plan(words, an, instructions)
    opened = cold_open(plan, words, an["sentences"], instructions)
    ids = _kept_ids(plan)
    idset = set(ids)
    sents = [s for s in an["sentences"] if any(i in idset for i in range(s["from"], s["to"] + 1))]
    if opened:  # the cold-open sentence plays first
        first = next(s for s in sents if s["from"] == plan["keep"][0]["from"])
        sents = [first] + [s for s in sents if s is not first]
        notes.append(f"cold open on \"{opened}\"")
    events = (per.get("screen_an") or {}).get("events", [])
    ocr = per.get("ocr") or {}
    texts = ocr.get("texts", {})

    # graphics -------------------------------------------------------------------------------------------------
    graphics, gshots = [], []  # gshots: (at word, until word, graphic id)
    for k, flow in enumerate(_flows(instructions)):
        nodes, last = [], -1
        for j, label in enumerate(flow):
            at = _find_phrase(words, ids, label, last)
            nodes.append({"id": f"n{j}", "label": label[:22], "at": at})
            if at is not None:
                last = at
        known = [n["at"] for n in nodes if n["at"] is not None]
        if not known:
            notes.append(f"flow {' -> '.join(flow)}: none of it is spoken; skipped")
            continue
        start = min(known)
        for j, n in enumerate(nodes):  # unspoken nodes: just after the previous one
            if n["at"] is None:
                n["at"] = nodes[j - 1]["at"] if j else start
        gid = f"flow{k}"
        graphics.append({"id": gid, "kind": "flow", "direction": "down", "nodes": nodes,
                         "edges": [{"from": f"n{j}", "to": f"n{j + 1}", "at": nodes[j + 1]["at"]} for j in range(len(nodes) - 1)]})
        sent_end = next((s["to"] for s in sents if s["from"] <= max(known) <= s["to"]), max(known))
        gshots.append((start, sent_end, gid, [n["at"] for n in nodes]))
    items = _counted_items(words, ids, sents)
    if items:
        graphics.append({"id": "list", "kind": "list", "numbered": True, "items": items})
        end = next((s["to"] for s in sents if s["from"] <= items[-1]["at"] <= s["to"]), items[-1]["at"])
        nxt = next((s for s in sents if s["from"] > end), None)
        gshots.append((items[0]["at"], nxt["to"] if nxt and nxt is not sents[-1] else end, "list", [it["at"] for it in items]))
    taken = {g[0] for g in gshots}
    for k, num in enumerate(_numbers(words, ids, sents)[:3]):  # a few numbers that carry the point, not every one
        s_ = num["sent"]
        if any(g[0] <= s_["to"] and g[1] >= s_["from"] for g in gshots):
            continue
        gid = f"stat{k}"
        graphics.append({"id": gid, "kind": "stat", "value": num["value"], "prefix": num["prefix"], "suffix": num["suffix"],
                         "label": num["label"], "at": num["at"]})
        start = next(i for i in range(s_["from"], s_["to"] + 1) if i in idset)
        end = s_["to"]  # the whole sentence: the count-up still lands on the number
        gshots.append((start, end, gid, [num["at"]]))
    for k, (site, at) in enumerate(_sites(words, ids, instructions)):
        gid = f"site{k}"
        graphics.append({"id": gid, "kind": "browser", "url": site, "at": at})
        # a website stays up while it is described: through the next sentence, at least ~4 s
        k0 = next((k for k, s in enumerate(sents) if s["from"] <= at <= s["to"]), None)
        end = at
        if k0 is not None:
            end = sents[k0]["to"]
            for s in sents[k0 + 1:k0 + 3]:
                if words[end]["e"] - words[at]["s"] >= 4.0 or s is sents[-1]:
                    break
                end = s["to"]
        gshots.append((at, end, gid, [at]))
        steps = _site_steps(site, words, ids, at, end, instructions)
        if steps:
            graphics[-1]["steps"] = steps
            notes.append(f"{site}: the recording follows the narration to " + ", ".join(f'"{s["find"]}"' for s in steps))

    # shots ----------------------------------------------------------------------------------------------------
    def t(i):
        return words[i]["s"]

    def activity_for(s):
        """The screen activity happening while this sentence is spoken (overlap, or starting within 1 s after)."""
        best, ov = None, 0.0
        for e in events:
            o = min(e["t1"], s["e"] + 1.0) - max(e["t0"], s["s"] - 0.3)
            if o > ov and e["t1"] - e["t0"] >= 0.15:
                best, ov = e, o
        return best

    def text_named(s):
        """An on-screen text the sentence names (fuzzy, >= 5 chars)."""
        spoken = " ".join(norm(words[i]["w"]) for i in range(s["from"], s["to"] + 1))
        best, sc = None, 0
        for tid, txt in texts.items():
            n_ = re.sub(r"[^a-z0-9 ]", " ", str(txt).lower()).strip()
            for tok in set(n_.split()):
                if len(tok) >= 5 and tok in spoken.replace(" ", "") and len(tok) > sc:
                    best, sc = tid, len(tok)
        return best

    shots = []
    face_lay = "face" if has_face else "screen" if has_screen else None
    content_lay = "split" if has_face and has_screen else "screen" if has_screen else None
    stressed_set = set(an["stressed"])

    def graphic_shot(g, at):
        return {"at": at, "layout": "splitgraphic" if has_face else "graphic", "graphic": g[2], "why": f"graphic {g[2]}"}

    for k, s in enumerate(sents):
        sids = [i for i in range(s["from"], s["to"] + 1) if i in idset]
        at = sids[0]
        last = k == len(sents) - 1
        g = next((g for g in gshots if g[0] <= s["to"] and g[1] >= s["from"]), None)
        e = activity_for(s) if content_lay else None
        if g and e and not g[2].startswith("site"):
            # the screen action is shown first; the graphic takes over at its next element said >= 1.5 s later
            shots.append({"at": at, "layout": content_lay, "focus": ("follow:" if e["kind"] == "typing" else "") + e["id"],
                          "zoom": "tight", "why": f"show {e['kind']} {e['id']} as it is talked about"})
            later = [x for x in g[3] if x in idset and s["from"] <= x <= s["to"] and t(x) - t(at) >= 1.5]
            if later:
                shots.append(graphic_shot(g, later[0]))
            continue
        if g:
            gat = g[0] if g[0] in idset and g[0] >= at else at
            if not shots or shots[-1].get("graphic") != g[2]:
                if gat != at and t(gat) - t(at) >= 1.0 and not shots:
                    shots.append({"at": at, "layout": face_lay or content_lay, "why": "hook"})
                shots.append(graphic_shot(g, gat))
            continue
        if (k == 0 or last) and has_face:
            shots.append({"at": at, "layout": "face", "zoom": "tight" if last else "medium", "why": "hook" if k == 0 else "takeaway"})
            continue
        if content_lay:
            if e:
                follow = e["kind"] == "typing" and e["t1"] - e["t0"] > 1.2
                shots.append({"at": at, "layout": content_lay, "focus": ("follow:" if follow else "") + e["id"],
                              "zoom": "tight", "why": f"show {e['kind']} {e['id']} as it is talked about"})
                continue
            tid = text_named(s) if k else None  # the hook without a face: show the whole screen
            if tid:
                shots.append({"at": at, "layout": content_lay, "focus": tid, "zoom": "tight", "why": f"names {tid}"})
                continue
            prev = shots[-1] if shots else None
            if prev and prev["layout"] == content_lay and t(at) - t(prev["at"]) < MAX_SHOT:
                continue  # keep looking at what was just shown
            if has_face and s["rate"] < 3.2 and len(sids) <= 10:
                shots.append({"at": at, "layout": "face", "why": "a short spoken beat on the face"})
            else:
                shots.append({"at": at, "layout": content_lay, "focus": "overview", "zoom": "medium", "why": "context"})
        elif face_lay:
            # talking head: vary the framing like an editor would - punch in on the line that lands, pull back after
            prev = shots[-1] if shots else None
            punchy = any(i in stressed_set for i in sids) or len(sids) <= 6 or "!" in s["text"]
            zoom = "tight" if punchy and (not prev or prev.get("zoom") != "tight") else "medium"
            if not prev or prev.get("layout") != face_lay or prev.get("zoom") != zoom or t(at) - t(prev["at"]) > MAX_SHOT:
                if prev and prev.get("layout") == face_lay and prev.get("zoom") == zoom:
                    zoom = "tight" if zoom == "medium" else "medium"
                shots.append({"at": at, "layout": face_lay, "zoom": zoom, "why": "punch-in on a line that lands" if zoom == "tight" else "face"})
    # drop repeats: same layout, focus, graphic and zoom as the shot before
    merged = []
    for s in shots:
        key = (s["layout"], s.get("focus", ""), s.get("graphic", ""), s.get("zoom", "medium"))
        if merged and key == (merged[-1]["layout"], merged[-1].get("focus", ""), merged[-1].get("graphic", ""), merged[-1].get("zoom", "medium")):
            continue
        if merged and merged[-1]["at"] == s["at"]:
            merged[-1] = s
            continue
        merged.append(s)
    shots = merged

    # emphasis + caption beats ---------------------------------------------------------------------------------
    emph = set()
    for h in _highlights(instructions):
        last = -1
        while True:
            at = _find_phrase(words, ids, h, last)
            if at is None or at in emph:
                break
            emph.add(at)
            last = at
    stressed = [i for i in an["stressed"] if i in idset]
    for i in stressed[: max(2, len(sents) // 3)]:
        emph.add(i)
    beats = []
    if sents:
        s = sents[-1]
        a = next(i for i in range(s["from"], s["to"] + 1) if i in idset)
        if s["to"] - a <= 8:
            beats.append({"from": a, "to": s["to"], "mode": "hold"})

    cuts = [c for c in an["candidates"] if "words" not in c]
    plan.update({
        "notes": "; ".join(["automatic director"] + [f"cut {c['kind']} {c['from']}-{c['to']}" for c in cuts
                                                      if all(i not in idset for i in range(c["from"], c["to"] + 1))] + notes),
        "hook": "", "shots": shots, "graphics": graphics, "emphasis": sorted(emph), "caption_beats": beats,
        "spotlights": [], "keywords": [],
    })
    return plan


def audit(plan: dict, words: list[dict], an: dict) -> list[str]:
    """What the ear is sure about that a plan ignores (for the critic and the report)."""
    kept = set()
    for r in plan.get("keep", []):
        kept.update(range(r["from"], r["to"] + 1))
    kept -= set(plan.get("drop_words", []))
    out = []
    for c in an["candidates"]:
        ids = c.get("words") or range(c["from"], c["to"] + 1)
        if c["conf"] >= 0.85 and all(i in kept for i in ids):
            txt = " ".join(words[i]["w"] for i in ids)
            out.append(f"kept probable {c['kind']} (words {min(ids)}-{max(ids)}: \"{txt[:60]}\"): {c['why']}")
    return out
