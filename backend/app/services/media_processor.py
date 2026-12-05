import asyncio
import logging
from pathlib import Path
import shutil
import subprocess
import tempfile

logger = logging.getLogger(__name__)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".avi", ".mkv"}


def is_video_uri_or_mime(uri: str | None = None, mime_type: str | None = None) -> bool:
    if mime_type and mime_type.lower().startswith("video/"):
        return True
    if uri:
        clean = uri.split("?")[0].lower()
        return any(clean.endswith(ext) for ext in VIDEO_EXTENSIONS)
    return False


def _extract_video_keyframes_sync(video_bytes: bytes, ext: str = ".mp4", max_frames: int = 3) -> list[bytes]:
    """
    Uses ffmpeg to sample up to 3 crisp JPEG keyframes across a video clip so
    both Gemini Live (realtime image frames) and Gemini RAG can observe the
    place, lighting, weather, and movement without hitting payload limits.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin or not video_bytes:
        return []

    suffix = ext if ext.startswith(".") else f".{ext}"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        in_path = tmp / f"clip{suffix}"
        in_path.write_bytes(video_bytes)
        out_pattern = tmp / "frame_%02d.jpg"

        # Sample evenly spaced frames (~1 fps capped at max_frames, scaled to 768px max width)
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(in_path),
            "-vf",
            "fps=1/2,scale='min(768,iw)':-2",
            "-frames:v",
            str(max_frames),
            "-q:v",
            "4",
            str(out_pattern),
        ]
        proc = subprocess.run(cmd, capture_output=True, check=False, timeout=25)
        frames = sorted(tmp.glob("frame_*.jpg"))

        # Short clip (<2s) fallback: grab first frame immediately
        if not frames:
            first_path = tmp / "frame_01.jpg"
            cmd_short = [
                ffmpeg_bin,
                "-y",
                "-i",
                str(in_path),
                "-vf",
                "scale='min(768,iw)':-2",
                "-frames:v",
                "1",
                "-q:v",
                "4",
                str(first_path),
            ]
            subprocess.run(cmd_short, capture_output=True, check=False, timeout=15)
            frames = sorted(tmp.glob("frame_*.jpg"))

        if proc.returncode != 0 and not frames:
            logger.warning(
                "ffmpeg video keyframe extraction failed: %s",
                proc.stderr.decode("utf-8", errors="ignore")[:250],
            )
            return []

        return [f.read_bytes() for f in frames[:max_frames]]


async def extract_video_keyframes(
    video_bytes: bytes, filename: str = "clip.mp4", max_frames: int = 3
) -> list[bytes]:
    ext = Path(filename or "clip.mp4").suffix or ".mp4"
    return await asyncio.to_thread(
        _extract_video_keyframes_sync, video_bytes, ext, max_frames
    )
