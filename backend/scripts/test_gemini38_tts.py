"""Try Gemini 3.8 Flash TTS voice replication with a voice sample + spoken consent recording.

Usage:
  GEMINI_API_KEY=... python scripts/test_gemini38_tts.py --list
  GEMINI_API_KEY=... python scripts/test_gemini38_tts.py \
      --sample voice_sample.wav --consent consent.wav [--model MODEL] [--out out_dir]

Both WAVs are converted to 24 kHz, 16-bit, mono PCM WAV (the only format the API accepts)
with ffmpeg. The consent recording must be the same person reading the consent statement.
Request shape follows google-genai types: VoiceConfig.replicated_voice_config
(mime_type, voice_sample_audio, consent_audio, voice_consent_signature).
"""
import argparse
import os
import subprocess
import sys
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

LINES = [
    "Hey Chloe... remember your 23rd birthday at Marina Barrage? We just sat on the grass sharing curry puffs.",
    "Take one deep breath with me first lah. Failing an exam doesn't mean you're failing.",
]


def to_pcm24k(src: str, dst: Path) -> bytes:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ac", "1", "-ar", "24000",
                    "-sample_fmt", "s16", str(dst)], check=True)
    return dst.read_bytes()


def save_wav(path: Path, pcm: bytes, rate: int = 24000) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="list TTS-capable models and exit")
    ap.add_argument("--sample")
    ap.add_argument("--consent")
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default="tts_test_out")
    a = ap.parse_args()

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    tts_models = [m.name for m in client.models.list() if "tts" in (m.name or "").lower()]
    if a.list or not (a.sample and a.consent):
        print("TTS models visible to this key:\n  " + "\n  ".join(tts_models or ["(none)"]))
        return

    model = a.model or next((m for m in tts_models if "3.8" in m and "flash" in m and "lite" not in m), None)
    if not model:
        sys.exit("No Gemini 3.8 Flash TTS model visible to this key; pass --model. Seen: %s" % tts_models)
    model = model.removeprefix("models/")
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    sample = to_pcm24k(a.sample, out / "sample_24k.wav")
    consent = to_pcm24k(a.consent, out / "consent_24k.wav")
    print(f"model={model} sample={len(sample)}B consent={len(consent)}B")

    signature = None
    for i, line in enumerate(LINES, 1):
        rv = types.ReplicatedVoiceConfig(mime_type="audio/wav", voice_sample_audio=sample)
        if signature:  # reuse server-issued consent signature after the first verified call
            rv.voice_consent_signature = signature
        else:
            rv.consent_audio = consent
        cfg = types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(replicated_voice_config=rv)),
        )
        t0 = time.time()
        try:
            resp = client.models.generate_content(model=model, contents=line, config=cfg)
        except Exception as e:  # surface consent / region / model errors verbatim
            sys.exit(f"Line {i} failed: {type(e).__name__}: {e}")
        part = resp.candidates[0].content.parts[0]
        pcm = part.inline_data.data
        mime = part.inline_data.mime_type
        path = out / f"line{i}.wav"
        if mime and "wav" in mime:
            path.write_bytes(pcm)
        else:  # raw L16 PCM, typically audio/L16;rate=24000
            rate = int(mime.split("rate=")[1].split(";")[0]) if mime and "rate=" in mime else 24000
            save_wav(path, pcm, rate)
        sig = getattr(resp, "voice_consent_signature", None)
        signature = signature or sig
        print(f"line{i}: {time.time() - t0:.1f}s mime={mime} -> {path}  consent_signature={'yes' if sig else 'no'}")


if __name__ == "__main__":
    main()
