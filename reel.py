"""AI-directed reel editor: dump clips + instructions in a folder, get a professionally edited vertical reel.

    python reel.py <job folder> [--plan PLAN.json] [--passes N] [--model opus] [--no-llm] [--preview]

Stages (each cached in <job>/out/cache, so re-runs only redo what changed):
  1. ingest     probe clips, facecam vs screen recording vs OBS capture with a webcam overlay, audio sync, CFR proxies
  2. perceive   word-level transcript, face track, what changes on screen and where, OCR of screen keyframes
  3. direct     Claude reads the transcript + annotated keyframes + the instructions and writes a plan
  4. compile    plan -> exact timeline: cuts on word boundaries, eased camera moves, layouts, captions, overlays
  5. render     Remotion (renderer/) draws the video; ffmpeg mixes voice, sound effects and music to -14 LUFS
  6. critique   automatic checks + Claude reviews frames of the render and revises the plan; repeat
Without a signed-in `claude` CLI (or with --no-llm) it stops after writing out/director/brief.md: an agent (or you)
writes out/director/plan.json and re-runs with --plan.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

from director import audio as A
from director.assets import prepare as prepare_assets
from director import critic as C
from director.brief import build_brief
from director.compile import FPS, compile_plan, screen_em
from director.llm import LLMUnavailable, ask
from director.media import (AUDIO_EXT, VIDEO_EXT, classify, extract_audio, find_offset, from_dict, make_proxy, probe,
                            read_frames, to_dict)
from director.perceive import (annotate_keyframe, content_bounds, face_track, ocr_keyframes, screen_analysis,
                               transcribe)
from director.plan import SCHEMA, normalize
from director.autoplan import audit, autoplan
from director.speech import analyze as analyze_speech, brief_section as ear_section
from director.util import ROOT, cached, die, dump, file_key, load, log, run


def ingest(job: Path, out: Path) -> dict:
    vids = sorted(p for p in job.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT)
    if not vids:
        die(f"no video files in {job}")
    key = "|".join(file_key(v) for v in vids) + "|v3"

    def do():
        log(f"ingest: {len(vids)} clip(s)")
        clips = [probe(v, i) for i, v in enumerate(vids)]
        for c in clips:
            classify(c)
            log(f"  {c.p.name}: {c.role} {c.width}x{c.height} {c.duration:.1f}s" + (f" cam {c.cam_rect}" if c.cam_rect else ""))
        voiced = [c for c in clips if c.voice_stream is not None]
        if not voiced:
            die("none of the clips has audio")
        faces = [c for c in voiced if c.role in ("face", "combined")]
        master = max(faces or voiced, key=lambda c: c.voice_level)
        m = extract_audio(master, out / "cache" / "sync_master.wav", 8000)
        for c in clips:
            if c is not master and c.voice_stream is not None:
                # clip_time = master_time + offset
                c.offset, conf = find_offset(m, extract_audio(c, out / "cache" / f"sync_{c.id}.wav", 8000), 8000)
                log(f"  sync {c.p.name}: {c.offset:+.2f}s (confidence {conf:.2f})")
        media = out / "media"
        media.mkdir(parents=True, exist_ok=True)
        for c in clips:
            make_proxy(c, media / f"{c.id}.mp4")
            c.proxy = f"{c.id}.mp4"
        return {"clips": [to_dict(c) for c in clips], "master": master.id}
    return cached(out / "cache" / "ingest.json", key, do)


def perceive(job: Path, out: Path, ing: dict, instructions: str) -> dict:
    clips = [from_dict(d) for d in ing["clips"]]
    master = next(c for c in clips if c.id == ing["master"])
    face = next((c for c in clips if c.role in ("face", "combined")), None)
    screen = next((c for c in clips if c.role == "screen"), None) or (face if face and face.role == "combined" else None)
    key = file_key(master.p) + json.dumps(ing["clips"], sort_keys=True)[:2000] + "|p4"
    res = {"master": master.id, "face": face.id if face else None, "screen": screen.id if screen else None}

    def words():
        wav = out / "cache" / "voice16k.wav"
        extract_audio(master, wav, 16000)
        log("perceive: transcribing")
        return transcribe(wav, instructions[:300])
    res["words"] = cached(out / "cache" / "words.json", key + "w", words)
    log(f"perceive: {len(res['words'])} words")
    if face:
        res["face_track"] = cached(out / "cache" / "face_track.json", key + "f",
                                   lambda: face_track(face, master.duration))
        log(f"perceive: face track {len(res['face_track'])} samples")
    if screen:
        res["screen_an"] = cached(out / "cache" / "screen.json", key + "s", lambda: screen_analysis(screen, master.duration))
        kd = out / "director"
        res["ocr"] = cached(out / "cache" / "ocr.json", key + "o" + str(res["screen_an"]["keyframes"]),
                            lambda: ocr_keyframes(screen, res["screen_an"]["keyframes"], kd / "keyframes"))
        marked = []
        for fr in res["ocr"]["frames"]:
            src = kd / "keyframes" / f"kf{fr['k']:02d}.jpg"
            dst = kd / f"kf{fr['k']:02d}_marked.jpg"
            if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
                annotate_keyframe(src, fr["items"], dst)
            marked.append(str(dst.relative_to(out)).replace("\\", "/"))
        res["marked"] = marked
        log(f"perceive: {len(res['screen_an']['events'])} screen events, {len(res['ocr']['frames'])} keyframes, "
            f"{len(res['ocr']['texts'])} distinct texts, text height ~{res['ocr']['text_h']:.0f}px")
    return res


def context(ing: dict, per: dict, out: Path) -> dict:
    clips = {d["id"]: from_dict(d) for d in ing["clips"]}
    master = clips[per["master"]]
    ctx = {"duration": master.duration, "sources": {}, "offsets": {}, "screen_id": None, "face_id": None}
    for cid in {per.get("face"), per.get("screen")} - {None}:
        c = clips[cid]
        ctx["sources"][cid] = {"src": c.proxy, "width": c.width, "height": c.height}
        ctx["offsets"][cid] = c.offset
    if per.get("screen"):
        sc = clips[per["screen"]]
        ctx["screen_id"] = sc.id
        ctx["screen_bounds"] = content_bounds(sc, per["ocr"])
        ctx["ocr"], ctx["screen"] = per["ocr"], per["screen_an"]
        if sc.role == "combined" and sc.cam_rect:
            x, y, w, h = sc.cam_rect
            # paint the webcam overlay out of the screen panel with the colour around it (median over the whole video)
            rings = []
            for img in read_frames(sc.p, [sc.duration * k / 8 for k in range(1, 8)]):
                if img is not None:
                    rings.append(np.concatenate([img[max(0, y - 14):max(1, y - 4), x:x + w].reshape(-1, 3),
                                                 img[y:y + h, max(0, x - 14):max(1, x - 4)].reshape(-1, 3)]))
            col = np.median(np.concatenate(rings), axis=0).astype(int) if rings else np.array([255, 255, 255])
            ctx["cam_mask"] = [{"x": x - 4, "y": y - 4, "w": w + 8, "h": h + 8,
                                "color": "#%02x%02x%02x" % (col[2], col[1], col[0])}]
    if per.get("face"):
        fc = clips[per["face"]]
        ctx["face_id"] = fc.id
        if fc.role == "combined" and fc.cam_rect:
            x, y, w, h = fc.cam_rect
            ctx["face_bounds"] = [x + 4, y + 4, w - 8, h - 8]
        else:
            ctx["face_bounds"] = [0, 0, fc.width, fc.height]
        ctx["face_track"] = per.get("face_track") or []
        ctx["face_box"] = fc.face_box
    return ctx


def render(props: dict, out: Path, name: str, scale: float = 1.0) -> Path:
    media = out / "media"
    (media / "fonts").mkdir(parents=True, exist_ok=True)
    for problem in prepare_assets(props, out.parent, media):
        log("assets: " + problem)
    for f in (ROOT / "fonts").glob("*.ttf"):
        if not (media / "fonts" / f.name).exists():
            shutil.copy(f, media / "fonts")
    pf = out / "cache" / f"{name}.props.json"
    dump(pf, props)
    video = out / "cache" / f"{name}.video.mp4"
    log(f"render: {props['durationInFrames']} frames" + (f" at {scale:.0%}" if scale != 1 else ""))
    p = subprocess.run(["node", str(ROOT / "renderer" / "render.mjs"), str(pf), str(media), str(video), f"--scale={scale}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("render failed:\n" + (p.stderr or p.stdout)[-3000:])
    return video


def mux(video: Path, wav: Path, dest: Path) -> None:
    run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(dest)])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job", type=Path)
    ap.add_argument("--plan", type=Path, help="use this plan instead of asking Claude")
    ap.add_argument("--passes", type=int, default=2, help="critic passes (render, review, revise); 0 = none")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--no-llm", action="store_true", help="never call claude; write the brief and stop if no --plan")
    ap.add_argument("--format", choices=["portrait", "landscape"],
                    help="portrait 9:16 (Reels / Shorts / TikTok) or landscape 16:9 (YouTube). Default: from the "
                         "instructions (\"landscape\", \"16:9\", \"YouTube video\"), else portrait")
    ap.add_argument("--blur", action=argparse.BooleanOptionalAction, default=None,
                    help="soften the room behind the speaker (default: when the instructions ask for a blurred "
                         "background / bokeh / depth of field, or the plan sets background_blur)")
    ap.add_argument("--auto", action="store_true", help="use the built-in automatic director instead of Claude (no LLM)")
    ap.add_argument("--preview", action="store_true", help="half-resolution final render (fast)")
    args = ap.parse_args()
    job = args.job.resolve()
    out = job / "out"
    (out / "cache").mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in job.iterdir() if p.is_file())
    instructions = "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files if p.suffix.lower() in {".txt", ".md"})
    extras = [p.name for p in files if p.suffix.lower() in AUDIO_EXT]
    if (job / "inserts").is_dir():  # memes, GIFs, pictures the creator wants available
        extras += [f"inserts/{p.name}" for p in sorted((job / "inserts").iterdir()) if p.is_file()]

    ing = ingest(job, out)
    per = perceive(job, out, ing, instructions)
    ctx = context(ing, per, out)
    fmt = args.format or ("landscape" if re.search(r"\b(landscape|16:9|horizontal|widescreen|youtube video|long-?form)\b",
                                                   instructions, re.I) else "portrait")
    ctx["format"] = fmt
    log(f"format: {fmt}")
    ctx["blur_cli"] = args.blur
    ctx["blur"] = bool(re.search(
        r"\b(blur(red)?( the)? (back ?ground|room|bg)|background blur|bokeh|depth of field|portrait mode)\b", instructions, re.I))
    words = per["words"]
    if not words:
        die("no speech found in the voice track")
    clips_info = [{"name": Path(d["path"]).name, "role": d["role"], "width": d["width"], "height": d["height"],
                   "duration": d["duration"]} for d in ing["clips"]]
    text_ids = set((per.get("ocr") or {}).get("texts", {}))
    act_ids = {e["id"] for e in (per.get("screen_an") or {}).get("events", [])}
    has_face, has_screen = bool(ctx["face_id"]), bool(ctx["screen_id"])
    ddir = out / "director"
    ddir.mkdir(parents=True, exist_ok=True)
    dump(ddir / "words.json", words)
    brief = build_brief(job, instructions, clips_info, words, per.get("ocr"), per.get("screen_an"), per.get("marked", []),
                        extras, None, fmt)
    # the editor's ear: cuttable takes, stutters, stressed words (director/speech.py)
    from director.media import read_wav
    wav16 = out / "cache" / "voice16k.wav"
    an = analyze_speech(words, read_wav(wav16) if wav16.exists() else None, 16000, instructions)
    dump(ddir / "speech.json", an)
    brief = brief.replace("## How a professional", ear_section(an, words) + "\n\n## How a professional", 1)
    (ddir / "brief.md").write_text(brief, encoding="utf-8")
    dump(ddir / "plan.schema.json", SCHEMA)

    use_llm = not args.no_llm
    auto = args.auto
    if args.plan:
        raw = load(args.plan)
    elif auto:
        raw = autoplan(words, an, per, has_face, has_screen, instructions)
        log("director: automatic (no LLM)")
    else:
        raw = None
        if use_llm:
            try:
                raw = ask(brief, SCHEMA, cwd=out, model=args.model, read_dirs=[out], label="director")
            except LLMUnavailable as e:
                log(f"director unavailable: {e}")
                log("director: using the automatic director instead (--no-llm stops at the brief)")
                raw, auto = autoplan(words, an, per, has_face, has_screen, instructions), True
        if raw is None:
            print(f"\nBrief written to {ddir / 'brief.md'} (format: {ddir / 'plan.schema.json'}).\n"
                  f"Write the plan to {ddir / 'plan.json'} and run again with --plan {ddir / 'plan.json'}")
            return 3

    history = []
    passes = max(0, args.passes) if use_llm and not args.plan and not auto else 0
    for attempt in range(passes + 1):
        plan, problems = normalize(raw, words, has_face, has_screen, text_ids, act_ids)
        problems += audit(plan, words, an)
        # the caption look is the owner's choice, not the director's: clean unless the instructions ask for bold
        want_bold = bool(re.search(r"\b(bold|outlined|meme|mrbeast|hormozi)\b", instructions, re.I))
        if plan.get("caption_style", "clean") != ("bold" if want_bold else "clean"):
            problems.append(f"caption_style set to {'bold' if want_bold else 'clean'} (from the instructions)")
            plan["caption_style"] = "bold" if want_bold else "clean"
        dump(ddir / f"plan.v{attempt}.json", plan)
        comp = compile_plan(plan, words, ctx)
        props, meta = comp["props"], comp["meta"]
        # audio
        log("audio: voice chain, cut, sound design, master")
        master = from_dict(next(d for d in ing["clips"] if d["id"] == per["master"]))
        voice = extract_audio(master, out / "cache" / "voice48k.wav", A.SR, A.voice_chain("light"))
        vcut = A.assemble(voice, meta["segments"], FPS)
        total = props["durationInFrames"] / FPS
        vcut = vcut[: int(total * A.SR)] if len(vcut) >= int(total * A.SR) else np.pad(vcut, (0, int(total * A.SR) - len(vcut)))
        sfx = A.sfx_track(meta["sfx"], total) if plan.get("sfx", True) else None
        music = job / plan["music"] if plan.get("music") else None
        mixinfo = A.mix(out / "cache", vcut, sfx, music, float(plan.get("music_db", -24)), total, out / "cache" / "mix.wav")
        final = attempt == passes
        video = render(props, out, f"v{attempt}", 0.5 if (args.preview or not final) else 1.0)
        reel = out / ("reel.mp4" if final else f"draft{attempt}.mp4")
        mux(video, out / "cache" / "mix.wav", reel)
        video.unlink(missing_ok=True)  # the silent render is inside the muxed file now: keep the job folder small
        checks = C.auto_checks(props, meta, words, screen_em(per.get("ocr") or {"frames": []}), mixinfo)
        frames = C.review_frames(props, meta)
        sheets = C.contact_sheets(reel, frames, ddir / f"review{attempt}")
        rep = {"attempt": attempt, "auto": checks, "problems": problems, "sheets": [str(s.relative_to(out)) for s in sheets]}
        dump(ddir / f"review{attempt}.json", rep)
        history.append(rep)
        if final:
            for d in out.glob("draft*.mp4"):  # earlier passes, superseded by reel.mp4
                d.unlink(missing_ok=True)
            break
        prompt = (brief + "\n\n# Critique pass\nThis is the plan you (the director) wrote:\n```json\n" + json.dumps(plan) +
                  "\n```\nThe shots as rendered (measured):\n" + C.shot_table(props, screen_em(per.get("ocr") or {"frames": []})) +
                  "\n\nAutomatic checks found:\n" + "\n".join(f"- [{c['severity']}] {c['t']}s {c['problem']}" for c in checks + [{"severity": "low", "t": 0, "problem": p} for p in problems]) +
                  "\n\nRendered review frames (timestamps burned in), look at all of them with Read:\n" +
                  "\n".join(f"- {s}" for s in rep["sheets"]) + "\n\n" + C.CRITIC_RUBRIC)
        try:
            crit = ask(prompt, C.CRITIC_SCHEMA, cwd=out, model=args.model, read_dirs=[out], label=f"critic {attempt + 1}")
        except LLMUnavailable as e:
            log(f"critic unavailable: {e}; keeping this draft as the result")
            shutil.copy(reel, out / "reel.mp4")
            break
        dump(ddir / f"critique{attempt}.json", crit)
        log(f"critic: score {crit.get('score')}/10, {len(crit.get('issues', []))} issues: {crit.get('verdict', '')[:160]}")
        raw = crit.get("revised_plan") or raw

    m = C.measure_output(out / "reel.mp4")
    report = [f"# Reel report", "", f"- Output: reel.mp4, {m['width']}x{m['height']}, {m['duration']:.1f}s "
              f"(from {ctx['duration']:.1f}s of footage), {m['lufs']} LUFS, true peak {m['true_peak']} dBTP",
              f"- Shots: {len(props['layouts'])}, cuts: {len(props['segments'])}, overlays: {len(props['overlays'])}, graphics: {len(props['graphics'])}",
              f"- Director notes: {plan.get('notes', '')}", "", "## Open issues (automatic checks)"]
    report += [f"- [{c['severity']}] {c['t']}s {c['problem']}" for c in history[-1]["auto"]] or ["- none"]
    report += ["", "## Review sheets"] + [f"- out/{s}" for s in history[-1]["sheets"]]
    (out / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    ok = m["width"] == 1080 and m["height"] == 1920 and m["has_audio"]
    return 0 if ok or args.preview else 1


if __name__ == "__main__":
    sys.exit(main())
