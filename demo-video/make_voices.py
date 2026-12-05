"""Voice every line of the conversation demo with Kokoro (offline TTS, stock voices, not cloned).

Usage: python make_voices.py <kokoro_model_dir> <out_dir>
Needs kokoro-v1.0.int8.onnx and voices-v1.0.bin (kokoro-onnx model-files-v1.0 release) and the
backend on :8000, so Dad's lines are the vault's real spoken_script answers.
Writes <out_dir>/<id>.wav plus manifest.json with each clip's text and duration.
"""
import json, re, sys, urllib.request
from pathlib import Path
import soundfile as sf
from kokoro_onnx import Kokoro

API = "http://localhost:8000/api/v1/vaults/sg_legacy_demo/chat/stream"
CHLOE, DAD = "af_heart", "am_michael"
MEMORY = ("Chloe’s first day of Primary One. She held my hand all the way to the gate at Tanjong Katong, "
          "then ran in without looking back.")
QUESTIONS = ["Dad, tell me about your birthday at Marina Barrage.", "Remember our trip to Tokyo?",
             "What advice did you leave for my wedding day?", "Dad, I'm feeling lost lately."]

# Spoken-only respellings: captions keep the original text, the voice reads these. Found by running
# speech recognition on the clips (e.g. Singlish "hor" was coming out as an English swear word).
SAY_AS = [
    (r"\bhor\b", "haw"),
    (r"\blah\b", "la"),
    (r"\bdetour\b", "dee-tour"),
    (r"\bKatong\b", "Kah-tong"),
    (r"\bYear 2\b", "Year two"),
    (r"\(?2023-03-19\)?", ", on March nineteenth, twenty twenty-three,"),
    (r"\bshiok\b", "shee-ok"),
]

def spoken(text):
    for pat, sub in SAY_AS:
        text = re.sub(pat, sub, text, flags=re.IGNORECASE)
    return text

def reply(q):
    req = urllib.request.Request(API, data=json.dumps({"query_text": q}).encode(),
                                 headers={"content-type": "application/json"})
    body = urllib.request.urlopen(req).read().decode()
    line = body.split("event: ui_sync\ndata: ", 1)[1].split("\n", 1)[0]
    return json.loads(line)["spoken_script"]

def main():
    model_dir, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    k = Kokoro(str(model_dir / "kokoro-v1.0.int8.onnx"), str(model_dir / "voices-v1.0.bin"))
    clips = [("memory", DAD, MEMORY)]
    for i, q in enumerate(QUESTIONS, 1):
        clips += [(f"q{i}", CHLOE, q), (f"a{i}", DAD, reply(q))]
    manifest = {}
    for cid, voice, text in clips:
        audio, sr = k.create(spoken(text), voice=voice, speed=1.0, lang="en-us")
        sf.write(out / f"{cid}.wav", audio, sr)
        manifest[cid] = {"text": text, "spoken": spoken(text), "voice": voice, "duration": round(len(audio) / sr, 3)}
        print(cid, voice, manifest[cid]["duration"], "s")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
