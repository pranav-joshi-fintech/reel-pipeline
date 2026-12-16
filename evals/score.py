"""Score an edit against what a good editor would cut, on the synthetic jobs.

    python evals/score.py                       # score every jobs/gen-* that has a transcript, with the auto director
    python evals/score.py jobs/gen-x plan.json  # score one plan

Metrics (word level, transcript words mapped to scripted beats by time):
  junk    share of must-cut words removed (setup, retakes, tangents, sign-offs)
  content share of real content kept (a cut sentence of real content is the worst mistake)
  stutter share of restart words removed ("here's, um, here's" -> "here's")
  score   content^2 * (0.6 junk + 0.4 stutter); 1.0 is a perfect edit
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
EXP = json.loads((ROOT / "evals" / "expected.json").read_text(encoding="utf-8"))


def norm(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


def labels(job: Path, words: list[dict]) -> dict[int, str]:
    """word index -> 'cut' | 'either' | 'drop' | 'keep'."""
    truth = json.loads((job / "_truth.json").read_text(encoding="utf-8"))
    exp = EXP[job.name.removeprefix("gen-")]
    beats = truth["beats"]
    # align transcript words to the script's words (text, not time: clip offsets shift times)
    import difflib
    script = [(b, norm(x)) for b, bt in enumerate(beats) for x in bt["say"].replace("-", " ").split() if norm(x)]
    trans = [norm(w["w"]) for w in words]
    sm = difflib.SequenceMatcher(None, [x for _, x in script], trans, autojunk=False)
    beat_of = {}
    for a, b_, n in sm.get_matching_blocks():
        for k in range(n):
            beat_of[b_ + k] = script[a + k][0]
    # unmatched words take the beat of their nearest matched neighbour (prefer the previous one inside a sentence)
    for k in range(len(words)):
        if k not in beat_of:
            prev = next((beat_of[j] for j in range(k - 1, -1, -1) if j in beat_of), None)
            nxt = next((beat_of[j] for j in range(k + 1, len(words)) if j in beat_of), None)
            beat_of[k] = prev if prev is not None and (nxt is None or prev == nxt or words[k - 1]["w"][-1:] not in ".?!") else nxt
    lab, by_beat = {}, {}
    for w in words:
        k = beat_of[w["i"]] if beat_of[w["i"]] is not None else 0
        by_beat.setdefault(k, []).append(w["i"])
        lab[w["i"]] = "cut" if k in exp["cut"] else "either" if k in exp["either"] else "keep"
    for b, phrase in exp["drops"]:
        ids = by_beat.get(b, [])
        target = [norm(x) for x in phrase.split() if norm(x)]
        toks = [norm(words[i]["w"]) for i in ids]
        for s in range(len(toks)):
            seq, j = [], s
            while j < len(toks) and len(seq) < len(target):
                if toks[j]:
                    seq.append(toks[j])
                j += 1
            if seq == target:
                for i in ids[s:j]:
                    lab[i] = "drop"
                break
    return lab


def kept(plan: dict, n: int) -> set[int]:
    k = set()
    for r in plan.get("keep", []):
        k.update(range(r["from"], min(n - 1, r["to"]) + 1))
    return k - set(plan.get("drop_words", []))


def score(job: Path, words: list[dict], plan: dict) -> dict:
    lab = labels(job, words)
    K = kept(plan, len(words))
    from director.perceive import is_filler
    def share(kind, want_kept):
        ids = [i for i, l in lab.items() if l == kind and not (kind == "keep" and is_filler(words[i]["w"]))]
        if not ids:
            return None, []
        bad = [i for i in ids if (i in K) != want_kept]
        return 1 - len(bad) / len(ids), bad
    junk, jb = share("cut", False)
    content, cb = share("keep", True)
    stut, sb = share("drop", False)
    j, s = (junk if junk is not None else 1), (stut if stut is not None else 1)
    return {"junk": junk, "content": content, "stutter": stut, "score": round((content or 0) ** 2 * (0.6 * j + 0.4 * s), 3),
            "missed_junk": " ".join(words[i]["w"] for i in jb), "lost_content": " ".join(words[i]["w"] for i in cb),
            "missed_stutter": " ".join(words[i]["w"] for i in sb)}


def fmt(v):
    return "  -  " if v is None else f"{v:5.2f}"


def main():
    from director.speech import analyze
    from director.autoplan import keep_plan
    if len(sys.argv) == 3:
        job = Path(sys.argv[1])
        words = json.loads((job / "out" / "cache" / "words.json").read_text())["value"]
        r = score(job, words, json.loads(Path(sys.argv[2]).read_text()))
        print(json.dumps(r, indent=1))
        return
    tot = []
    print(f"{'job':22} junk  content stutter score")
    for job in sorted((ROOT / "jobs").glob("gen-*")):
        wf = job / "out" / "cache" / "words.json"
        if not wf.exists() or job.name.removeprefix("gen-") not in EXP:
            continue
        words = json.loads(wf.read_text())["value"]
        plan = keep_plan(words, analyze(words))
        r = score(job, words, plan)
        tot.append(r["score"])
        print(f"{job.name:22} {fmt(r['junk'])} {fmt(r['content'])}   {fmt(r['stutter'])}  {r['score']:.3f}")
        for k in ("missed_junk", "lost_content", "missed_stutter"):
            if r[k]:
                print(f"    {k}: {r[k][:150]}")
    if tot:
        print(f"{'MEAN':22} {'':21} {sum(tot) / len(tot):.3f}")
    # false alarms on speech that must stay
    neg = json.loads((ROOT / "evals" / "negatives.json").read_text(encoding="utf-8"))
    bad = 0
    for name, text in neg.items():
        if name.startswith("_"):
            continue
        # mid-video: a content sentence first, so opening rules (setup chatter) do not apply
        text = "Here is the main point of this whole video. " + text
        ws = [{"i": k, "w": w, "s": k * 0.3, "e": k * 0.3 + 0.25} for k, w in enumerate(text.split())]
        hits = [c for c in analyze(ws)["candidates"] if c["conf"] >= 0.7 and c["kind"] != "tangent"]
        if hits:
            bad += 1
            print(f"  FALSE ALARM {name}: " + "; ".join(f"{c['kind']} {c.get('words') or (c['from'], c['to'])}" for c in hits))
    print(f"false alarms: {bad}/{len([k for k in neg if not k.startswith('_')])}")


if __name__ == "__main__":
    main()
