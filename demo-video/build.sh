#!/usr/bin/env bash
# Records a demo against the running app and encodes a 1080p MP4.
# Usage: build.sh                              -> out/memories-demo.mp4 (product tour, silent)
#        build.sh conversation                 -> out/memories-conversation.mp4 (silent)
#        build.sh conversation <kokoro_dir>    -> same, voiced with Kokoro stock voices
# Prereqs: backend on :8000, frontend on :3000 (see the root README). Seeds the demo vault first.
# <kokoro_dir> holds kokoro-v1.0.int8.onnx and voices-v1.0.bin; needs `pip install kokoro-onnx soundfile`
# (set PYTHON to the interpreter that has them). MUSIC=0 leaves out the background pad.
set -euo pipefail
cd "$(dirname "$0")"
API=${API_URL:-http://localhost:8000}
curl -sf -X POST "$API/api/v1/demo/seed" > /dev/null
rm -rf out/raw && mkdir -p out/raw

if [ "${1:-}" = "conversation" ]; then
  if [ -n "${2:-}" ]; then
    "${PYTHON:-python3}" make_voices.py "$2" out/voices
    RAW=$(node record_conversation.js out/raw out/voices | tail -1)
    python3 mix.py "$RAW" out/memories-conversation.mp4 out/voices out/raw/timeline.json
  else
    RAW=$(node record_conversation.js out/raw | tail -1)
    python3 mix.py "$RAW" out/memories-conversation.mp4
  fi
else
  RAW=$(node record.js out/raw | tail -1)
  python3 mix.py "$RAW" out/memories-demo.mp4
fi
