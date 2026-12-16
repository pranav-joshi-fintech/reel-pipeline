---
name: edit-reel
description: Edit a folder of clips (facecam, screen recording) plus plain-text instructions into a vertical reel (or a 16:9 video with `--format landscape`) with this repo's reel.py. Use when asked to make, edit or fix a reel from a jobs/ folder.
---

Normally `./run.ps1 jobs\<name>` does everything (Claude directs through `claude -p`). When that is unavailable, or the
user wants you to direct, act as the director yourself:

1. `./run.ps1 jobs\<name> -NoLLM`. It perceives the clips (cached) and writes `out/director/brief.md` (transcript with
   word indices, screen timeline with text ids `T#` and activity ids `A#`, craft rules, the plan format) and
   `out/director/plan.schema.json`, then exits with code 3.
2. Read the brief and the instructions, and look at the marked keyframes it lists (`out/director/kf##_marked.jpg`)
   to see which id is which text. Write `jobs\<name>\plan.json` (outside `out/`): cut setup chatter, retakes, tangents
   and the sign-off with `keep` ranges and `drop_words`; shots on phrase starts; focus on the exact `T#`/`A#` being
   talked about; a graphic only where it adds something; fix misheard words with `replacements` (index form
   `{"21": "init"}` when the word is common).
3. `./run.ps1 jobs\<name> -Plan jobs\<name>\plan.json`. Read `out/report.md`: compiler notes (shots shifted,
   spotlights dropped, layouts changed) and automatic checks.
4. Look at `out/director/review0/sheet*.jpg` (timestamped frames). Fix what a viewer would notice: unreadable or
   empty screen shots, spotlights on the wrong line, a graphic that opens empty, captions or labels covering what
   matters, dead air, a weak hook. To inspect exact frames: `node renderer/render.mjs out/cache/v0.props.json
   <absolute out/media path> x.mp4 --still=120,300 --still-dir=<dir>`. Re-render until it is right.

On macOS / Linux use `./run.sh jobs/<name>` with `--no-llm` / `--plan <file>` instead of `-NoLLM` / `-Plan`.

Tools worth reaching for in the plan (all documented in the brief's plan format):
- `caption_beats` to give a line a specific caption treatment: `hold` (let a punchline or number land), `word` (one
  word alone on a beat), `stack` (a rush of information piling up until it fills the screen); `asides` for quiet
  qualifiers. Unlisted words are captioned automatically.
- a `browser` graphic `{id, kind: "browser", url, at}` whenever the speaker names a website: the real site is recorded
  and shown in a browser window. Take the URL's spelling from the instructions, not the transcript.
  Add `steps: [{at, find, do}]` (do: highlight | hover | click | scroll) so the recording goes to what is being said;
  copy `find` from the site outline in the brief.
- `stat` (a number that counts up), `chart` (growing bars), `chapter` (a section card) graphics and `lower_thirds`
  (a name / role tag) where they carry the point; `background_blur: true` when the room is busy.
- a `media` graphic `{id, kind: "media", file: "inserts/<file>", caption?, at}` for a meme / GIF / picture from the
  job's `inserts/` folder, sparingly.
