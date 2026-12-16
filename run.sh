#!/usr/bin/env bash
# macOS / Linux launcher (Windows: run.ps1). Same options:
#   ./run.sh jobs/my-video                       # Claude directs and critiques (needs `claude` signed in)
#   ./run.sh jobs/my-video --plan jobs/my-video/plan.json
#   ./run.sh jobs/my-video --no-llm              # perception + brief only
#   ./run.sh jobs/my-video --auto                # the built-in automatic director (no Claude needed)
#   ./run.sh jobs/my-video --preview             # half-resolution render
#   ./run.sh jobs/my-video --format landscape    # 16:9 for YouTube (default: from the instructions, else 9:16)
#   ./run.sh jobs/my-video --blur                # soften the room behind the speaker
#   ./run.sh --sample react-usestate             # synthetic test job (testgen/scenarios.py; "all" for every one)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"
export PYTHONUTF8=1 PYTHONUNBUFFERED=1

command -v ffmpeg >/dev/null || { echo "ffmpeg is needed: brew install ffmpeg / sudo apt install ffmpeg"; exit 1; }
command -v node >/dev/null || { echo "Node.js 18+ is needed for the renderer: https://nodejs.org"; exit 1; }

REQ="$ROOT/requirements.txt"
STAMP="$VENV/.req-$( (sha1sum "$REQ" 2>/dev/null || shasum "$REQ") | cut -c1-12)"
if [ ! -f "$STAMP" ]; then
  echo "==> Setting up Python environment (first run downloads a few hundred MB)"
  [ -x "$PY" ] || python3 -m venv "$VENV"
  "$PY" -m pip install --quiet --upgrade pip
  "$PY" -m pip install --quiet -r "$REQ"
  touch "$STAMP"
fi
if [ ! -d "$ROOT/renderer/node_modules" ]; then
  echo "==> Installing the Remotion renderer (npm ci)"
  (cd "$ROOT/renderer" && npm ci --no-audit --no-fund)
fi

get_model() {  # url dest
  [ -f "$2" ] && return
  mkdir -p "$(dirname "$2")"
  echo "==> Downloading $(basename "$2")"
  curl -fL "$1" -o "$2.part" && mv "$2.part" "$2"
}
get_model https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx \
  "$ROOT/.cache/models/face_detection_yunet_2023mar.onnx"

if [ "${1:-}" = "--sample" ]; then
  get_model https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx "$ROOT/.cache/kokoro/kokoro-v1.0.onnx"
  get_model https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin "$ROOT/.cache/kokoro/voices-v1.0.bin"
  exec "$PY" "$ROOT/testgen/make.py" "${2:?name a sample, or all}"
fi
[ $# -ge 1 ] || { sed -n '2,7p' "$0"; exit 1; }
exec "$PY" "$ROOT/reel.py" "$@"
