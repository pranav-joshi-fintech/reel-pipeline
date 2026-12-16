# CapCut export: status and plan (handoff, 2026-12-15)

## Goal (from the user)
The pipeline should produce an editable CapCut project that uses real CapCut features (keyframes, text
animations, transitions, effects, filters, masks, stickers, SFX), not just an MP4. Reels must be high quality and
use motion graphics or browser recordings when needed.
References: docs/editing-principles.md (the YouTube model video plus the Instagram model reel).

## What's known
- CapCut 4.8 to 9.6 is installed. Drafts are in
  `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\<project>\`.
- All 10 of the user's drafts are **plain JSON** (not encrypted), including the newest ("1020", 2026-10-20).
- A draft folder contains:
  - `draft_content.json` (the timeline) and `draft_content.json.bak`
  - `draft_meta_info.json` (project list entry, material list)
  - `template-2.tmp` (a copy of content), `key_value.json`, `draft_cover.jpg`
  - subfolders: Resources/, Timelines/, matting/, smart_crop/, ...
- `draft_content.json` top level: `id`, `version` 360000, `new_version` "173.0.0", `duration` (microseconds),
  `fps`, `canvas_config`, `tracks[]`, `materials{}`, `keyframes{}`, `config`, `platform`, ...
- Tracks: `{type: video|audio|text|effect, segments[]}`. A segment has:
  - `material_id`
  - `source_timerange` / `target_timerange` in microseconds
  - `clip: {scale{x,y}, transform{x,y}, rotation, alpha}` (transform is in -1..1 canvas units)
  - `common_keyframes[]` (zoom and pan go here)
  - `extra_material_refs[]`, which point at speeds, canvases, material_animations, sound_channel_mappings, ...
- Materials in "1020" (worth copying as templates):
  - videos 43, audios 16, texts 25, effects 9, video_effects 2
  - material_animations 68 (text and clip in/out animations), text_templates 3, common_mask 5
  - hsl 21, speeds, canvases, beats, loudnesses, vocal_separations

## Next steps
1. **Learn by diffing.** Copy a tiny project, make one change in CapCut, close it, and diff `draft_content.json`.
   Repeat for each feature:
   - add a scale+position keyframe pair (zoom)
   - add a text with an intro animation (e.g. "pop") and font, stroke and shadow
   - add a transition between two clips
   - add an effect (vignette) and a filter
   - add a mask plus adjustment (darken around a focus)
   - add a sticker (arrow) and an SFX from CapCut's library
   This records the exact JSON for each feature, including resource ids for built-in animations and effects.
2. **Write the exporter.** Add `director/capcut.py`: plan + compile output (segments, camera keys, captions,
   spotlights, graphics) → draft folder. Reuse `compile.py`'s frame-exact timings; convert frames to microseconds.
   - Face/screen layouts → separate video tracks with scale/transform keyframes. For the floating-card look, the
     screen goes on the upper track over full-bleed face/B-roll.
   - Captions → a text track, one segment per page, with a text animation.
   - Spotlights → mask + darken, or an outline sticker, with keyframes.
   - Diagrams/code cards → render with the existing Remotion renderer as transparent overlay clips (ProRes 4444
     or WebM alpha) and import them as video segments with in/out animations. (Remotion stays the motion-graphics
     engine.)
   - SFX: whoosh on moves, pop on appearances (CapCut library ids, or the local sfx files).
3. **Register the draft.** Create a new folder under com.lveditor.draft. CapCut lists projects from
   `com.lveditor.draft/root_meta_info.json`, which has keys `all_draft_store[]`, `draft_ids` and `root_path`. Each
   store entry holds:
   - `draft_id` (must match the `draft_id` in the draft's draft_meta_info.json)
   - `draft_name`, `draft_fold_path`, `draft_json_file`, `draft_cover`, `draft_root_path`
   - timestamps and `draft_timeline_materials_size` (check the rest of an entry when implementing)
   Append an entry (after backing up the file) or test whether CapCut picks up the folder alone on restart.
4. Add `-Export capcut` to reel.py/run.ps1, test on gen-react-usestate, and open it in CapCut.
   Rule: CapCut must be closed while writing, and always write a new draft, never edit the user's own.

## Leftovers from the MP4 path
- Not yet visually confirmed: auto-blur of the student number (DrRacket reel, ~21-24 s) after the run-bridging fix,
  and captions moving clear of spotlights after the camera-clamp fix.
- gen-git-basics was not re-rendered with the latest fixes. The director/critic round for listcomp-docs and
  study-tips was not run.
- The headless `claude` CLI is not logged in inside the app. Use the file relay (`REEL_LLM_DIR`) with subagents,
  or run `claude auth login` in a normal terminal.
- Job outputs were deleted during cleanup. Footage inputs are kept; re-run to regenerate.
