"""What an editor hears before deciding anything: which sentences are setup chatter, sign-offs, retakes, false starts,
stutters or tangents, which words the speaker stresses, and how fast each sentence goes.

All of it is a suggestion with a reason and a confidence: the brief shows it to the director, the automatic
director (director/autoplan.py) acts on the confident ones, and captions use the stress to pick emphasis.
"""
from __future__ import annotations

import re

import numpy as np
from rapidfuzz import fuzz

from .perceive import is_filler

STOP = set("""a an the and or but so to of in on at for with from by as is are was were be been it its it's this that
these those i i'm you your we our they them he she his her my me us do does did not no yes just like really very can
could would should will what when where which who how then than there here if into out up down over about all any some
one okay ok well um uh yeah right that's won't don't can't here's there's it's let's i've you're we're they're isn't
doesn't didn't what's who's give get got make made go goes going thing things way called say says said""".split())

SETUP = [r"\bis (this|it) (recording|on|working)\b", r"\b(can you|do you) hear me\b", r"\b(alright|all right|okay|ok),? (so,? )?let'?s (go|start|begin|do this)\b",
         r"^(okay|ok|alright|all right|so|um|uh|hmm|hm|yeah)[\s,.!?]*((okay|ok|alright|all right|so|um|uh|hmm|hm|yeah)[\s,.!?]*)*$",
         r"\b(three|3),? (two|2),? (one|1)\b", r"\b(testing|test),? (testing|test|one two)\b"]
SIGNOFF = [r"\bstop(ping)? (the )?record", r"\bthat'?s a wrap\b", r"\b(and )?cut\b[.!]?$", r"^(okay |ok |alright )?(i'?m |im )(st\w+ing|done|out)$", r"^(okay|ok|alright|all right)?,? ?here we go[.!]?$", r"\b(that'?s it|okay|ok|alright),? (i'?m )?stopping\b", r"\b(i think )?that'?s (good|it for now|enough)\b",
           r"\blet me stop\b", r"\bend (the )?record"]
ABANDON = [r"(^|[,.] ?)wait[,.!]", r"\blet me (redo|re-do|restart|rephrase|retry)\b", r"\b(take two|take 2|redo)\b", r"\blet me (say|start|do|try) (that|this|it) (again|over)\b", r"\b(sorry|scratch that|no no|actually no|hold on)([,.!]|$)",
           r"\bstart (that|this) over\b", r"\bone more time\b"]
TANGENT_OPEN = [r"\bby the way\b", r"\bfunny story\b", r"\b(random|quick) (story|aside)\b", r"\breminds me\b", r"\bside note\b", r"\bfun fact\b", r"\b(long|whole) story\b", r"\bunrelated(ly)?\b", r"\bon a side\b"]
TANGENT_CLOSE = [r"\banyway(s)?\b", r"\bback to\b", r"\bwhere was i\b"]


CHATTER = set("""okay ok alright all right yep yeah yup cool so hmm hm hmms here we go im i'm good um uh think that's thats it
is on this recording can you hear me fine great nice and hmm's um's""".split())


def clean_text(ids, words) -> str:
    """The sentence without fillers or stuttered repeats, lower case, for pattern matching."""
    toks = [norm(words[i]["w"]) for i in ids if not is_filler(words[i]["w"]) and norm(words[i]["w"])]
    out = []
    for t in toks:
        if out and out[-1] == t:
            continue
        out.append(t)
    # "let's let's" -> one; two-word repeats too
    k = 0
    while k + 3 < len(out) + 1:
        if out[k:k + 2] == out[k + 2:k + 4] and len(out[k:k + 2]) == 2:
            del out[k:k + 2]
        else:
            k += 1
    return " ".join(out)


def is_chatter(text: str) -> bool:
    toks = text.split()
    return bool(toks) and len(toks) <= 6 and all(t in CHATTER for t in toks)


EMPHATIC = set("that had very really no yes so never always ever much more far way too again go run stop now please".split())


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def sentences(words: list[dict]) -> list[dict]:
    """Sentences by punctuation or a pause >= 0.7 s; each {from, to, text, s, e, rate}."""
    out, cur = [], []
    for k, w in enumerate(words):
        cur.append(w)
        nxt = words[k + 1] if k + 1 < len(words) else None
        if re.search(r"[.?!]$", w["w"]) or nxt is None or nxt["s"] - w["e"] >= 0.7:
            real = [x for x in cur if not is_filler(x["w"])]
            dur = max(0.25, cur[-1]["e"] - cur[0]["s"])
            out.append({"from": cur[0]["i"], "to": cur[-1]["i"], "text": " ".join(x["w"] for x in cur),
                        "s": cur[0]["s"], "e": cur[-1]["e"], "rate": round(len(real) / dur, 2)})
            cur = []
    return out


def stutters(words: list[dict]) -> list[dict]:
    """Restarted phrases: "here's, um, here's the hook" -> drop the first "here's" (1-3 words repeated, only fillers
    or a short pause between)."""
    out, n = [], len(words)
    real = [w for w in words if not is_filler(w["w"])]
    for k in range(len(real)):
        for L in (3, 2, 1):
            if k + 2 * L > len(real):
                continue
            a = [norm(w["w"]) for w in real[k:k + L]]
            b = [norm(w["w"]) for w in real[k + L:k + 2 * L]]
            if a == b and all(a) and real[k + L]["s"] - real[k + L - 1]["e"] < 1.2 and not re.search(r"[.?!]$", real[k + L - 1]["w"]):
                if L == 1 and a[0] in EMPHATIC:
                    continue  # "never, never", "very very", "had had": meant
                ids = [w["i"] for w in real[k:k + L]]
                # the fillers between the two takes go too
                ids += [w["i"] for w in words[real[k + L - 1]["i"] + 1:real[k + L]["i"]] if is_filler(w["w"])]
                out.append({"words": sorted(ids), "kind": "stutter", "conf": 0.9,
                            "why": f"restarted: \"{' '.join(w['w'] for w in real[k:k + 2 * L])}\""})
                break
    seen, uniq = set(), []
    for c in out:
        key = tuple(c["words"])
        if key not in seen and not any(set(c["words"]) <= set(u["words"]) for u in uniq):
            seen.add(key)
            uniq.append(c)
    return uniq


def cut_candidates(words: list[dict], sents: list[dict]) -> list[dict]:
    """Sentence-level cut suggestions: setup, sign-off, abandoned takes, retakes, tangents."""
    out = []
    low = [clean_text(range(s["from"], s["to"] + 1), words) for s in sents]
    # with punctuation, for cues that only count as their own phrase ("wait," / "sorry.")
    lowp = [" ".join(w["w"].lower() for w in words[s["from"]:s["to"] + 1] if not is_filler(w["w"])) for s in sents]
    content_seen = False
    for k, s in enumerate(sents):
        t = low[k]
        n_real = sum(1 for i in range(s["from"], s["to"] + 1) if not is_filler(words[i]["w"]))
        if not content_seen and (any(re.search(p, t) for p in SETUP) or is_chatter(t) or n_real <= 2):
            out.append({"from": s["from"], "to": s["to"], "kind": "setup",
                        "conf": 0.9 if any(re.search(p, t) for p in SETUP) else 0.85 if is_chatter(t) else 0.6,
                        "why": "setup chatter before the content starts"})
            continue
        content_seen = True
    # sign-off: trailing sentences
    for k in range(len(sents) - 1, -1, -1):
        t = low[k]
        if any(re.search(p, t) for p in SIGNOFF) or is_chatter(t) or re.fullmatch(r"(okay |ok |alright |so )?(i think )?that'?s (good|it|enough|fine)", t):
            out.append({"from": sents[k]["from"], "to": sents[k]["to"], "kind": "signoff", "conf": 0.9, "why": "sign-off / stopping the recording"})
        else:
            break
    for k, s in enumerate(sents):
        t = low[k]
        if any(c["from"] == s["from"] for c in out):
            continue
        if any(re.search(p, lowp[k]) for p in ABANDON) and len(t.split()) <= 14:
            out.append({"from": s["from"], "to": s["to"], "kind": "abandoned", "conf": 0.85,
                        "why": "the speaker abandons this take (\"" + next(m.group(0) for p in ABANDON if (m := re.search(p, lowp[k]))).strip(" ,.") + "\")"})
            continue
        # a retake: this sentence is redone by one of the next two (same opening or mostly the same words)
        for j in (k + 1, k + 2):
            if j >= len(sents):
                break
            a, b = _lead(t.split()), _lead(low[j].split())
            if len(a) < 3 or len(b) < 3:
                continue
            opening = a[:3] == b[:3]
            sim = fuzz.ratio(" ".join(a), " ".join(b[:len(a) + 3]))
            if any(c["from"] == sents[j]["from"] and c["kind"] == "abandoned" for c in out) or any(re.search(p, lowp[j]) for p in ABANDON):
                if j + 1 < len(sents):  # "X. no, let me redo that. X'" -> X is the failed take
                    c2 = _lead(low[j + 1].split())
                    sim2 = fuzz.partial_ratio(" ".join(a), " ".join(c2))
                    if sim2 >= 60:
                        out.append({"from": s["from"], "to": s["to"], "kind": "retake", "conf": 0.9,
                                    "why": f"the take the speaker abandons right after (similarity {sim2:.0f} with the redo)"})
                        break
            # parallel sentences ("To make a comment... To make a multiline comment...") open the same way too: a retake
            # repeats nearly everything, or is cut off (no full stop, or it trails on "and" / "a" / "the")
            last_w = words[s["to"]]["w"]
            cut_off = not re.search(r"[.?!]$", last_w) or norm(last_w) in ("and", "a", "an", "the", "to", "of", "so", "but", "or")
            if sim >= 82 or (opening and sim >= 60 and cut_off):
                out.append({"from": s["from"], "to": s["to"], "kind": "retake", "conf": 0.85 if sim >= 82 or cut_off else 0.7,
                            "why": f"redone by the next take (similarity {sim:.0f}{', cut off' if cut_off else ''}): keep the last complete take"})
                break
    # a failed take can be several sentences long: "Here's X. A, uh, B. Wait, let me redo that. Here's X. A B." The redo
    # starts right after the abandon; everything back to the sentence it repeats is the failed take
    for j, s in enumerate(sents):
        if not any(c["from"] == s["from"] and c["kind"] == "abandoned" for c in out) or j + 1 >= len(sents):
            continue
        redo = " ".join(_lead(low[j + 1].split()))
        for i in range(j - 1, max(-1, j - 5), -1):
            first = " ".join(_lead(low[i].split()))
            if len(first.split()) >= 2 and len(redo.split()) >= 2 and fuzz.ratio(first, redo[:len(first) + 12]) >= 75:
                for m in range(i, j):
                    if not any(c["from"] == sents[m]["from"] for c in out):
                        out.append({"from": sents[m]["from"], "to": sents[m]["to"], "kind": "retake", "conf": 0.88,
                                    "why": "part of the take the speaker abandons and redoes right after"})
                break
    # tangents: an opener ("by the way") through the sentence that closes it ("anyway") or just that sentence
    for k, s in enumerate(sents):
        if any(re.search(p, low[k]) for p in TANGENT_OPEN):
            end = k
            for j in range(k, min(len(sents), k + 4)):
                if any(re.search(p, low[j]) for p in TANGENT_CLOSE):
                    end = j
                    break
            closed = end != k or any(re.search(p, low[k]) for p in TANGENT_CLOSE)
            out.append({"from": s["from"], "to": sents[end]["to"], "kind": "tangent", "conf": 0.75 if closed else 0.5,
                        "why": "a tangent (" + ("opened and closed" if closed else "opened") + ") - cut unless it matters"})
    return sorted(out, key=lambda c: c["from"])


def _lead(toks: list[str]) -> list[str]:
    while toks and toks[0] in ("so", "and", "okay", "ok", "um", "uh", "alright", "right", "now", "well"):
        toks = toks[1:]
    return toks


# ------------------------------------------------------------------ prosody

def _f0_track(a: np.ndarray, rate: int, hop_s: float = 0.01) -> np.ndarray:
    """Cheap pitch per 10 ms frame (normalised autocorrelation, 70-400 Hz); 0 where unvoiced."""
    hop, win = int(rate * hop_s), int(rate * 0.04)
    lo, hi = int(rate / 400), int(rate / 70)
    n = max(0, (len(a) - win) // hop)
    f0 = np.zeros(n, np.float32)
    for k in range(n):
        x = a[k * hop:k * hop + win]
        x = x - x.mean()
        e = float(np.dot(x, x))
        if e < 1e-6:
            continue
        ac = np.correlate(x, x, "full")[win - 1:]
        seg = ac[lo:hi]
        if not len(seg):
            continue
        p = int(np.argmax(seg)) + lo
        if ac[p] / e > 0.45:
            f0[k] = rate / p
    return f0


def stress(words: list[dict], audio: np.ndarray | None, rate: int, sents: list[dict]) -> dict[int, float]:
    """Per-word prominence (z-score within its sentence) from loudness, pitch and lengthening; content words only."""
    if audio is None or not len(audio):
        return {}
    hop = rate // 100
    nfr = len(audio) // hop
    rms = np.sqrt(np.mean(audio[: nfr * hop].reshape(nfr, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    f0 = _f0_track(audio, rate)
    out = {}
    for s in sents:
        feats = []
        for i in range(s["from"], s["to"] + 1):
            w = words[i]
            nw = norm(w["w"])
            if not nw or nw in STOP or is_filler(w["w"]):
                continue
            a, b = int(w["s"] * 100), max(int(w["s"] * 100) + 1, min(nfr, int(w["e"] * 100)))
            loud = float(np.percentile(db[a:b], 90)) if b > a else -80
            ps = f0[a:min(b, len(f0))]
            ps = ps[ps > 0]
            pitch = float(np.log(np.percentile(ps, 90))) if len(ps) >= 3 else None
            syll = max(1, len(re.findall(r"[aeiouy]+", nw)))
            length = (w["e"] - w["s"]) / syll
            feats.append((i, loud, pitch, length))
        if len(feats) < 2:
            continue
        L = np.array([f[1] for f in feats])
        D = np.array([f[3] for f in feats])
        P = np.array([f[2] if f[2] is not None else np.nan for f in feats])
        z = lambda v: (v - np.nanmean(v)) / (np.nanstd(v) + 1e-6)
        zp = np.nan_to_num(z(P)) if np.isfinite(P).sum() >= 2 else np.zeros(len(feats))
        score = 0.45 * z(L) + 0.35 * zp + 0.35 * z(D)
        for (i, *_), sc in zip(feats, score):
            out[i] = round(float(sc), 2)
    return out


def salience(words: list[dict], sents: list[dict], vocab: set[str] = frozenset()) -> dict[int, float]:
    """What a listener would call the key word, without audio: technical or named terms, words the creator wrote in
    the instructions, long rare-ish words, and English's default stress on the last content word of a phrase."""
    out = {}
    for s in sents:
        content = [i for i in range(s["from"], s["to"] + 1) if norm(words[i]["w"]) and norm(words[i]["w"]) not in STOP
                   and not is_filler(words[i]["w"])]
        for k, i in enumerate(content):
            w = words[i]["w"].strip(".,!?;:\"'")
            n = norm(w)
            sc = 0.0
            if re.search(r"[a-z][A-Z]|\d|\+\+|_|\.\w", w):
                sc += 0.8  # useState, count++, 1000, learnwithzero.com
            elif w[:1].isupper() and i != s["from"]:
                sc += 0.4  # a name mid-sentence
            if n in vocab:
                sc += 0.7
            if len(n) >= 8:
                sc += 0.25
            if k == len(content) - 1:
                sc += 0.3
            if i == s["from"]:
                sc -= 0.4
            out[i] = round(sc, 2)
    return out


def analyze(words: list[dict], audio: np.ndarray | None = None, rate: int = 16000, vocab_text: str = "") -> dict:
    sents = sentences(words)
    cands = cut_candidates(words, sents) + stutters(words)
    pros = stress(words, audio, rate, sents)
    vocab = {norm(x) for x in re.split(r"[\s,;:()\"'/]+", vocab_text) if len(norm(x)) >= 4} - STOP
    lex = salience(words, sents, vocab)
    # prosody is noisy on its own (it loves sentence starts); the words' own weight steadies it
    st = {i: round(0.6 * pros.get(i, 0) + lex.get(i, 0), 2) for i in set(pros) | set(lex)}
    stressed = []
    for s in sents:
        best = sorted(((st[i], i) for i in range(s["from"], s["to"] + 1) if i in st), reverse=True)
        if best and best[0][0] >= 0.75:
            stressed.append(best[0][1])
    return {"sentences": sents, "candidates": cands, "stress": st, "stressed": stressed}


def brief_section(an: dict, words: list[dict]) -> str:
    """The editor's ear, for the director: what looks cuttable and what the speaker leans on."""
    lines = ["## What the editor's ear picked up (automatic; verify against the transcript, you decide)"]
    for c in an["candidates"]:
        if "words" in c:
            ids = c["words"]
            lines.append(f"- drop words {ids} ({c['kind']}, confidence {c['conf']:.0%}): {c['why']}")
        else:
            txt = " ".join(words[i]["w"] for i in range(c["from"], c["to"] + 1))
            lines.append(f"- words {c['from']}-{c['to']} {c['kind']} (confidence {c['conf']:.0%}): {c['why']}: \"{txt[:90]}\"")
    if an["stressed"]:
        lines.append("- stressed words (the speaker leans on them; good emphasis / hold candidates): " +
                     ", ".join(f"{i}:{words[i]['w']}" for i in an["stressed"]))
    fast = [s for s in an["sentences"] if s["rate"] >= 3.4 and s["to"] - s["from"] >= 9]
    if fast:
        lines.append("- rushed sentences (caption 'stack' candidates): " + "; ".join(f"{s['from']}-{s['to']} ({s['rate']} w/s)" for s in fast))
    return "\n".join(lines)
