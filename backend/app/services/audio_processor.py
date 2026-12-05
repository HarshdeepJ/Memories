import asyncio
import hashlib
import io
import logging
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import wave

logger = logging.getLogger(__name__)

TARGET_SAMPLE_RATE = 24000
TARGET_CHANNELS = 1
TARGET_SAMPLE_WIDTH = 2  # 16-bit signed PCM


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wrap_pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = TARGET_SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(TARGET_CHANNELS)
        wf.setsampwidth(TARGET_SAMPLE_WIDTH)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _transcode_via_ffmpeg_sync(raw_bytes: bytes, input_ext: str = ".webm") -> bytes:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not found in PATH")

    suffix = input_ext if input_ext.startswith(".") else f".{input_ext}"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        in_file = tmp_path / f"input{suffix}"
        out_file = tmp_path / "sanitized_24khz.wav"
        in_file.write_bytes(raw_bytes)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(in_file),
            "-vn",
            "-ac",
            str(TARGET_CHANNELS),
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-sample_fmt",
            "s16",
            "-acodec",
            "pcm_s16le",
            str(out_file),
        ]
        proc = subprocess.run(cmd, capture_output=True, check=False, timeout=30)
        if proc.returncode != 0 or not out_file.exists():
            stderr_msg = proc.stderr.decode("utf-8", errors="ignore")[:400]
            raise ValueError(f"Audio sanitization via ffmpeg failed: {stderr_msg}")
        return out_file.read_bytes()


def _fallback_wav_normalize_sync(raw_bytes: bytes) -> bytes:
    """Pure-Python fallback if input is already uncompressed WAV and ffmpeg is unavailable."""
    with wave.open(io.BytesIO(raw_bytes), "rb") as rf:
        frames = rf.readframes(rf.getnframes())
        nch = rf.getnchannels()
        sw = rf.getsampwidth()
        sr = rf.getframerate()

    if nch == TARGET_CHANNELS and sw == TARGET_SAMPLE_WIDTH and sr == TARGET_SAMPLE_RATE:
        return wrap_pcm16_to_wav(frames, TARGET_SAMPLE_RATE)

    # Basic mono fold + resample for standard 16-bit WAV inputs
    if sw == 2:
        count = len(frames) // 2
        samples = list(struct.unpack(f"<{count}h", frames[: count * 2]))
        if nch > 1:
            samples = [samples[i] for i in range(0, len(samples), nch)]
        if sr != TARGET_SAMPLE_RATE and len(samples) > 1:
            ratio = sr / TARGET_SAMPLE_RATE
            out_len = max(1, int(len(samples) / ratio))
            samples = [samples[min(len(samples) - 1, int(i * ratio))] for i in range(out_len)]
        pcm = struct.pack(f"<{len(samples)}h", *samples)
        return wrap_pcm16_to_wav(pcm, TARGET_SAMPLE_RATE)

    raise ValueError("Unsupported non-16bit WAV without ffmpeg installed.")


async def sanitize_to_24khz_mono_wav(
    raw_bytes: bytes, filename: str = "recording.webm"
) -> tuple[bytes, str]:
    """
    Transcodes any browser/mobile audio blob (WebM/Opus, MP3, M4A, WAV) into
    strict 24 kHz, 16-bit, mono LINEAR16 PCM WAV and returns (wav_bytes, sha256_hex).
    """
    if not raw_bytes:
        raise ValueError("Empty audio upload cannot be sanitized.")

    ext = Path(filename or "audio.webm").suffix or ".webm"
    try:
        wav_bytes = await asyncio.to_thread(_transcode_via_ffmpeg_sync, raw_bytes, ext)
    except Exception as exc:
        logger.warning("ffmpeg transcode fallback triggered (%s)", exc)
        wav_bytes = await asyncio.to_thread(_fallback_wav_normalize_sync, raw_bytes)

    digest = compute_sha256(wav_bytes)
    return wav_bytes, digest


def synthesize_warm_offline_speech_envelope_wav(
    text_segment: str, sample_rate: int = TARGET_SAMPLE_RATE
) -> bytes:
    """
    Zero-key local development audio fallback: synthesizes a gentle, warm syllable-cadenced
    acoustic waveform scaled to the spoken words so Web Audio playback + WaveformVoiceOrb
    visualize realistic speech prosody envelopes before cloud TTS keys are attached.
    """
    import numpy as np

    words = [w for w in text_segment.strip().split() if w]
    duration_s = max(0.85, min(4.2, len(words) * 0.22))
    total_samples = int(sample_rate * duration_s)
    t = np.linspace(0.0, duration_s, total_samples, endpoint=False, dtype=np.float32)

    # Warm human-register fundamental + soft harmonics with syllable amplitude modulation
    syllable_rate = max(2.5, min(5.0, len(words) / duration_s * 1.35))
    envelope = (0.45 + 0.55 * np.maximum(0.0, np.sin(2.0 * np.pi * syllable_rate * t))) * np.exp(
        -0.18 * t
    )
    # Soft fade-in and fade-out to ensure zero-click gapless playback across chunks
    fade = min(int(0.03 * sample_rate), total_samples // 4)
    if fade > 0:
        envelope[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        envelope[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)

    f0 = 165.0 + 12.0 * np.sin(2.0 * np.pi * 0.9 * t)
    phase = 2.0 * np.pi * np.cumsum(f0) / sample_rate
    signal = (
        0.60 * np.sin(phase)
        + 0.25 * np.sin(2.0 * phase)
        + 0.10 * np.sin(3.0 * phase)
    ) * envelope * 0.22

    pcm_int16 = np.clip(signal * 32767.0, -32768, 32767).astype("<i2")
    return wrap_pcm16_to_wav(pcm_int16.tobytes(), sample_rate=sample_rate)
