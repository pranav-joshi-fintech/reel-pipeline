---
name: edit-reel
description: Edit a folder of clips (facecam, screen recording) plus plain-text instructions into a vertical reel with this repo's reel.py. Use when asked to make, edit or fix a reel from a jobs/ folder.
---

1. Run `./run.ps1 <job> -NoClaude` once. It writes `<job>/out/words.json` (word timestamps), `out/plan.json` (default plan) and a first `out/reel.mp4`.
2. Read the instructions file(s) in the job folder and `out/words.json`. Edit `out/plan.json`; its fields are documented in `PLAN_PROMPT` in `reel.py`. Usually: set `keep` ranges to drop setup chatter, retakes and the sign-off; `key_terms`; `replacements` for misheard words; `music` if asked.
3. Copy the plan out of `out/` (it is rebuilt each run), then run `./run.ps1 <job> -Plan <copy>`.
4. Look at `out/preview.jpg` and read `out/reel.srt`. Fix the framing (`layout`, `face_on`, `screen_zoom`) or the cuts and re-render until it is right. Report `out/report.md`.
