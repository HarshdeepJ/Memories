#!/usr/bin/env bash
# Records a demo against the running app and encodes a 1080p MP4.
# Usage: build.sh            -> out/memories-demo.mp4 (product tour)
#        build.sh conversation -> out/memories-conversation.mp4 (user talking to the product)
# Prereqs: backend on :8000, frontend on :3000 (see README). Seeds the demo vault first.
set -euo pipefail
cd "$(dirname "$0")"
API=${API_URL:-http://localhost:8000}
curl -sf -X POST "$API/api/v1/demo/seed" > /dev/null
if [ "${1:-}" = "conversation" ]; then SCRIPT=record_conversation.js; NAME=memories-conversation; else SCRIPT=record.js; NAME=memories-demo; fi
rm -rf out/raw && mkdir -p out/raw
RAW=$(node "$SCRIPT" out/raw | tail -1)
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$RAW")
START=0.4
END=$(python3 -c "print(round($DUR-$START-1.0,2))")
ffmpeg -v error -y -ss $START -i "$RAW" -t "$END" \
  -vf "scale=1920:1080:flags=lanczos,fade=t=in:st=0:d=0.8,fade=t=out:st=$(python3 -c "print($END-1.5)"):d=1.5,format=yuv420p" \
  -c:v libx264 -preset slow -crf 18 -r 30 -movflags +faststart -an out/$NAME.mp4
echo "Wrote $(pwd)/out/$NAME.mp4"
