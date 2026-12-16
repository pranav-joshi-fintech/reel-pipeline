# Recording for reels (OBS)

A reel zooms into a part of your screen, so what matters is how many real pixels the zoomed text has. On the phone
the editor aims for glyphs about 38 px tall in a 1080-wide frame. At a typical 14 px editor font that is a 2.7x zoom,
which only shows ~400 source pixels of width. The more pixels each letter has in the recording, the sharper that zoom is.

## 1. Make the text bigger at the source (biggest win, free)

- Editor font 18-20 px (VS Code: `editor.fontSize: 20`, or Ctrl+= a few times; DrRacket: Edit > Preferences > Font size 18+).
  Terminal and browser zoom 125-150%. Letters that are 1.4x bigger need 1.4x less zoom and stay sharp.
- Or set Windows display scaling to 150% while recording (Settings > Display > Scale).
- Close side panels you won't talk about; fewer, larger lines frame better in a vertical crop.

## 2. Record at full resolution, never downscaled

OBS > Settings > Video:
- **Base (Canvas) Resolution** = your monitor's native resolution (e.g. 1920x1200, or 2560x1600 / 2880x1800 on a high-DPI laptop).
- **Output (Scaled) Resolution** = the same as Base. A 2560 screen recorded at 1920 throws away 25% of the detail
  the zoom needs.
- **FPS**: 30 is plenty for screen + talking (60 if you show fast motion). 72/144 Hz monitors: still pick 30 or 60.

## 3. High-quality encoder settings

OBS > Settings > Output > Output Mode: **Advanced** > Recording:
- Type: Standard. Recording Format: **MKV** (safe if OBS crashes; File > Remux Recordings turns it into MP4), or
  "Fragmented MP4" on recent OBS.
- Video Encoder: **NVIDIA NVENC HEVC** (or H.264) on your RTX 4050.
- Rate Control: **CQP**, CQ Level **16-18** (lower = better; text stays crisp). Preset: P5/P6 "Slow (Good Quality)".
  Profile: main. Keyframe interval 2 s. Look-ahead / Psycho-visual tuning: off for screen content.
- Do not use CBR at a low bitrate: sharp text edges are exactly what low bitrates smear.

## 4. Record the camera separately (big quality win for face shots)

Your current recordings overlay a ~557x314 webcam on the screen, so a full-screen face shot is upscaled ~3.5x and
soft. Record the camera as its own file instead:
- Install the **Source Record** plugin (by Exeldro) and add a Source Record filter to the webcam source (1080p, same
  encoder settings), or run a second recorder for the camera.
- Webcam: 1920x1080 at 30 fps in its properties (Resolution/FPS Type: Custom). Light your face from the front.
- Keep the mic as its own audio track; the pipeline finds the loudest voice track and syncs every file by audio, so
  the recorders can start in any order.

## 5. Small habits that help the edit

- Leave a second of silence before you start talking and after you finish; say retakes from the start of the sentence.
- Move the mouse to what you're talking about and pause on it; the editor reads the cursor and typing as "focus".
- Don't scroll while explaining a line; scroll, stop, then talk.
