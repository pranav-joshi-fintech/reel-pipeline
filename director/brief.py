"""What the director (an LLM) reads: transcript with word numbers, the screen timeline, the rules, the plan format."""
from __future__ import annotations

import json
import re
from pathlib import Path

CRAFT = """\
## How a professional short-form editor works (follow these; the compiler enforces the numbers it can)

Story
- Hook in the first 2 s: start on the strongest line or the payoff, not on "hi" / "so today". The first kept word is the first thing heard.
- A cold open is allowed and often best: keep ranges play in the order you list them, so you may put the payoff
  sentence first and then play the story in order without it. Do it when the instructions ask for the payoff first, or
  when the last line is clearly the strongest.
- The "editor's ear" section lists what an automatic pass heard: setup chatter, sign-offs, abandoned takes, retakes,
  tangents, stutters (with confidence), and the words the speaker stresses. Verify each against the transcript; it is
  usually right about setup/sign-off/stutters, and you decide on tangents and judgement calls.
- Cut setup chatter ("is this recording", countdowns, "okay so"), retakes (keep the LAST complete take of a repeated sentence), abandoned sentences, tangents, and the sign-off / "let me stop recording" tail. Keep the explanation intact: never cut a sentence in half so it stops making sense.
- Keep a clear arc: hook -> what it is -> how / steps -> payoff or takeaway. Re-order ranges only if it makes a better hook.

Visual rhythm (the thing that separates edited from raw)
- Change the picture every 2-4 s on average (a layout change, a camera move to a new focus, a spotlight, a keyword pop or a graphic). Never more than ~5 s with nothing changing. Never a shot under 1 s.
- Vary it: don't alternate the same two shots like a metronome.
- Layout grammar: FACE for the hook, opinions, emotion, transitions and the takeaway; SPLIT (screen on top, face below) while narration refers to the screen; SCREEN (full-height, zoomed) when the viewer must read a specific detail; PIP (full screen + face bubble) for long screen stretches where the face still matters; GRAPHIC / SPLITGRAPHIC for a concept the screen does not show well (steps, a flow, a comparison, a definition).
- Screen focus: when the speaker refers to something on screen ("this line", "here", a function name, a button), focus on that text id (or the activity id where it changes) with zoom "tight" or "medium". Use "wide"/"overview" only briefly for context. A full 1080p desktop is unreadable on a phone: prefer focused shots.
- Typing / changes: use the activity id (A#) or "follow:A#" when the point is what is being typed. People announce
  an action before doing it ("first, git init" ... then type it): the compiler starts such a shot just before the
  activity, so place it on the phrase anyway. A text id only exists from the keyframe where it first appears: do not
  spotlight output before it is printed.
- What the compiler already does (do not fight it): picks a readable zoom and keeps line starts in view; uses split
  instead of a full-height screen shot when there is too little on screen to fill it; lengthens a shot under 1 s by
  starting the next one a moment late. So: name WHAT to show and WHEN; leave pixel framing to it.
- Spotlight (box + dim) the exact line being explained when it is visible, for as long as it is talked about (>= 1.2 s). One at a time.
  Labels are optional: skip one that repeats a heading or the caption; a good label adds meaning ("the error", "line 6").
- Keyword pops: 1-4 words, the core term or number, at most one every ~5 s, only on genuinely key moments.
- No face clip? Use only screen and graphic layouts. No screen clip? Only face, graphic and splitgraphic.
- Graphics: only when they add something (a process with steps, a comparison, a definition, rewritten code that is too small on screen). Nodes/items appear exactly on the word that names them (their "at"). A graphic stays >= 3 s.
- Captions: on by default, sentence case. Mark the 1 most important word of a sentence in "emphasis" (not every sentence, never more than ~1 per 3 s).
  Edit captions per beat like a video-essay editor, not one fixed rhythm (the compiler picks sensible beats itself;
  set caption_beats only where you want a specific effect): "hold" a short line that should land (a punchline, a
  number, a turn) so the whole line stays; "word" for one word alone on a beat; "stack" when the speaker rushes
  through a lot (a list, a pile of worries, overwhelming detail) so the text keeps piling up until it fills the
  frame; "phrase" (2-3 words) for everything else. Mark throwaway qualifiers / parentheticals as "asides" (drawn
  smaller and quieter). Variety with intent; never gimmicks, never emoji.
- Websites: when the speaker names a site or product page (see "Websites mentioned"), SHOW it: a browser graphic with
  the exact URL (layout splitgraphic while they talk about it, or graphic for a moment on its own). The real site is
  recorded in a browser (it types the URL, loads, scrolls). Keep it on screen >= 2.5 s.
- Inserts: picture / GIF / clip files in the job's inserts/ folder (a meme, a screenshot) can be shown with a media
  graphic {id, kind: "media", file, caption?, at}. Use them where they add a beat of humour or a reaction, sparingly
  (at most one per ~15 s), for 1-2.5 s.
- The first cut away from the full-frame face is done for you as a transition (the face shrinks into a bubble / its
  half while the content grows in). Plan the shot as usual.
- Numbers: when a number carries the point ("a thousand calls", "3x faster", "90% of people"), show it as a stat
  graphic that counts up as it is said; a set of numbers being compared is a chart.
- Structure: in a longer video (landscape especially), open each new section with a chapter card (1.5-2.5 s, layout
  graphic) on the sentence that names it. The first time the speaker says who they are, add a lower third.
- Taste: fewer, better effects. Every overlay must be tied to a spoken word. No gimmicks.
"""

FORMAT = """\
## Output: the plan (JSON)
- notes: what you cut and why, the structure, anything you could not do.
- hook: <= 7 words of on-screen hook text for the first ~2.5 s (or "" if the first line already hooks).
- keep: [{from, to, why}] inclusive WORD INDEX ranges in output order. Fillers (um/uh) are removed automatically; long pauses inside a range are tightened automatically.
- drop_words: single word indices inside kept ranges to remove (stutters like "the the", a false start of 1-3 words).
- shots: [{at, layout, focus, zoom, graphic, why}] — the visual timeline. `at` is the word where the shot starts (snap to the start of a phrase). The first shot starts at the first kept word.
  layout: face | split | screen | pip | graphic | splitgraphic. focus: T# (text on screen), A# (an activity), "follow:A#", or "overview". zoom: tight | medium | wide.
  On a face shot, zoom is the framing: "tight" is a punch-in close-up (use it for the line that lands), "medium" the normal frame, "wide" pulled back. A talking head should change framing every few seconds (alternate medium / tight on phrase boundaries).
- spotlights: [{at, to, target: T# or A#, label}] — label is optional, <= 3 words.
- keywords: [{at, to, text}].
- graphics: [{id, kind, ...}] kinds:
  flow {title, direction: down|right, nodes:[{id,label,at,icon?}], edges:[{from,to,at}]}
  list {title, items:[{text, at}], numbered}
  compare {title, left:{title, items:[{text,at}]}, right:{title, items}}
  statement {text, sub, at}
  code {title, lines:[...], highlight:[{line (1-based), at}], at}
  browser {url, title?, at, steps?: [{at, find, do}]}  (a real website, recorded live: the URL is typed, it loads, then
    it scrolls. steps make the recording follow the narration: at a word, scroll to / move the cursor onto the element
    whose visible text is `find` (copy it from the site outline), do: highlight (ring it) | hover | click | scroll.
    Use them when the speaker talks about a specific part of the page.)
  media {file: "inserts/<name>", caption?, at}  (a meme / GIF / picture / clip from the inserts folder)
  stat {value: "1,000", prefix?: "$", suffix?: "x" | "%" | "+", label: "calls before Python gives up", at}  (counts up)
  chapter {title, number?: "01", sub?, at}  (a section title card)
  chart {title?, unit?, bars: [{label, value (number), at, highlight?}]}  (bars grow as each is said)
- background_blur: true to soften the room behind the speaker (a cinematic shallow depth of field; use it when the
  background is busy or the creator asks; the instructions' wish wins).
- lower_thirds: [{at, to, title, sub?}] a name / role tag (e.g. title "Alex Chen", sub "CS student") over the face.
  All `at` values are word indices. Labels short (<= 4 words per node, <= 7 per list item).
- emphasis: [word indices] shown in the accent colour in captions.
- replacements: {"misheard": "Correct"} for transcription errors of names/terms (single words, as transcribed), applied
  everywhere; or {"<word index>": "text"} to fix one word only ("" hides that word from the captions, e.g. "in it" ->
  {"21": "init", "22": ""}). Use the index form whenever the misheard word is also a normal word elsewhere.
- caption_style: "clean" (default: white sans, 1-2 words, emphasis words set in a serif italic; tasteful) or "bold"
  (outlined, coloured active word; only for high-energy / meme content or if the instructions ask).
- caption_beats: [{from, to, mode: phrase|word|hold|stack}] word index ranges, only where you want a specific caption
  effect (unlisted words are captioned automatically). asides: [{from, to}] quieter, smaller words.
- captions: {enabled, words (1-4), upper}; accent: hex colour; music: a filename from the folder or ""; music_db (-28..-20); sfx: true/false; face_on: bottom|top.
"""


SITE = re.compile(r"\b((?:https?://)?(?:[a-z0-9-]+\.)*[a-z0-9-]{2,}\s?\.\s?(?:com|io|dev|ai|app|org|net|co|so|gg|tv|xyz|me|sh)\b(?:/[\w./-]*)?)", re.I)


def websites(text: str) -> list[str]:
    """Domains named in the speech or the instructions ("learnzero .com" as transcribed counts too)."""
    out = []
    for m in SITE.finditer(text):
        d = re.sub(r"\s+", "", m.group(1)).rstrip(".,").lower()
        if d not in out:
            out.append(d)
    return out


def transcript_lines(words: list[dict]) -> str:
    """Phrases broken on pauses, each word prefixed by its index. Low-confidence words get a '?'."""
    lines, cur, start = [], [], None
    for k, w in enumerate(words):
        if cur and w["s"] - words[k - 1]["e"] > 0.45:
            lines.append(f"[{start:6.2f}s] " + " ".join(cur) + f"   ‖pause {w['s'] - words[k - 1]['e']:.1f}s‖")
            cur = []
        if not cur:
            start = w["s"]
        cur.append(f"{w['i']}:{w['w']}" + ("?" if w.get("p", 1) < 0.5 else ""))
    if cur:
        lines.append(f"[{start:6.2f}s] " + " ".join(cur))
    return "\n".join(lines)


def screen_lines(ocr: dict, screen: dict, marked: list[str]) -> str:
    out = []
    texts = ocr["texts"]
    seen_prev = set()
    for fr, img in zip(ocr["frames"], marked):
        ids = [it["id"] for it in fr["items"]]
        new = [i for i in ids if i not in seen_prev]
        same = len(ids) - len(new)
        out.append(f"\nKEYFRAME at {fr['t']:.1f}s  image: {img}  ({len(ids)} text boxes, {same} unchanged from the previous keyframe)")
        for it in fr["items"]:
            if it["id"] in new:
                x, y, w, h = it["box"]
                out.append(f"  {it['id']} @({x},{y},{w}x{h}) {json.dumps(texts[it['id']][:70])}")
        seen_prev = set(ids)
    out.append("\nACTIVITY (where the screen changes; boxes in source px)")
    for e in screen.get("events", []):
        x, y, w, h = e["box"]
        near = nearest_texts(e, ocr)
        out.append(f"  {e['id']} {e['t0']:.1f}-{e['t1']:.1f}s {e['kind']} box ({x},{y},{w}x{h})" + (f" near {', '.join(near)}" if near else ""))
    if screen.get("scenes"):
        out.append("SCENE CHANGES (whole screen changed): " + ", ".join(f"{s:.1f}s" for s in screen["scenes"][:40]))
    return "\n".join(out)


def nearest_texts(ev: dict, ocr: dict, k: int = 3) -> list[str]:
    frames = [f for f in ocr["frames"] if f["t"] >= ev["t0"]] or ocr["frames"][-1:]
    if not frames:
        return []
    ex, ey, ew, eh = ev["box"]
    cx, cy = ex + ew / 2, ey + eh / 2
    items = sorted(frames[0]["items"], key=lambda it: abs(it["box"][1] + it["box"][3] / 2 - cy) * 3 + abs(it["box"][0] + it["box"][2] / 2 - cx))
    return [it["id"] for it in items[:k]]


def build_brief(job: Path, instructions: str, clips: list[dict], words: list[dict], ocr: dict | None, screen: dict | None,
                marked: list[str], extras: list[str], face_sheet: str | None, problems: list[str] | None = None,
                fmt: str = "portrait") -> str:
    clip_lines = "\n".join(f"- {c['name']}: {c['role']}, {c['width']}x{c['height']}, {c['duration']:.1f}s" + (
        ", webcam overlay inside it" if c["role"] == "combined" else "") for c in clips)
    has_face = any(c["role"] in ("face", "combined") for c in clips)
    has_screen = any(c["role"] in ("screen", "combined") for c in clips)
    avail = "face, split, screen, pip, graphic, splitgraphic" if has_face and has_screen else \
        "face, graphic, splitgraphic" if has_face else "screen, graphic"
    parts = [
        ("# You are the director and editor of a short vertical video (1080x1920, TikTok / Reels / Shorts)." if fmt != "landscape" else
         "# You are the director and editor of a landscape YouTube video (1920x1080), cut with short-form pace: tight, "
         "no dead air, something changing every few seconds. In this format 'split' puts the screen on the left and the "
         "face in a column on the right; 'pip' is a round face bubble bottom-right; text on a full-width screen reads at "
         "a lower zoom than on a phone, so 'medium' is often enough."),
        "A renderer executes your plan exactly: you decide WHAT to keep, show, zoom into and emphasise; it handles pixels, "
        "timing and easing. Aim for the level of a professional human editor, not a template.",
        "\n## The creator's instructions\n" + (instructions.strip() or "(none given: make a tight, engaging, clear reel)"),
        "\n## Material\n" + clip_lines + f"\nLayouts available: {avail}." + (f"\nOther files: {', '.join(extras)}" if extras else ""),
    ]
    if face_sheet:
        parts.append(f"Facecam contact sheet: {face_sheet}")
    sites = websites(" ".join(w["w"] for w in words) + " " + instructions)
    if sites:
        parts.append("Websites mentioned (transcription may garble them; trust the instructions' spelling): " + ", ".join(sites))
        from .assets import scan_site
        for site in sites[:2]:
            o = scan_site(site)
            if o.get("items"):
                parts.append(f"  {site} as a visitor sees it (\"{o.get('title', '')}\"), top to bottom; usable as browser "
                             "steps `find` text:\n" + "\n".join(f"    {it['kind']}: {it['text']}" for it in
                                                              sorted(o["items"], key=lambda it: it["y"]) if it["y"] >= 0)[:2500])
    parts.append("\n## Transcript (index:word; [time] at phrase start; '?' = uncertain transcription)\n" + transcript_lines(words))
    if ocr and screen:
        parts.append("\n## Screen recording timeline (times are on the transcript clock). Look at the keyframe images with the "
                     "Read tool: every text box is drawn with its id (T#). Ids are stable: the same text keeps its id.\n"
                     + screen_lines(ocr, screen, marked))
    parts.append("\n" + CRAFT)
    parts.append(FORMAT)
    if problems:
        parts.append("\n## Problems found in your previous plan (fix them)\n" + "\n".join(f"- {p}" for p in problems))
    parts.append("\nLook at the images you need (at least the keyframes the narration refers to), then return the plan.")
    return "\n".join(parts)
