# Research notes (December 2026)

What already exists, what was reused, what was built and why. Condensed from four research passes (renderers, FOSS auto-editors, perception models, editing craft).

## Decisions

| Need | Picked | Why / rejected |
|---|---|---|
| Renderer | **Remotion 4** (React, frame-pure, `spring`/`interpolate`) with a fixed component library driven by a JSON plan | Free for individuals and companies of up to 3 people (company licence beyond that). Runner-up **HyperFrames** (HeyGen, Apache-2.0, HTML+GSAP): great for one-off motion graphics, but the LLM writes free-form HTML per video, it extracts every source frame to disk first, and its CLI sends telemetry by default (`DO_NOT_TRACK=1` opts out). Revideo/Motion Canvas: slowing down. MoviePy/Editly/FFCreator: slow or stale. Plain ffmpeg `zoompan`/`crop`: integer-pixel snapping makes slow zooms shake, no real motion graphics. |
| Word timing | faster-whisper large-v3-turbo (already working on CUDA), filler-preserving prompt | CrisperWhisper keeps fillers and has ~30 ms boundaries but is CC-BY-NC and needs a separate venv; WhisperX can't recover fillers Whisper dropped. Revisit if retake detection proves weak. |
| Faces | OpenCV YuNet (`cv2.FaceDetectorYN`, 230 KB ONNX) | MediaPipe dropped `mp.solutions`; YuNet is zero-dependency and robust to profile views. |
| Webcam overlay in an OBS capture | temporal-variance mask + rectangle fit + face check | Best fix is at the source: record the webcam as its own file (OBS *Source Record* plugin). |
| What's on screen | RapidOCR (ONNX, PP-OCR models) on change-triggered keyframes + frame differencing | PaddleOCR is painful on Windows; Florence-2 slower; Surya GPL. |
| Cursor | template matching of the arrow cursor in changed regions | No FOSS model infers zooms from pixels alone; every Screen-Studio-style tool (Cap, OpenScreen, Recordly, Screenize) logs cursor events at record time. A cursor/click log while recording would beat any detector. |
| Voice | ffmpeg chain (high-pass, afftdn, compressor, de-ess) + two-pass loudness to -14 LUFS / -1 dBTP | DeepFilterNet3 / ClearerVoice MossFormer2 are better denoisers; optional upgrade. |
| LLM | `claude -p` headless, `--json-schema`, `--tools Read` for images | Uses the Claude subscription; no API key needed. |

## Projects worth knowing

- **video-use** (browser-use, MIT): Claude Code skill that edits from a packed word transcript into an EDL, renders with ffmpeg and self-checks every cut boundary on the rendered output, max 3 repair passes. No zooms, conversational rather than batch. Ideas taken: packed transcript, cut padding 30–200 ms, 30 ms audio fades, check cuts on the *output*, bounded critic loop.
- **EditDuet** (Adobe, SIGGRAPH 2025): editor agent + critic agent; failure rate 23.8% → 8.2% with the critic. Basis for the critic loop here.
- **Cap** (AGPL) zoom engine: critically damped springs, click windows −300 ms…+2.5 s, merge overlaps, drop < 1 s, ≥ 4 s between zooms, clamp centre to [0.5/z, 1−0.5/z], ease `cubic-bezier(0.16,1,0.3,1)`. Maths reimplemented, no code copied.
- **Screenize**: zoom level by activity type (typing, click, scroll). **ClipsAI**: face-tracked 9:16 crop. **auto-editor**: silence cutting (not needed: cuts come from word timings).
- **pycaps** / Remotion **template-tiktok**: word-by-word caption styling; **Manim**, **excalidraw-animate**: diagrams.

## Craft rules (the numbers the director and critic enforce)

- Visual change every 2–4 s, never > 5 s static, no shot < 1.0 s outside montage. First word within 0.3 s; hook text ≤ 7 words.
- Zoom 1.5× default (1.2–2.5×), transitions 400–700 ms eased (never linear), hold ≥ 1.5 s (≥ 2 s with text), start the zoom 300–500 ms *before* the action.
- Phone legibility: rendered UI/code text ≥ ~36 px em at 1080 wide → never show a full 1080p desktop as a readable shot.
- Facecam: full face for hook/opinion/CTA, split when narration references the screen for > 4 s, screen-only for detail. Alternate punch-in 1.0 / 1.12–1.2 on jump cuts. Eyes ~ 1/3 from the top.
- Safe zone (TikTok ∪ Reels ∪ Shorts): keep captions/faces/CTAs in x 60–960, y 210–1560.
- Captions: heavy sans, 60–75 px (≥ 48), 1–4 words, ≤ 2 lines, one highlight colour, never over the face or the zoom target.
- Motion graphics: enter 200–300 ms ease-out, exit 150–200 ms, ≤ 2 elements entering at once, every overlay tied to a spoken word (±150 ms).
- Audio: -14 LUFS, ≤ -1 dBTP; music 18–24 dB under voice; whoosh ≤ 1 per 4 s; gaps > 250 ms removed with 80–150 ms pad before words; 5–30 ms fades at every cut.

Sources: Remotion licence/pricing and video-tag docs (remotion.dev), HyperFrames repo/docs, video-use SKILL.md, EditDuet (arXiv 2509.10761), Cap PR #1504, opus.pro / Epidemic Sound / Tella / Screen Studio editing guides, Material and Atlassian motion specs, platform safe-zone guides (Adaptly, Reap), loudness guides (forasoft, OpenClip).
