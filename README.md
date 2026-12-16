# reel-pipeline

Drop clips and instructions in a folder; get a directed 9:16 reel. It cuts the setup chatter, retakes and filler,
zooms into the screen recording on what you are talking about, cuts to your face for the hook and the takeaway,
draws diagrams for concepts, and adds captions, spotlights, sound design and a mastered mix.

```powershell
./run.ps1 jobs\my-video
```

![frames from generated reels](media/frames.jpg)

## A job

`jobs/<name>/` holds any of:

- a facecam clip, a screen recording, or one OBS capture with the webcam overlaid on the screen (the overlay is found
  and masked automatically), or a voiceover-only screen recording, or a talking head;
- `instructions.txt` (or `.md`): what the video is, who it is for, what to cut, what to show, the tone.

Clips are synced by their audio, so start the recorders in any order.

## How it works

1. **Perception** (local, cached in `out/cache/`): faster-whisper word timestamps, a face track, screen activity
   (typing, scrolling, output appearing, the mouse pointer), and OCR of keyframes. Every piece of text on screen gets a
   stable id (`T12`) and every activity one too (`A3`); `out/director/kf##_marked.jpg` show them.
2. **Director**: Claude (`claude -p`, Opus) reads `out/director/brief.md` (transcript with word indices, the screen
   timeline, the marked keyframes, the instructions and a short editing craft guide) and writes a plan: which words to
   keep, shots (`face` / `split` / `screen` / `pip` / `graphic` / `splitgraphic`, with a focus on a text or activity id),
   spotlights, keyword pops, graphics (flow, list, compare, statement, code card), caption emphasis.
3. **Compiler** (`director/compile.py`): turns word indices and ids into exact frames and camera moves. It owns the
   numbers: legible zoom (glyphs ~38 px on the output), line starts kept in view, minimum shot length, eased moves,
   hard cuts on jump cuts, shots that wait for the typing they show, spotlights only once their text exists,
   full-height screen shots only when there is enough on screen to fill them.
4. **Render**: Remotion (`renderer/`), frame-exact, NVENC/x264. Audio: voice cleanup, frame-exact cuts with fades,
   whooshes on layout changes, optional ducked music, -14 LUFS / -1 dBTP.
5. **Critic**: automatic checks (dead air, static stretches, unreadable text, overlapping overlays, loudness) plus
   Claude looking at contact sheets of the render; it revises the plan and the loop renders again (`-Passes`).

Outputs: `out/reel.mp4`, `out/report.md` (what was done, open issues), `out/director/plan.v*.json` and review sheets.

## Options

```powershell
./run.ps1 jobs\my-video -Plan jobs\my-video\plan.json   # render your own (or an agent's) plan
./run.ps1 jobs\my-video -NoLLM                          # perception + brief only, then stop
./run.ps1 jobs\my-video -Passes 0 -Preview              # one quick half-resolution render
```

Claude runs through the `claude` CLI: sign in once with `claude`, then `/login`. Without it, use `-NoLLM`, write
`plan.json` from the brief yourself (the schema is `out/director/plan.schema.json`) and render with `-Plan`.

## Test footage

`./run.ps1 -Sample all` builds synthetic jobs in `jobs/gen-*` (see `testgen/scenarios.py`): a Kokoro TTS narration
with deliberate mistakes (setup chatter, ums, a retake, a tangent, a sign-off), a frame-exact screen recording of a
scripted fake IDE / terminal / docs page, a facecam, and instructions. `_truth.json` records what was said when.

Requirements: Windows, Python 3.10+, Node 18+, ffmpeg (installed by `run.ps1`), an NVIDIA GPU is used when present.
Remotion is free for individuals; check its license for company use. Research notes: `docs/research.md`.
