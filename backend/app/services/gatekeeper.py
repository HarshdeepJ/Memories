import asyncio
from datetime import date
import re

from app.schemas.memory_node import LockedCapsuleMetadata, MemoryNode

SUPPORTED_SOFT_INTENTS = [
    "feeling_lost",
    "graduating",
    "heartbreak",
    "career_doubt",
    "parenting",
]

_SOFT_INTENT_LEXICON: dict[str, list[str]] = {
    "feeling_lost": [
        "feel lost",
        "completely lost",
        "feeling lost",
        "so lost",
        "failed my exam",
        "failed my exams",
        "failed",
        "failing",
        "don't know what to do",
        "directionless",
        "overwhelmed",
        "falling behind",
        "hopeless",
        "give up",
        "giving up",
    ],
    "graduating": [
        "graduating",
        "graduation",
        "just graduated",
        "convocation",
        "finishing uni",
        "finishing school",
        "first real job",
    ],
    "heartbreak": [
        "heartbreak",
        "heartbroken",
        "broke up",
        "breakup",
        "broken heart",
        "relationship ended",
    ],
    "career_doubt": [
        "career doubt",
        "wrong career",
        "hate my job",
        "quit my job",
        "burnout",
        "burned out",
        "imposter syndrome",
    ],
    "parenting": [
        "having a baby",
        "becoming a parent",
        "newborn",
        "raising kids",
        "first child",
        "parenting",
    ],
}


def compute_recipient_age(
    recipient_dob: date,
    recipient_age_override: int | None = None,
    reference_date: date | None = None,
) -> int:
    if recipient_age_override is not None:
        return max(0, min(120, recipient_age_override))
    today = reference_date or date.today()
    years = today.year - recipient_dob.year
    if (today.month, today.day) < (recipient_dob.month, recipient_dob.day):
        years -= 1
    return max(0, years)


def detect_soft_intents(query_text: str) -> list[str]:
    """
    Deterministic emotional/situational intent router matching SOFT_INTENT locks:
    ['feeling_lost', 'graduating', 'heartbreak', 'career_doubt', 'parenting'].
    """
    q = re.sub(r"\s+", " ", (query_text or "").lower()).strip()
    detected: list[str] = []
    for tag, triggers in _SOFT_INTENT_LEXICON.items():
        if any(phrase in q for phrase in triggers):
            detected.append(tag)
    return detected


async def run_gatekeeper_dual_retrieval(
    repository,
    vault_id: str,
    query_embedding: list[float],
    recipient_age: int,
    detected_soft_intents: list[str],
    top_k: int = 3,
) -> tuple[list[tuple[MemoryNode, float]], list[tuple[LockedCapsuleMetadata, float]]]:
    """
    Stage 2 Concurrent Dual Retrieval:
      - Query A: Top-K unlocked MemoryNodes + cosine_distance
      - Query B: Locked capsule metadata headers ONLY (never loads secret transcripts or photo URIs)
    """
    unlocked_results, locked_metadata_results = await asyncio.gather(
        repository.search_unlocked_memories(
            vault_id=vault_id,
            query_embedding=query_embedding,
            recipient_age=recipient_age,
            detected_soft_intents=detected_soft_intents,
            top_k=top_k,
        ),
        repository.search_locked_capsule_metadata(
            vault_id=vault_id,
            query_embedding=query_embedding,
            recipient_age=recipient_age,
            detected_soft_intents=detected_soft_intents,
        ),
    )
    return unlocked_results, locked_metadata_results
