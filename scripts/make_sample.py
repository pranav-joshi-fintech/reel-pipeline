"""Generate a test job: facecam.mp4 + screen.mp4 (OBS style, out of sync) + music.mp3 + instructions.txt.

    python scripts/make_sample.py jobs/sample

Windows only (speech comes from the built-in System.Speech voice). The facecam is a cartoon presenter,
deliberately underexposed with hiss and mains hum; the screen recording starts 1.7 s earlier and carries
a quieter copy of the mic, like OBS does, so syncing has something to find.
"""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SR = 48000
LINES = [  # (text, pause after in seconds)
    ("Okay, is this thing recording? Yeah, I think so.", 2.2),
    ("Here is how I find a bug in a Python script in under a minute.", 1.4),
    ("First, um, run it and read the last line of the traceback.", 1.6),
    ("That line tells you the file and the exact line number.", 1.2),
    ("Then put a breakpoint right above it.", 0.9),
    ("Step through it, and watch the variables change.", 2.0),
    ("That's it. Follow for more Python tips.", 1.5),
    ("Okay, let me stop the recording.", 1.0),
]
CODE = '''def load_scores(path):
    scores = {}
    with open(path) as f:
        for line in f:
            name, score = line.split(",")
            scores[name] = int(score)
    return scores


def average(scores):
    total = sum(scores.values())
    return total / len(scores)


if __name__ == "__main__":
    s = load_scores("scores.csv")
    breakpoint()
    print(average(s))
'''


def tts(text: str, out: Path) -> np.ndarray:
    ps = (f"Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"$s.Rate = 1; $s.SetOutputToWaveFile('{out}'); $s.Speak(\"{text}\"); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out), "-ar", str(SR), "-ac", "1", str(out) + ".48k.wav"], check=True)
    with wave.open(str(out) + ".48k.wav") as wf:
        return np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float32) / 32768


def save_wav(path: Path, x: np.ndarray) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1), wf.setsampwidth(2), wf.setframerate(SR)
        wf.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def encode(frames, size, fps, wav: Path, out: Path):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                          "-r", str(fps), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                          "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def main(job: Path):
    job.mkdir(parents=True, exist_ok=True)
    tmp = job / "_tmp"
    tmp.mkdir(exist_ok=True)
    voice, marks, t = [np.zeros(int(SR * 0.8), np.float32)], [], 0.8
    for i, (text, pause) in enumerate(LINES):
        a = tts(text, tmp / f"l{i}.wav")
        marks.append((t, t + len(a) / SR))
        voice += [a, np.zeros(int(SR * pause), np.float32)]
        t += len(a) / SR + pause
    voice = np.concatenate(voice)
    n = len(voice)
    rng = np.random.default_rng(1)
    tt = np.arange(n) / SR
    mic = 0.35 * voice + 0.006 * rng.standard_normal(n) + 0.004 * np.sin(2 * np.pi * 60 * tt)  # quiet, hiss, hum
    save_wav(tmp / "face.wav", mic)
    lead = 1.7  # screen recording started earlier
    screen_audio = np.concatenate([0.002 * rng.standard_normal(int(SR * lead)), 0.15 * voice + 0.002 * rng.standard_normal(n)])
    save_wav(tmp / "screen.wav", screen_audio)

    # facecam: cartoon presenter, dim room, mouth follows the voice
    fps, fw, fh = 30, 1280, 720
    env = np.abs(voice)[: n // (SR // fps) * (SR // fps)].reshape(-1, SR // fps).max(axis=1)

    def face_frames():
        for k, e in enumerate(env):
            img = Image.new("RGB", (fw, fh), (52, 48, 60))
            d = ImageDraw.Draw(img)
            d.rectangle([0, 470, fw, fh], fill=(70, 58, 50))                        # desk
            d.rectangle([900, 120, 1150, 330], fill=(80, 90, 110))                   # poster
            sway = int(8 * np.sin(k / 25))
            cx, cy = 640 + sway, 330
            d.ellipse([cx - 230, cy + 170, cx + 230, cy + 520], fill=(40, 70, 120))   # shoulders
            d.ellipse([cx - 120, cy - 150, cx + 120, cy + 150], fill=(150, 112, 90))  # head
            d.pieslice([cx - 125, cy - 165, cx + 125, cy + 40], 180, 360, fill=(35, 28, 25))  # hair
            blink = (k % 110) < 4
            for ex in (cx - 45, cx + 45):
                d.ellipse([ex - 14, cy - 20 - (1 if blink else 12), ex + 14, cy - 20 + (1 if blink else 12)], fill=(25, 25, 30))
            m = int(min(1, e * 6) * 38)
            d.ellipse([cx - 40, cy + 60 - m // 2, cx + 40, cy + 66 + m // 2], fill=(90, 30, 35))
            yield np.asarray(img)

    encode(face_frames(), (fw, fh), fps, tmp / "face.wav", job / "facecam.mp4")

    # screen: dark code editor, code typed in during the talk, a static sidebar and terminal
    sw, sh = 1920, 1080
    mono = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 24)
    ui = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 20)
    total_frames = int(len(screen_audio) / SR * fps)
    lines = CODE.splitlines()

    def screen_frames():
        for k in range(total_frames):
            ts = k / fps - lead
            img = Image.new("RGB", (sw, sh), (30, 30, 36))
            d = ImageDraw.Draw(img)
            d.rectangle([0, 0, sw, 40], fill=(45, 45, 52))
            d.text((20, 8), "scores.py  -  editor", font=ui, fill=(200, 200, 210))
            d.rectangle([0, 40, 260, sh - 48], fill=(37, 37, 44))
            for j, name in enumerate(["project", "  scores.py", "  scores.csv", "  README.md", "  tests"]):
                d.text((16, 60 + 30 * j), name, font=ui, fill=(170, 170, 185))
            shown = int(np.clip((ts - 3) / 26, 0, 1) * len(CODE))
            y, used = 70, 0
            for j, ln in enumerate(lines):
                part = ln[: max(0, shown - used)]
                used += len(ln) + 1
                d.text((290, y), f"{j + 1:>3}", font=mono, fill=(90, 90, 110))
                col = (120, 190, 250) if ln.strip().startswith(("def", "if", "return", "with", "for")) else (220, 220, 220)
                d.text((350, y), part, font=mono, fill=col)
                y += 34
            if (k // 15) % 2 == 0:
                d.rectangle([350 + 13 * len(part), y - 34, 352 + 13 * len(part), y - 8], fill=(240, 240, 240))
            if ts > 18:
                d.rectangle([260, 760, sw, sh - 48], fill=(20, 20, 24))
                d.text((290, 780), "$ python scores.py", font=mono, fill=(160, 220, 160))
                d.text((290, 820), "> scores.py(17)<module>()  -> print(average(s))", font=mono, fill=(220, 200, 140))
                d.text((290, 860), "(Pdb) p s", font=mono, fill=(220, 220, 220))
            d.rectangle([0, sh - 48, sw, sh], fill=(20, 22, 30))
            for j in range(9):
                d.rounded_rectangle([780 + 44 * j, sh - 40, 812 + 44 * j, sh - 8], 6, fill=(70, 80, 110))
            yield np.asarray(img)

    encode(screen_frames(), (sw, sh), fps, tmp / "screen.wav", job / "screen.mp4")

    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "aevalsrc=0.2*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.5*t))+0.15*sin(2*PI*277.2*t)+0.12*sin(2*PI*329.6*t)"
                    "+0.1*sin(2*PI*110*t)*lt(mod(t\\,0.5)\\,0.08):s=48000:d=40", "-af", "afade=t=in:d=1", "-b:a", "160k",
                    str(job / "music.mp3")], check=True)
    (job / "instructions.txt").write_text(
        "Quick Python debugging tip for beginners. Keep it tight and energetic.\n"
        "Cut the part at the start where I check if it's recording, and the end where I stop the recording.\n"
        "Screen on top, me on the bottom. Bold captions, highlight 'traceback' and 'breakpoint'.\n"
        "Use music.mp3 quietly under my voice. My mic is a bit noisy.\n", encoding="utf-8")
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    print("speech at", [f"{a:.1f}-{b:.1f}" for a, b in marks])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
