"""Encode a recorded demo to 1080p MP4, laying voice clips under it at their logged times.

Usage: python3 mix.py <raw.webm> <out.mp4> [<voices_dir> <timeline.json>]
The recorder flashes a black frame and logs its own clock time for it (sync_marker); the black frame's
end in the video gives the offset between that clock and video time.
"""
import json, re, subprocess, sys

raw, out = sys.argv[1], sys.argv[2]
voices, timeline = (sys.argv[3], json.load(open(sys.argv[4]))) if len(sys.argv) > 4 else (None, None)

def probe_duration(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", p]).decode())

start = 0.4
offset = 0.0
if timeline and timeline.get("sync_marker") is not None:
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", raw, "-t", "10", "-an", "-vf",
                          "blackdetect=d=0.05:pix_th=0.05", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.search(r"black_end:([\d.]+)", log)
    if not m:
        sys.exit("sync flash not found in video")
    black_end = float(m.group(1))
    offset = black_end - timeline["sync_marker"]  # video_time = clock_time + offset
    start = black_end + 0.1                         # cut the flash out

length = probe_duration(raw) - start - 1.0
vf = (f"scale=1920:1080:flags=lanczos,fade=t=in:st=0:d=0.8,"
      f"fade=t=out:st={length - 1.5:.2f}:d=1.5,format=yuv420p")
cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", raw]
clips = timeline["clips"] if timeline else []
for c in clips:
    cmd += ["-i", f"{voices}/{c['id']}.wav"]
if clips:
    parts = []
    for i, c in enumerate(clips, 1):
        delay = max(0, round((c["t"] + offset - start) * 1000))
        parts.append(f"[{i}:a]aresample=48000,adelay={delay}:all=1[a{i}]")
    mixin = "".join(f"[a{i}]" for i in range(1, len(clips) + 1))
    parts.append(f"{mixin}amix=inputs={len(clips)}:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,apad,"
                 f"afade=t=out:st={length - 1.5:.2f}:d=1.5[aout]")
    cmd += ["-filter_complex", f"[0:v]{vf}[vout];" + ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
else:
    cmd += ["-vf", vf, "-an"]
cmd += ["-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-r", "30",
        "-movflags", "+faststart", out]
subprocess.run(cmd, check=True)
print(f"Wrote {out} ({length:.1f}s, offset {offset:+.3f}s, {len(clips)} voice clips)")
