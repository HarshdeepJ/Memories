# Product demo video

`build.sh` records a ~2:20 walkthrough of Memories by driving the real running app with Playwright,
then encodes `out/memories-demo.mp4` (1080p, H.264, silent).

Storyboard: title → landing (two modes) → Creator (voice-consent badge, Quick add, Voice interview,
preserved memories) → Vault, four scenes: grounded recall (Marina Barrage), boundary pivot (Tokyo),
locked wedding capsule, emotional unlock (Henderson Waves) → "Built with Gemini" → closing card.

Title cards and captions are overlays injected into the page. Caption text is the vault's real
`spoken_script`, fetched from `/chat/stream` for the same question that is typed on screen.

```bash
# backend on :8000 and frontend on :3000 first (see the root README), then:
bash demo-video/build.sh
```

## Conversation version

`bash demo-video/build.sh conversation` records `out/memories-conversation.mp4` (~2:45). It shows
the people using the product: Wei Ming dictating a memory in the Creator, then Chloe talking to the
vault, with a call-style card (speaking indicator + live transcript) for whoever is talking. The people
are simulated (the video says so on its title card). What they "say" is typed into the app's real input,
and every answer is the app's actual response.

### Voices (optional)

`bash demo-video/build.sh conversation <kokoro_dir>` adds speech with [Kokoro](https://github.com/thewh1teagle/kokoro-onnx),
an offline text-to-speech model, using its stock voices: `af_heart` for Chloe, `am_michael` for Wei Ming.
These are **not** clones of anyone's voice, and the title card says so.

```bash
pip install kokoro-onnx soundfile
mkdir -p ~/kokoro && cd ~/kokoro
curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx
curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

- `make_voices.py` voices every line. Dad's lines are fetched live from `/chat/stream`.
- `record_conversation.js` paces each on-screen transcript to its clip and logs when each clip starts.
- `mix.py` lines the clips up with the video, using a one-frame black flash as a sync marker. It also adds a
  soft background pad made from plain tones in ffmpeg (no samples, so no licensing). The pad gets quieter
  under speech and sits about 16 dB below the voices. `MUSIC=0` leaves it out; `MUSIC_GAIN` sets its level.
- `make_voices.py` has a `SAY_AS` list of spoken-only respellings. Captions keep the original text. The
  list was tuned by running speech recognition on the clips: Singlish "hor" was coming out as an English
  swear word, and "detour" as "Dieter". Run `PYTHON=<venv python>` if Kokoro lives in a virtualenv.
