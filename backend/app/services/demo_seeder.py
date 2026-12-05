import asyncio
from datetime import date, datetime, timezone
import hashlib
import io
from PIL import Image, ImageDraw

from app.schemas.memory_node import (
    MemoryNode,
    MilestoneLock,
    MindsetStream,
    MomentStream,
    PlaceStream,
)
from app.schemas.vault import (
    REQUIRED_CONSENT_SCRIPT,
    SpeakingStyleFingerprint,
    VaultProfile,
    VoiceProfile,
)
from app.services.genai_client import genai_manager
from app.services.storage_service import storage_service

DEMO_VAULT_ID = "sg_legacy_demo"


def _render_archival_scene_jpeg(
    theme: str, top_rgb: tuple[int, int, int], bottom_rgb: tuple[int, int, int], accent_rgb: tuple[int, int, int]
) -> bytes:
    """Generates a warm, stylized archival landscape photograph JPEG via Pillow."""
    w, h = 800, 600
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)

    # Vertical atmospheric sky-to-water gradient
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top_rgb[0] * (1 - t) + bottom_rgb[0] * t)
        g = int(top_rgb[1] * (1 - t) + bottom_rgb[1] * t)
        b = int(top_rgb[2] * (1 - t) + bottom_rgb[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Glowing sun / lantern orb
    if theme in ("barrage", "ecp", "bandstand"):
        cx, cy, rad = (560, 210, 68) if theme != "ecp" else (620, 240, 76)
        for step in range(4, 0, -1):
            rr = rad + step * 18
            glow = tuple(min(255, int(c * 0.85 + 35)) for c in accent_rgb)
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=glow)
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=accent_rgb)

    # Horizon silhouette & iconic Singapore architectural motifs
    horizon_y = 390
    draw.rectangle([0, horizon_y, w, h], fill=(18, 22, 30))

    if theme == "barrage":
        # Marina Bay Sands silhouette + sweeping green barrage lawn
        for tx in (210, 265, 320):
            draw.polygon([(tx, horizon_y), (tx + 10, 235), (tx + 34, 235), (tx + 42, horizon_y)], fill=(28, 33, 46))
        draw.pieslice([190, 222, 385, 250], 180, 360, fill=(36, 42, 58))
        draw.pieslice([-120, 355, 920, 680], 180, 360, fill=(32, 62, 46))
    elif theme == "laupasat":
        # Octagonal Victorian cast-iron roof & warm street satay lanterns
        draw.polygon([(180, horizon_y), (400, 230), (620, horizon_y)], fill=(38, 28, 26))
        draw.polygon([(365, 230), (400, 155), (435, 230)], fill=(54, 38, 32))
        for lx in range(120, 700, 75):
            draw.ellipse([lx - 10, 315, lx + 10, 335], fill=(245, 182, 72))
    elif theme == "ecp":
        # Shimmering sea reflections & coastal casuarina/palm silhouettes
        for sy in range(horizon_y + 12, h - 20, 18):
            span = max(25, 130 - (sy - horizon_y) // 2)
            draw.line([(620 - span, sy), (620 + span, sy)], fill=accent_rgb, width=3)
        for px in (140, 230):
            draw.line([(px, h), (px + 28, 220)], fill=(15, 19, 25), width=8)
            for dx, dy in [(-55, -15), (55, -10), (-45, 25), (50, 22)]:
                draw.line([(px + 28, 220), (px + 28 + dx, 220 + dy)], fill=(15, 19, 25), width=4)
    elif theme == "bandstand":
        # White Gazebo Bandstand nestled in lush Botanic Gardens foliage
        draw.ellipse([-60, 340, 860, 660], fill=(24, 52, 38))
        draw.pieslice([300, 235, 500, 335], 180, 360, fill=(238, 232, 218))
        for col_x in (325, 362, 400, 438, 475):
            draw.rectangle([col_x - 4, 285, col_x + 4, 385], fill=(235, 228, 212))
        draw.rectangle([295, 385, 505, 402], fill=(224, 216, 198))
    else:
        # Henderson Waves undulating timber ribs across Southern Ridges canopy
        for rx in range(60, 760, 36):
            wave_h = int(38 * (1.0 + __import__("math").sin(rx / 95.0)))
            draw.arc([rx - 30, 300 - wave_h, rx + 50, 420], 180, 360, fill=accent_rgb, width=5)

    # Subtle warm archival vignette border
    draw.rectangle([14, 14, w - 15, h - 15], outline=(255, 240, 210), width=2)

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=88)
    return out.getvalue()


async def seed_singapore_demo_vault(repository) -> VaultProfile:
    """
    Seeds `sg_legacy_demo` with 5 rich Singapore memories covering:
      1. Marina Barrage (23rd Birthday Flypast — Unlocked)
      2. Lau Pa Sat (Midnight Satay Supper — Unlocked)
      3. East Coast Park (Sunrise Cycling — HARD_AGE=21, unlocked at default age 22, locks at age <21)
      4. Botanic Gardens Bandstand (Wedding Day Advice — HARD_MANUAL Locked Capsule)
      5. Henderson Waves (Rainy Evening Encouragement — SOFT_INTENT='feeling_lost' Locked Capsule)
    """
    consent_hash = hashlib.sha256(REQUIRED_CONSENT_SCRIPT.encode("utf-8")).hexdigest()
    vault = VaultProfile(
        vault_id=DEMO_VAULT_ID,
        creator_name="Dad (Wei Ming)",
        recipient_name="Chloe",
        recipient_dob=date(2004, 6, 15),  # Age 22 by default -> slider 16..35 crosses Age 21!
        voice_profile=VoiceProfile(
            status="CONSENT_LOCKED",
            consent_script_version="google_v1_2026",
            source_audio_uri=f"local://{DEMO_VAULT_ID}/voice/demo_source_24khz.wav",
            consent_audio_uri=f"local://{DEMO_VAULT_ID}/voice/demo_consent_24khz.wav",
            consent_audio_sha256=consent_hash,
            consent_transcript=REQUIRED_CONSENT_SCRIPT,
            primary_provider="gemini_preview",
            synth_id_watermarked=True,
            enrolled_at=datetime(2026, 8, 9, 10, 30, tzinfo=timezone.utc),
        ),
        speaking_style=SpeakingStyleFingerprint(
            pace_wpm=142,
            cadence_pattern=(
                "Warm, unhurried Singaporean fatherly cadence; uses brief '...' pauses before earnest truths and gentle Singlish particles."
            ),
            lexical_quirks=[
                "honestly...",
                "lah",
                "hor",
                "actually right",
                "shiok",
                "slowly lah",
            ],
            forbidden_ai_isms=[
                "delve",
                "tapestry",
                "testament",
                "fondly recall",
                "moreover",
                "in conclusion",
            ],
            verbatim_few_shot_samples=[
                "Honestly... my 23rd birthday lah? Me and Mom just sat on the grass at Marina Barrage eating curry puffs — watching the flypast roar over the skyline.",
                "Actually right... whole Boon Tat Street smelled like charcoal satay smoke lah, and we laughed until midnight.",
                "Don't panic when one exam or one season goes sideways hor — life in Singapore moves fast, you're allowed to catch your breath.",
            ],
        ),
    )
    await repository.save_vault(vault)
    if hasattr(repository, "clear_vault_memories"):
        await repository.clear_vault_memories(DEMO_VAULT_ID)

    scenes = [
        ("barrage", (44, 34, 78), (226, 122, 68), (248, 194, 92)),
        ("laupasat", (22, 26, 44), (92, 52, 34), (242, 168, 62)),
        ("ecp", (32, 58, 92), (235, 156, 88), (252, 210, 118)),
        ("bandstand", (38, 68, 62), (168, 192, 152), (248, 232, 184)),
        ("henderson", (26, 38, 54), (72, 94, 108), (218, 162, 78)),
    ]

    rendered_bytes = await asyncio.gather(
        *[
            asyncio.to_thread(_render_archival_scene_jpeg, name, top, bot, acc)
            for name, top, bot, acc in scenes
        ]
    )
    photo_uris = await asyncio.gather(
        *[
            storage_service.upload_bytes(
                DEMO_VAULT_ID, "photos", f"seed_{scenes[i][0]}.jpg", rendered_bytes[i], "image/jpeg"
            )
            for i in range(len(scenes))
        ]
    )

    raw_memories = [
        {
            "memory_id": "mem_01_barrage",
            "created_at": datetime(2026, 8, 9, 11, 0, tzinfo=timezone.utc),
            "decade": "2010s",
            "place": PlaceStream(
                place_id="ChIJk3v6gqkZ2jER6g7nQpS9vP0",
                name="Marina Barrage",
                formatted_address="8 Marina Gardens Dr, Singapore 018951",
                lat=1.2805,
                lng=103.8707,
                spatial_significance="Sitting on the rooftop grass watching the National Day sunset & RSAF flypast.",
            ),
            "moment": MomentStream(
                photo_uri=photo_uris[0],
                title="23rd Birthday Flypast at Marina Barrage",
                captured_date="2019-08-09",
                companions=["Mom", "Ah Ma"],
            ),
            "mindset": MindsetStream(
                verbatim_transcript=(
                    "Honestly... my 23rd birthday lah? Me and Mom just sat on the grass at Marina Barrage "
                    "sharing warm curry puffs — watching the National Day flypast roar right over the city skyline. "
                    "I barely had savings in my bank account then hor, but the sea breeze was so shiok and Ah Ma couldn't stop smiling. "
                    "That evening taught me you never need expensive plans to feel rich."
                ),
                core_life_lesson="Presence with the people who love you beats expensive plans every single time.",
                core_values=["gratitude", "simplicity", "family"],
            ),
            "lock": MilestoneLock(lock_type="NONE"),
        },
        {
            "memory_id": "mem_02_laupasat",
            "created_at": datetime(2026, 8, 10, 14, 0, tzinfo=timezone.utc),
            "decade": "2020s",
            "place": PlaceStream(
                place_id="ChIJcck14BMZ2jERb2h5P1N8vL4",
                name="Lau Pa Sat (Boon Tat Street)",
                formatted_address="18 Raffles Quay, Singapore 048582",
                lat=1.2807,
                lng=103.8505,
                spatial_significance="Late-night satay street celebration under the Victorian cast-iron clocktower.",
            ),
            "moment": MomentStream(
                photo_uri=photo_uris[1],
                title="Midnight Satay Supper on Boon Tat Street",
                captured_date="2021-11-14",
                companions=["Uncle Marcus", "Wei Jie"],
            ),
            "mindset": MindsetStream(
                verbatim_transcript=(
                    "Actually right... the night our tiny team finally launched our first project, we walked straight "
                    "to Lau Pa Sat at midnight — whole Boon Tat Street full of charcoal satay smoke lah! "
                    "Thirty sticks of mutton and prawn satay on plastic stools, shirts smelling like smoky peanut sauce "
                    "all the way home... celebrate the small wins with people in the trenches with you."
                ),
                core_life_lesson="Celebrate hard-earned milestones over simple hawker suppers with the friends who stood by you.",
                core_values=["camaraderie", "joy", "humility"],
            ),
            "lock": MilestoneLock(lock_type="NONE"),
        },
        {
            "memory_id": "mem_03_ecp",
            "created_at": datetime(2026, 8, 11, 8, 15, tzinfo=timezone.utc),
            "decade": "2020s",
            "place": PlaceStream(
                place_id="ChIJfe1qY2gY2jERu4h0K1W6nB8",
                name="East Coast Park",
                formatted_address="E Coast Park Service Rd, Singapore 449876",
                lat=1.3008,
                lng=103.9122,
                spatial_significance="6 AM coastal cycling path watching cargo ships glow under sunrise.",
            ),
            "moment": MomentStream(
                photo_uri=photo_uris[2],
                title="Sunrise Cycling Along East Coast Park",
                captured_date="2023-03-19",
                companions=["Mom"],
            ),
            "mindset": MindsetStream(
                verbatim_transcript=(
                    "Every time my head got too noisy in my twenties, I rented a bicycle at East Coast Park before 6:30 AM... "
                    "pedaling past the ships anchored off the shore while the sky turned gold lah. "
                    "Now that you've stepped into adulthood past twenty-one hor — protect your quiet mornings before the world asks things from you."
                ),
                core_life_lesson="Guard quiet sunrise rituals by the water to clear your mind as an adult.",
                core_values=["clarity", "balance", "stewardship"],
            ),
            "lock": MilestoneLock(
                lock_type="HARD_AGE",
                unlock_age=21,
                milestone_label="Open on your 21st Birthday",
                topic_hint="sunrise cycling east coast adulthood",
            ),
        },
        {
            "memory_id": "mem_04_wedding_capsule",
            "created_at": datetime(2026, 8, 12, 16, 30, tzinfo=timezone.utc),
            "decade": "2020s",
            "place": PlaceStream(
                place_id="ChIJvU9_k2ga2jERg1v8T3F7rM2",
                name="Singapore Botanic Gardens (The Bandstand)",
                formatted_address="1 Cluny Rd, Singapore 259569",
                lat=1.3138,
                lng=103.8159,
                spatial_significance="Where Mom and I practiced our wedding vows under the white gazebo after the rain.",
            ),
            "moment": MomentStream(
                photo_uri=photo_uris[3],
                title="Rain-Kissed Vows at the Botanic Gardens Bandstand",
                captured_date="2024-02-18",
                companions=["Mom"],
            ),
            "mindset": MindsetStream(
                verbatim_transcript=(
                    "Chloe ah... if you're hearing this, today is your wedding day! Honestly my eyes confirm tear up thinking about it lah. "
                    "Back at the Botanic Gardens Bandstand, it poured right before Mom and I took our photos — shoes soaked, hair messy — "
                    "and we just laughed under one umbrella. Marriage isn't the perfect banquet hor... it's choosing to be on the same team when it rains."
                ),
                core_life_lesson="A great marriage isn't a flawless wedding day — it's laughing under the same umbrella when plans get rained out.",
                core_values=["commitment", "grace", "partnership"],
            ),
            "lock": MilestoneLock(
                lock_type="HARD_MANUAL",
                milestone_label="Open on your Wedding Day",
                topic_hint="wedding day marriage vows advice",
                is_manually_unlocked=False,
            ),
        },
        {
            "memory_id": "mem_05_feeling_lost",
            "created_at": datetime(2026, 8, 13, 21, 0, tzinfo=timezone.utc),
            "decade": "2010s",
            "place": PlaceStream(
                place_id="ChIJL5v3sHUb2jERx7c9D1M6qJ2",
                name="Henderson Waves (Southern Ridges)",
                formatted_address="Henderson Rd, Singapore 159557",
                lat=1.2760,
                lng=103.8154,
                spatial_significance="Walking high above the forest canopy the night I failed my university finals.",
            ),
            "moment": MomentStream(
                photo_uri=photo_uris[4],
                title="The Night I Failed Finals — Henderson Waves",
                captured_date="2017-12-04",
                companions=["Solo Reflection"],
            ),
            "mindset": MindsetStream(
                verbatim_transcript=(
                    "Hey... take one deep breath with me first lah. You think I always had it figured out? "
                    "In Year 2 uni I failed two papers flat and felt completely lost — walked up Henderson Waves alone in the warm night air thinking my future was over. "
                    "Actually right, that detour pushed me toward the work I truly loved! Failing an exam doesn't mean you're failing at life hor — go drink warm milo, sleep tonight, we go again tomorrow."
                ),
                core_life_lesson="Failing an exam or losing your bearings is a detour, never a verdict on your worth.",
                core_values=["resilience", "self-compassion", "courage"],
            ),
            "lock": MilestoneLock(
                lock_type="SOFT_INTENT",
                milestone_label="When You Feel Completely Lost",
                soft_intent_tag="feeling_lost",
                topic_hint="failing exams feeling completely lost encouragement",
                is_manually_unlocked=False,
            ),
        },
    ]

    for item in raw_memories:
        place: PlaceStream = item["place"]
        moment: MomentStream = item["moment"]
        mindset: MindsetStream = item["mindset"]
        lock: MilestoneLock = item["lock"]
        companions_str = ", ".join(moment.companions) if moment.companions else "Solo"
        milestone_part = f" | Milestone: {lock.milestone_label}" if lock.milestone_label else ""
        summary = (
            f"[Date: {moment.captured_date} | Era: {item['decade']} | Place: {place.name} | With: {companions_str}{milestone_part}] "
            f"Title: {moment.title}. Reflection: {mindset.verbatim_transcript}. Lesson: {mindset.core_life_lesson}"
        )
        emb = await genai_manager.embed_text(summary)

        meta_emb: list[float] = []
        if lock.lock_type != "NONE":
            meta_text = f"{lock.milestone_label or ''} {lock.topic_hint or ''} {lock.soft_intent_tag or ''}".strip()
            meta_emb = await genai_manager.embed_text(meta_text)

        node = MemoryNode(
            memory_id=item["memory_id"],
            vault_id=DEMO_VAULT_ID,
            created_at=item["created_at"],
            chronological_decade=item["decade"],
            place=place,
            moment=moment,
            mindset=mindset,
            milestone_lock=lock,
            embedding_summary=summary,
            embedding=emb,
        )
        await repository.save_memory(node, locked_metadata_embedding=meta_emb)

    return vault
