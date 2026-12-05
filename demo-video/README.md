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
and every answer is the app's actual response. The video is silent.
