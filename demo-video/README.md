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
