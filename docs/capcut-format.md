# CapCut draft format: field notes

These were learned from real CapCut desktop drafts (CapCut 9.6, draft `version` 360000, `new_version` "173.0.0"). Times
are in **microseconds**.

## Built-in assets are resource ids + local cache paths
Every CapCut library asset (text/clip animation, video effect, filter, font, sticker) is stored as:
- `resource_id` / `effect_id`: the library id, e.g. "6798320902548230669" = the "Fade Out" animation
- `path`: `%LOCALAPPDATA%/CapCut/User Data/Cache/effect/<resource_id>/<hash>`, the downloaded asset folder
- plus `name`, `category_id`, `category_name`, `platform: "all"`

Consequences for the exporter:
- We can only reference assets we know an id for. Build a catalogue by scanning your local drafts and the
  `Cache/effect/` folder (folder name = resource id). The open question is whether CapCut re-downloads an asset
  whose cache path is missing; test this.
- Prefer assets already in the cache: they are guaranteed to load.

## Animations (`materials.material_animations[]`)
```json
{"id": "<uuid>", "type": "sticker_animation",
 "animations": [{"id": "6798320902548230669", "type": "out", "start": 3300000, "duration": 500000,
                 "path": ".../Cache/effect/6798320902548230669/<hash>", "resource_id": "6798320902548230669",
                 "name": "Fade Out", "category_id": "2037708242", "panel": "video", "material_type": "video",
                 "platform": "all", "source_platform": 1}]}
```
- A segment uses an animation by listing the material's `id` in `extra_material_refs`.
- `type` is "in", "out" or "loop". `start` is relative to the segment.

## Video effects (`materials.video_effects[]`)
- Fields: `effect_id`/`resource_id`, `name` (e.g. "Paused"), `type` "video_effect", `path`, `value` 1.0,
  `apply_target_type` (2 = global on the effect track; check segment-bound effects), `category_name`.
- They live as segments on a track of `type: "effect"`.

## Text (`materials.texts[]`)
- `content` is a JSON **string**: `{"text": "...", "styles": [{"fill": {...solid color [r,g,b] 0..1},
  "font": {"path": "<ttf path>", "id": "<resource id>"}, "strokes": [{"width": 0.06, "color": [0,0,0]}],
  "size": 13, "range": [0, len]}]}`
- Flat fields mirror it: `font_path`, `font_size`, `text_color`, `border_width`/`border_color`,
  `has_shadow` + `shadow_color`/`shadow_alpha`/`shadow_smoothing`/`shadow_distance`/`shadow_angle`,
  `letter_spacing`, `line_spacing`, `alignment`, `bold_width`.
- The font `path` is a plain .ttf path, so our own fonts (Instrument Serif, Inter in repo `fonts/`) can probably be
  referenced directly; test this.
- Example seen in real drafts: Bebas Neue, white fill, black 0.06 stroke.

## Video segments
- `clip: {scale{x,y}, transform{x,y} (-1..1 canvas units), rotation, alpha}`, `uniform_scale`
- `source_timerange` / `target_timerange` {start, duration} in µs, `speed`, `volume`
- `common_keyframes[]` holds keyframes. **None of the drafts examined use keyframes.** Capture the format by
  diffing (add one scale keyframe pair in CapCut).

## Project index
See capcut-plan.md step 3 (`root_meta_info.json`).

## Still to capture by diffing
Keyframes, transitions, masks, filters/adjustments (`hsl` and adjust materials), stickers, SFX from the library, and
canvas blur background.

## Asset catalogue (`python -m director.capcut_catalogue` → .cache/capcut_catalogue.json)
Typical drafts already contain working examples (with full JSON) of:
- **transitions:** Black Fade, Left, Slide, Blur, Superimpose
- **text/clip animations:** Fade In/Out, Slide Up/Down, Blur, Flip Verbatim, Font Change
- **video effects:** Blur, Edge Glow, Exposure, Black Noise, Paused, Pile Together, Fireworks
- **masks:** Rectangle (plus adjust_masks)
- **library SFX:** a "Pop Message" sound
- **sticker:** a pause button
- **text templates:** 3

So their JSON can be copied as templates instead of diffing. Only keyframes still need a diff.
"*" (not in cache) may be a false negative: check how the cache folders are named before trusting it.
