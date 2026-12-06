"""Encode a recorded demo to 1080p MP4, laying voice clips under it at their logged times.

Usage: python3 mix.py <raw.webm> <out.mp4> [<voices_dir> <timeline.json>]
With voices, a soft synthesized chord pad (generated here, no samples) plays underneath and ducks
when anyone speaks. Set MUSIC=0 to leave it out.
The recorder flashes a black frame and logs its own clock time for it (sync_marker); the black frame's
end in the video gives the offset between that clock and video time.
"""
import json, os, re, subprocess, sys

raw, out = sys.argv[1], sys.argv[2]
voices, timeline = (sys.argv[3], json.load(open(sys.argv[4]))) if len(sys.argv) > 4 else (None, None)

def lufs(p):
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", p, "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", log)[-1])

def probe_duration(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", p]).decode())

MUSIC_GAIN = os.environ.get("MUSIC_GAIN", "0.2")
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
    # One fixed gain for all voices (not dynamic loudness, which also pumps up the quiet gaps).
    voice_gain = -16.0 - sum(lufs(f"{voices}/{c['id']}.wav") for c in clips) / len(clips)
    voice_mix = (f"{mixin}amix=inputs={len(clips)}:normalize=0,volume={voice_gain:.2f}dB,"
                 f"apad=whole_dur={length:.2f}")
    if os.environ.get("MUSIC", "1") != "0":
        # Two soft chords (Cmaj7 -> Am7) slowly crossfading every 16 s, low-passed, with a little echo.
        def chord(freqs, phase):
            tones = "".join(f"sine=f={f}:r=48000:d={length:.2f}[t{phase}{n}];" for n, f in enumerate(freqs))
            ins = "".join(f"[t{phase}{n}]" for n in range(len(freqs)))
            gain = f"0.5+0.5*{'sin' if phase == 'a' else '-1*sin'}(2*PI*t/32)"
            return tones + f"{ins}amix=inputs={len(freqs)}:normalize=0,volume='{gain}':eval=frame[c{phase}]"
        parts.append(chord([130.81, 164.81, 196.0, 246.94], "a"))
        parts.append(chord([110.0, 130.81, 164.81, 196.0], "b"))
        parts.append("[ca][cb]amix=inputs=2:normalize=0,lowpass=f=900,aecho=0.8:0.7:120|260:0.25|0.15,"
                     f"volume={MUSIC_GAIN},afade=t=in:st=0:d=3[music]")
        parts.append(f"{voice_mix},asplit[v1][v2]")
        parts.append("[music][v2]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=600[ducked]")
        parts.append("[v1][ducked]amix=inputs=2:normalize=0,alimiter=limit=0.84:level=false,"
                     f"afade=t=out:st={length - 2.5:.2f}:d=2.5[aout]")
    else:
        parts.append(f"{voice_mix},alimiter=limit=0.84:level=false,afade=t=out:st={length - 1.5:.2f}:d=1.5[aout]")
    cmd += ["-filter_complex", f"[0:v]{vf}[vout];" + ";".join(parts), "-map", "[vout]", "-map", "[aout]",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
else:
    cmd += ["-vf", vf, "-an"]
cmd += ["-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-r", "30",
        "-movflags", "+faststart", out]
subprocess.run(cmd, check=True)
print(f"Wrote {out} ({length:.1f}s, offset {offset:+.3f}s, {len(clips)} voice clips)")
