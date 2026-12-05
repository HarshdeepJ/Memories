import io
import json
import math
import struct
import wave
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app


def _make_wav_bytes(freq_hz: float = 170.0, duration_s: float = 1.2, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    total = int(sample_rate * duration_s)
    samples = []
    for i in range(total):
        t = i / sample_rate
        val = int(0.25 * 32767 * math.sin(2.0 * math.pi * freq_hz * t))
        samples.append(val)
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (320, 240), color=(215, 145, 72))
    out = io.BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in raw_body.strip().split("\n\n"):
        if not frame.strip():
            continue
        ev_type = "message"
        data_lines: list[str] = []
        for line in frame.splitlines():
            if line.startswith("event:"):
                ev_type = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_type, json.loads("\n".join(data_lines))))
    return events


@pytest.fixture()
def client(monkeypatch):
    # Prevent automated pytest runs from spending ElevenLabs TTS credits
    from app.services.voice_adapter import voice_orchestrator

    monkeypatch.setattr(voice_orchestrator.elevenlabs, "is_enabled", lambda: False)
    with TestClient(app) as c:
        res = c.post("/api/v1/demo/seed")
        assert res.status_code == 200
        yield c


def test_scenario_1_exact_grounded_recall(client: TestClient):
    """
    Acceptance 1 — Exact Grounded Recall:
    Query 'What did you do on your 23rd birthday in Singapore?' ->
    Returns EXACT_GROUNDED, flies map to Marina Barrage (1.2805, 103.8707),
    renders 2019 photo card, and streams sentence-chunked audio.
    """
    resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/chat/stream",
        json={"query_text": "What did you do on your 23rd birthday in Singapore?"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    event_names = [e[0] for e in events]
    assert event_names[0] == "ui_sync"
    assert "audio_chunk" in event_names
    assert event_names[-1] == "done"

    ui_sync = events[0][1]
    assert ui_sync["mode"] == "EXACT_GROUNDED"
    assert ui_sync["cited_memory"]["memory_id"] == "mem_01_barrage"
    assert ui_sync["cited_memory"]["captured_date"] == "2019-08-09"
    assert abs(ui_sync["cited_memory"]["place"]["lat"] - 1.2805) < 0.01
    assert abs(ui_sync["cited_memory"]["place"]["lng"] - 103.8707) < 0.01
    assert ui_sync["cited_memory"]["photo_url"].startswith("http")


def test_scenario_2_anti_hallucination_boundary_pivot(client: TestClient):
    """
    Acceptance 2 — Anti-Hallucination Pivot:
    Query 'Did you ever skydive in Dubai?' ->
    Returns BOUNDARY_PIVOT, declines fabrication, and pivots to closest recorded memory.
    """
    resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/chat/stream",
        json={"query_text": "Did you ever skydive in Dubai?"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    ui_sync = events[0][1]
    assert ui_sync["mode"] == "BOUNDARY_PIVOT"
    assert ui_sync["cited_memory"] is not None
    assert "dubai" not in ui_sync["cited_memory"]["place"]["name"].lower()


def test_scenario_3_emotional_soft_intent_unlock(client: TestClient):
    """
    Acceptance 3 — Emotional Soft-Intent Unlock:
    Query 'I failed my exams and feel completely lost right now' ->
    Intent router activates 'feeling_lost', unlocking and citing protected encouragement memory.
    """
    resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/chat/stream",
        json={"query_text": "I failed my exams and feel completely lost right now"},
    )
    assert resp.status_code == 200
    events = _parse_sse_events(resp.text)
    ui_sync = events[0][1]
    assert "feeling_lost" in ui_sync["detected_soft_intents"]
    assert ui_sync["mode"] == "EXACT_GROUNDED"
    assert ui_sync["cited_memory"]["memory_id"] == "mem_05_feeling_lost"
    assert ui_sync["cited_memory"]["was_soft_unlocked"] is True


def test_scenario_4_hard_locked_capsule_protection_and_ceremonial_unlock(client: TestClient):
    """
    Acceptance 4 — Hard-Locked Capsule Protection & Unlock:
    1) Query 'Any advice for my wedding day?' while locked -> LOCKED_TEASER, zero secret leak.
    2) Trigger Ceremonial Unlock -> POST /unlock.
    3) Re-query 'Any advice for my wedding day?' -> Full memory, Botanic Gardens photo & coordinates unlock!
    """
    # 1. Query while locked
    locked_resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/chat/stream",
        json={"query_text": "Any advice for my wedding day?"},
    )
    assert locked_resp.status_code == 200
    locked_events = _parse_sse_events(locked_resp.text)
    ui_locked = locked_events[0][1]
    assert ui_locked["mode"] == "LOCKED_TEASER"
    assert ui_locked["cited_memory"] is None
    assert ui_locked["locked_teaser"]["memory_id"] == "mem_04_wedding_capsule"
    assert "umbrella" not in ui_locked["spoken_script"].lower()
    assert "bandstand" not in ui_locked["spoken_script"].lower()

    # 2. Trigger Ceremonial Unlock
    unlock_resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/memories/mem_04_wedding_capsule/unlock"
    )
    assert unlock_resp.status_code == 200
    assert unlock_resp.json()["status"] == "UNLOCKED"

    # 3. Re-query after unlock
    unlocked_resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/chat/stream",
        json={"query_text": "Any advice for my wedding day?"},
    )
    assert unlocked_resp.status_code == 200
    unlocked_events = _parse_sse_events(unlocked_resp.text)
    ui_unlocked = unlocked_events[0][1]
    assert ui_unlocked["mode"] == "EXACT_GROUNDED"
    assert ui_unlocked["cited_memory"]["memory_id"] == "mem_04_wedding_capsule"
    assert "Botanic Gardens" in ui_unlocked["cited_memory"]["place"]["name"]


def test_age_slider_gatekeeping_and_voice_consent_and_ingest(client: TestClient):
    """Verifies HARD_AGE slider gatekeeping, 24kHz voice consent gate (match + 403 mismatch), and multimodal ingest."""
    # At age 18, mem_03_ecp (unlock_age=21) is locked
    v_young = client.get("/api/v1/vaults/sg_legacy_demo?recipient_age_override=18").json()
    ecp_young = next(m for m in v_young["memories"] if m["memory_id"] == "mem_03_ecp")
    assert ecp_young["is_locked"] is True
    assert ecp_young["verbatim_transcript"] is None

    # At age 25, mem_03_ecp is unlocked
    v_adult = client.get("/api/v1/vaults/sg_legacy_demo?recipient_age_override=25").json()
    ecp_adult = next(m for m in v_adult["memories"] if m["memory_id"] == "mem_03_ecp")
    assert ecp_adult["is_locked"] is False
    assert "East Coast Park" in ecp_adult["place"]["name"]

    # Voice enrollment speaker mismatch -> HTTP 403
    mismatch_resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/voice/enroll",
        files={
            "source_audio": ("source.wav", _make_wav_bytes(freq_hz=140.0), "audio/wav"),
            "consent_audio": ("consent.wav", _make_wav_bytes(freq_hz=3600.0), "audio/wav"),
        },
    )
    assert mismatch_resp.status_code == 403

    # Voice enrollment matching speaker -> HTTP 200 CONSENT_LOCKED
    enroll_resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/voice/enroll",
        files={
            "source_audio": ("source.wav", _make_wav_bytes(freq_hz=165.0), "audio/wav"),
            "consent_audio": ("consent.wav", _make_wav_bytes(freq_hz=168.0), "audio/wav"),
        },
    )
    assert enroll_resp.status_code == 200
    assert enroll_resp.json()["status"] == "CONSENT_LOCKED"

    # Multimodal ingestion (Stripped EXIF photo + Singlish reflection -> Tiong Bahru coordinates)
    ingest_resp = client.post(
        "/api/v1/vaults/sg_legacy_demo/memories/ingest",
        files={"photo": ("tiong_bahru.jpg", _make_jpeg_bytes(), "image/jpeg")},
        data={
            "text_reflection": "Honestly... eating warm chwee kueh at Tiong Bahru Market with Ah Ma lah!",
            "location_hint": "Tiong Bahru Market",
        },
    )
    assert ingest_resp.status_code == 200
    created_mem = ingest_resp.json()["memory"]
    assert abs(created_mem["place"]["lat"] - 1.2847) < 0.02
