# reel-pipeline

**An AI video editor for reels and YouTube videos.** Drop your raw clips (a facecam, a screen recording, or both) into a
folder with a few plain-English instructions, and you get back an edited video: a 9:16 reel, or a 16:9 YouTube video.
It:
- cuts setup chatter, retakes and filler;
- zooms into the screen recording on exactly what you're talking about;
- cuts to your face for the hook and the takeaway;
- draws diagrams for concepts, and animates the numbers, charts and chapter titles that carry the story;
- shows websites you mention, recorded live, with the cursor going to whatever you're talking about;
- captions it all the way a human editor would.

```powershell
./run.ps1 jobs\my-video        # Windows
./run.sh  jobs/my-video        # macOS / Linux
```

![frames from generated reels](media/frames.jpg)

It's built for creators who record coding and tech explainers and don't want to spend an evening in an editor. The AI
(Claude) makes the editorial calls, and a deterministic compiler and a frame-exact renderer handle every pixel. So the
result is reproducible, and you can always hand-edit the plan.

## Contents

- [Quick start](#quick-start)
- [Using it with Claude](#using-it-with-claude)
- [Making a video](#making-a-video)
- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [How smart is it?](#how-smart-is-it)
- [Options](#options)
- [Writing or fixing a plan yourself](#writing-or-fixing-a-plan-yourself)
- [Project layout](#project-layout)
- [Contributing](#contributing)
- [Roadmap](#roadmap)
- [Licenses](#licenses)

## Quick start

**You need:**
- Python 3.10+
- Node.js 18+
- ffmpeg
- Google Chrome or Edge (for website recordings and the synthetic test jobs)
- The [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code), signed in (run `claude`, then `/login`), for the AI director

An NVIDIA GPU makes transcription much faster but isn't required.

```powershell
git clone https://github.com/pranav-joshi-fintech/reel-pipeline
cd reel-pipeline
./run.ps1 -Sample react-usestate      # make a synthetic test job (elsewhere: ./run.sh --sample react-usestate)
./run.ps1 jobs\gen-react-usestate     # edit it
```

The first run takes a while because it:
- sets up a Python virtual environment in `.venv/` (a few hundred MB);
- installs the renderer in `renderer/node_modules`;
- downloads a small face-detection model.

On Windows, `run.ps1` also installs ffmpeg with winget if it's missing. GPU transcription uses the CUDA 12 runtime
if it's already installed; otherwise `run.ps1` adds only the cuBLAS wheel (`requirements-gpu.txt`), not the 1 GB+
cuDNN one.

**Disk use stays small** (about 2 GB for everything, mostly the Python and Node packages): renderer bundles are
deleted after each render, intermediate videos are removed once the final one is muxed, and website recordings are
cached once per URL and script in `.cache/browser/` (delete that folder any time). The finished video is
`jobs/<name>/out/reel.mp4`.

Don't have the Claude CLI? Run with `-Auto` (`--auto`): a built-in automatic director edits the video without any
AI service. It's also what the pipeline falls back to when Claude can't be reached. Claude makes better creative
calls; the automatic director is dependable on the mechanical ones (see [How smart is it?](#how-smart-is-it)).

## Using it with Claude

Claude is the editor: it decides what to cut, what to show and when. There are three ways to plug it in.

### 1. Automatic: Claude directs and reviews by itself (recommended)

1. Install [Claude Code](https://docs.anthropic.com/en/docs/claude-code) and sign in once. Run `claude` in a terminal,
   then type `/login`. A Claude Pro or Max subscription works, and so does an Anthropic API key.
2. Run `./run.ps1 jobs\my-video` (or `./run.sh jobs/my-video`).

The pipeline then calls Claude in the background through `claude -p`. Claude only gets read access, so it can look at
the transcript and keyframe images and nothing else. Each video takes:
- **one director call**, which writes the plan;
- **one critic call per review pass**, which looks at the render and revises the plan. There are 2 passes by
  default; change it with `-Passes`.

Claude Opus is the default model. `-Model sonnet` is faster and uses less of your plan.

If it says `claude CLI not found` or asks you to log in, open a new terminal after installing, run `claude`, and
`/login` again.

### 2. Interactive: edit with Claude Code in chat

Open this folder in Claude Code (run `claude` inside it, or open it in the desktop app or your IDE extension) and ask
in plain words:

> Make a reel from jobs/my-video. Cut the intro, keep it under 40 seconds.

The repo ships a skill (`.claude/skills/edit-reel/`) that teaches Claude the whole loop:
1. Perceive the clips.
2. Read the brief and keyframes.
3. Write `plan.json`.
4. Render.
5. Look at the review frames.
6. Fix and render again.

You stay in the conversation and steer it like you would a human editor:

> Hold "that's the whole trick" on screen longer.
> Show learnwithzero.com when I mention it.
> Stack the captions while I list the steps.
> Pop in inserts/shocked.gif after the error appears.

This mode is best when you want control over the details. It's also the way to go when `claude -p` isn't available.

### 3. Relay: any agent as the director

Set the environment variable `REEL_LLM_DIR` to a folder and run the pipeline. Instead of calling Claude, it writes each
request to that folder as `<name>.prompt.md` plus `<name>.schema.json`, then waits for an answer file `<name>.json`.
Another Claude session, a subagent or a person can answer it. This is handy for automation, or for using a different
agent.

### Tips for good results with Claude

- **Write real instructions.** Say who the video is for, the tone, what to cut, and what must be shown.
  - It follows names and spellings from the instructions.
  - Write URLs correctly: speech recognition garbles them, and the instructions' spelling wins.
- **Re-render without re-asking.** Every plan Claude writes is saved as `jobs/<name>/out/director/plan.v*.json`. To
  change one detail, edit the plan and re-render it with `-Plan`, with no new Claude call.
- **Check `out/report.md`.** It lists what the compiler adjusted and what the checks flagged.

## Making a video

Create a folder under `jobs/` (copy `jobs/_template/`) and put these in it:

- **Clips.** Any of these:
  - a facecam clip and a screen recording, recorded at the same time and started in any order (they're synced by their audio);
  - one OBS capture with the webcam overlaid on the screen (the overlay is found and masked automatically);
  - a screen recording with voiceover;
  - just a talking head.
- **`instructions.txt`** (or `.md`): what the video is, who it's for, what to cut, what to show, and the tone. Plain
  language is fine:
  > Explaining what DrRacket is, for first-year CS students. Fast and confident. Start after my countdown, cut the end
  > where I stop recording. Highlight "Racket" and "functional programming". No music.
- **Optional extras:**
  - **Music:** an audio file in the folder. The director may use it, ducked under your voice.
  - **`inserts/`:** a subfolder of memes, GIFs, pictures or short clips the editor can drop in.

For footage that edits well, see [docs/recording.md](docs/recording.md) (OBS settings that keep zooms sharp).

## What it does

**Story and cuts.** It removes:
- setup chatter and countdowns;
- retakes (it keeps the last complete take);
- stutters, fillers and tangents;
- the "let me stop recording" tail.

It also tightens pauses and opens on the strongest line.

**Screen recordings, framed like a human editor would.** It reads every piece of text on screen (OCR) and every change:
typing, scrolling, output appearing, the pointer. Then it:
- zooms to the exact line being talked about, at a readable size;
- follows typing as it happens;
- spotlights the line under discussion.

**Layouts.**
- Face, split (screen above your face), full screen, and picture-in-picture.
- Generated graphics: flow diagrams, lists, comparisons, statements and code cards.
- Motion graphics: a **stat** that counts up as the number is said, **bar charts** whose bars grow as each one is
  mentioned, **chapter cards** for section breaks, and **lower thirds** (a name / role tag over your face). The
  automatic director spots numbers that carry the point ("a thousand calls", "3x faster", "90 percent") by itself.

**Two formats.** Portrait 9:16 for Reels / Shorts / TikTok, or landscape 16:9 for YouTube (`-Format landscape`, or
just say "landscape" / "YouTube video" in your instructions). In landscape, a split puts the screen on the left and
your face in a column on the right, and picture-in-picture is a round bubble in the corner.

**Background blur.** `-Blur` (or "blur the background" in the instructions) softens the room behind you like a
shallow depth of field. The sharp area follows your face track, so no segmentation model or extra download is
needed.

The first time the video leaves the full-frame face, it doesn't cut away. Your face shrinks into its new spot while the
content grows in.

**Websites, live.** When you mention a site, the director can show it. The real site is recorded in a headless
browser and plays inside a browser window: the URL is typed, the page loads, then it scrolls. The recording follows
the narration. The director reads the page's headings and buttons first, and when you talk about one, the page
glides to it, a cursor moves onto it and a highlight ring draws around it (or it's clicked, opening a tab or the
next page). The recording is made at the exact shape of the window it's shown in, so it fills the frame in both
formats. Recordings are cached in `.cache/browser/`.

**Memes and inserts.** Files in `inserts/` can pop in for a beat. GIFs are converted so they play frame-exactly.

**Captions with intent.** Captions are edited beat by beat, not chopped at a fixed word count:

| Mode | When | What you see |
|---|---|---|
| `phrase` | the normal rhythm | 2-3 words at a time |
| `word` | a key word on a beat | one word alone, big, in serif italic |
| `hold` | a line that should land (a punchline, a number) | the whole line builds up and stays |
| `stack` | a rush of information, a list, overwhelm | text piles up until it fills the screen while older words dim |

Asides can be drawn smaller and quieter. There are two caption looks:
- `clean` (default): white sans-serif with Instrument Serif italic for emphasis.
- `bold`: outlined, with the spoken word in colour, for high-energy content.

**Sound.**
- Voice clean-up.
- Frame-exact cuts with tiny fades.
- Whooshes on layout changes and pops on overlays.
- Optional music, ducked under the voice.
- Mastered to -14 LUFS / -1 dBTP.

**Self-review.** After rendering, it:
- runs automatic checks for dead air, static stretches, unreadable text, overlapping overlays and loudness;
- has Claude review contact sheets of the render;
- revises the plan and renders again.

**Privacy.** Personal data spotted on screen (emails, phone numbers, API keys, long ID numbers) is blurred.

## How it works

```
clips + instructions
  -> 1. perception   (local, cached)   transcript with word timings, face track, screen activity, OCR
  -> 2. director     (Claude)          a JSON plan: what to keep, shots, focus, graphics, captions
  -> 3. compiler     (Python)          word indices and ids -> exact frames, camera moves, caption beats
  -> 4. renderer     (Remotion)        frame-exact video; ffmpeg mixes and masters the audio
  -> 5. critic       (checks + Claude) review, revise the plan, render again
```

1. **Perception** (`director/perceive.py`, cached in `out/cache/`) produces:
   - word timestamps from faster-whisper;
   - a face track from YuNet;
   - screen activity and the pointer;
   - RapidOCR text from keyframes.

   Every piece of text on screen gets a stable id (`T12`), and so does every activity (`A3`). The images
   `out/director/kf##_marked.jpg` show which id is which.
2. **Director** (`director/brief.py`, `director/plan.py`): Claude reads `out/director/brief.md` and writes a plan. The
   brief contains the transcript with word numbers, the screen timeline, the marked keyframes, your instructions and an
   editing craft guide. The plan never contains pixels or seconds, only word indices and on-screen ids.
3. **Compiler** (`director/compile.py`, `director/captions.py`) owns all the numbers:
   - a legible zoom (about 38 px glyphs) that keeps the start of each line in view;
   - minimum shot lengths and eased camera moves;
   - hard cuts on jump cuts;
   - shots that wait for the typing they show;
   - caption beats and layout transitions.
4. **Render** (`renderer/`): Remotion (React) draws every frame. Before that, `director/assets.py` records any
   websites and prepares inserts.
5. **Critic** (`director/critic.py`): the checks and Claude's review described under Self-review.

Everything lands in `jobs/<name>/out/`:
- `reel.mp4`;
- `report.md`: what was done and any open issues;
- `director/plan.v*.json` and the review contact sheets.

For background reading:
- [docs/research.md](docs/research.md): what was evaluated and why.
- [docs/editing-principles.md](docs/editing-principles.md): the editing rules it follows.

## How smart is it?

Before anything is decided, an "editor's ear" (`director/speech.py`) listens to the whole take:
- **What to cut:** setup chatter ("is this recording?", countdowns), sign-offs ("okay, I'm stopping"), abandoned
  takes ("wait, let me say that again"), retakes (keeps the last complete one, but leaves parallel sentences alone),
  tangents ("by the way... anyway"), and stutters ("here's, um, here's" becomes "here's", while "never, never" stays).
- **What matters:** the word each sentence leans on, from loudness, pitch and length in your voice plus how
  important the word itself is (technical terms, names, words from your instructions).
- **Pace:** rushed sentences, which suit stacked captions.

Claude sees all of this in its brief, with confidences, and decides. The plan Claude returns is also checked against
it: anything the ear is sure is junk but the plan keeps gets reported to the critic.

The automatic director (`director/autoplan.py`) turns the same signals into a whole plan:
- cuts from the ear;
- the hook and the takeaway on your face;
- screen actions shown, zoomed in, while you talk about them;
- diagrams from `a -> b -> c` in your instructions;
- a numbered list when you count ("one... two... three...");
- your website when you name it;
- punch-in close-ups on a talking head;
- a cold open when you ask to start with the payoff.

**Measured, not guessed.** `python evals/score.py` scores the cuts on the synthetic test jobs against a hand-labelled
answer key (`evals/expected.json`). It also runs a set of tricky lines that must *not* be cut (`evals/negatives.json`).
Currently the automatic director scores 1.00 on all seven jobs, with no false alarms. Add a scenario whenever you find
a mistake, so it stays fixed.

## Options

```powershell
./run.ps1 jobs\my-video -Preview                        # half-resolution render, for quick looks
./run.ps1 jobs\my-video -Passes 0                       # no critic rounds (one render)
./run.ps1 jobs\my-video -Plan jobs\my-video\plan.json   # render your own (or an agent's) plan
./run.ps1 jobs\my-video -NoLLM                          # perception + brief only, then stop
./run.ps1 jobs\my-video -Auto                           # automatic director, no Claude
./run.ps1 jobs\my-video -Model sonnet                   # a different Claude model for the director
./run.ps1 jobs\my-video -Format landscape               # 16:9 YouTube video (default: from the instructions)
./run.ps1 jobs\my-video -Blur                           # soften the room behind the speaker
./run.ps1 -Sample all                                   # every synthetic test job (testgen/scenarios.py)
```

`run.sh` takes the same options as lowercase long flags: `--preview`, `--passes 0`, `--plan ...`, `--no-llm`, `--auto`,
`--model ...`, `--format landscape`, `--blur`, `--sample ...`.

## Writing or fixing a plan yourself

The plan is plain JSON, so you (or any coding agent) can direct without the Claude CLI, or fix one detail of the AI's
plan and re-render:

1. Run `./run.ps1 jobs\my-video -NoLLM`. It writes `out/director/brief.md` and `out/director/plan.schema.json`.
2. Write `jobs\my-video\plan.json` from the brief, or copy `out/director/plan.v*.json` and edit it.
3. Run `./run.ps1 jobs\my-video -Plan jobs\my-video\plan.json`.

A small example:

```json
{
  "notes": "cut the countdown and the sign-off",
  "keep": [{"from": 6, "to": 140}],
  "shots": [
    {"at": 6, "layout": "face"},
    {"at": 18, "layout": "split", "focus": "T12", "zoom": "tight"},
    {"at": 52, "layout": "splitgraphic", "graphic": "site"}
  ],
  "graphics": [
    {"id": "site", "kind": "browser", "url": "example.com", "at": 52,
     "steps": [{"at": 60, "find": "Pricing", "do": "highlight"}]},
    {"id": "n", "kind": "stat", "value": "1,000", "label": "calls before Python gives up", "at": 75}
  ],
  "lower_thirds": [{"at": 6, "to": 14, "title": "Your Name", "sub": "what you do"}],
  "emphasis": [21],
  "caption_beats": [{"from": 90, "to": 118, "mode": "stack"}]
}
```

The repo also ships a Claude Code skill (`.claude/skills/edit-reel/`) that walks an agent through this loop.

## Project layout

```
reel.py              the pipeline (ingest, perceive, direct, compile, render, review)
run.ps1 / run.sh     launchers: set up dependencies on the first run, then call reel.py
director/            perception, the brief and plan schema, compiler, captions, assets, audio, critic
renderer/            Remotion project: layouts, captions, graphics, overlays (src/), render.mjs, browser.mjs
testgen/             synthetic test jobs: a TTS narration with deliberate mistakes + a scripted screen recording
fonts/               bundled OFL fonts (Inter, Instrument Serif, Poppins)
docs/                recording guide, research notes, editing principles, CapCut export notes
jobs/                your videos (ignored by git, except jobs/_template)
```

## Contributing

Issues and pull requests are welcome.

**Testing changes**
- Run `python evals/score.py` after touching the ear or the automatic director (it needs the synthetic jobs
  perceived once: `./run.ps1 jobs\gen-<name> -NoLLM`).
- Use the synthetic jobs (`./run.ps1 -Sample all`). Each one records what was said when in `_truth.json`, so you can
  check the cuts.
- The synthetic jobs need Chrome installed (for the scripted screen recording) and download a small TTS model.

**Renderer work**
- Type-check with `cd renderer && npx tsc --noEmit -p .`.
- To look at exact frames of a render:
  `node renderer/render.mjs jobs/<name>/out/cache/v0.props.json <abs path to jobs/<name>/out/media> x.mp4 --still=120,300 --still-dir=<dir>`.

**Ground rules**
- Keep responsibilities split: the plan says *what* (word indices and ids), the compiler decides *how much* (numbers,
  timing), and the renderer only draws.
- Never commit footage or `jobs/` output. The folder is git-ignored for a reason.

## Roadmap

- True person segmentation for the background blur (hands and raised arms are not in the sharp area yet).
- Chapters and pacing tuned for 10-minute YouTube videos (the landscape format is there; long-form structure is not).
- Export as an editable CapCut project instead of an MP4 ([docs/capcut-plan.md](docs/capcut-plan.md)).
- Cursor and click logging while recording, which is sharper than detecting the pointer from pixels.

## Licenses

- The fonts in `fonts/` use the SIL Open Font License; the license texts are included next to them.
- [Remotion](https://www.remotion.dev/license) is free for individuals and companies of up to three people. Larger
  companies need a Remotion company license to render with it.
- faster-whisper, RapidOCR, OpenCV and the other dependencies keep their own licenses.
- This project is under the [MIT License](LICENSE).
