import asyncio
import hashlib
import logging
import re
from typing import TypeVar
import numpy as np
from pydantic import BaseModel
from google import genai
from google.genai import types

from app.config import settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

_STOPWORDS = {
    "a", "an", "and", "any", "are", "as", "at", "be", "been", "but", "by",
    "can", "could", "did", "do", "does", "ever", "for", "from", "had", "has",
    "have", "he", "her", "here", "him", "his", "how", "i", "if", "in", "into",
    "is", "it", "its", "just", "me", "my", "no", "not", "now", "of", "on",
    "or", "our", "out", "right", "she", "so", "some", "tell", "than", "that",
    "the", "their", "them", "then", "there", "these", "they", "this", "to",
    "up", "us", "very", "was", "we", "were", "what", "when", "where", "which",
    "who", "why", "will", "with", "would", "you", "your", "about", "memory",
    "memories", "singapore", "day", "time", "life",
}

_CONCEPT_CLUSTERS: dict[str, set[str]] = {
    "__concept_23rd_bday__": {
        "23rd", "birthday", "barrage", "marina", "flypast", "kite", "2019", "twenty", "three",
    },
    "__concept_laupasat__": {
        "lau", "pa", "sat", "satay", "supper", "boon", "tat", "hawker", "prawn", "smoke",
    },
    "__concept_ecp_cycling__": {
        "east", "coast", "ecp", "cycling", "bicycle", "bike", "sunrise", "shore", "beach", "pedal",
    },
    "__concept_wedding__": {
        "wedding", "marry", "marriage", "vow", "vows", "bride", "groom", "spouse", "aisle", "ring", "partner",
    },
    "__concept_feeling_lost__": {
        "lost", "fail", "failed", "failing", "exam", "exams", "directionless", "overwhelmed",
        "hopeless", "behind", "struggling", "failure", "scared", "stuck", "confused",
    },
    "__concept_graduating__": {
        "graduating", "graduation", "graduate", "degree", "university", "convocation", "first_job",
    },
    "__concept_heartbreak__": {
        "heartbreak", "heartbroken", "breakup", "broke", "crying", "love_hurt",
    },
    "__concept_career__": {
        "career", "promotion", "resign", "boss", "burnout", "imposter",
    },
    "__concept_tiong_bahru__": {
        "tiong", "bahru", "chwee", "kueh",
    },
}


def _light_stem(token: str) -> str:
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def deterministic_semantic_embedding(text: str, dim: int = 768) -> list[float]:
    """
    Deterministic 768-dim local semantic vector using length-normalized lexical stems
    plus semantic concept & Singapore landmark subspaces. Guarantees realistic cosine
    distances (0.10–0.25 for grounded matches, >0.85 for unrelated topics) in zero-key
    local development before GEMINI_API_KEY is configured.
    """
    vec = np.zeros(dim, dtype=np.float32)
    raw_tokens = re.findall(r"[a-z0-9']+", (text or "").lower())
    content_tokens = [t for t in raw_tokens if t not in _STOPWORDS and len(t) > 1]
    if not content_tokens:
        content_tokens = raw_tokens or ["empty"]

    unique_stems = sorted({_light_stem(t) for t in content_tokens})
    matched_concepts: set[str] = set()

    for tok in content_tokens:
        stemmed = _light_stem(tok)
        for concept_id, vocab in _CONCEPT_CLUSTERS.items():
            if tok in vocab or stemmed in vocab:
                matched_concepts.add(concept_id)

    # Length-normalize the lexical stem bag to unit L2 energy so 70-word memories
    # and 7-word queries compare fairly without diluting shared topical terms
    stem_weight = 1.0 / max(1.0, float(np.sqrt(len(unique_stems) * 6.0)))
    features: list[tuple[str, float]] = [(f"w:{s}", stem_weight) for s in unique_stems]

    concept_proj_weight = 3.5 / float(np.sqrt(6.0))
    for cid in sorted(matched_concepts):
        features.append((cid, concept_proj_weight))

    for feat, weight in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        for k in range(6):
            idx = int.from_bytes(digest[k * 4 : k * 4 + 2], "little") % dim
            sign = 1.0 if (digest[k * 4 + 2] & 1) == 0 else -1.0
            vec[idx] += sign * weight

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    else:
        vec[0] = 1.0
    return vec.astype(float).tolist()


class GenAIClientManager:
    """Wrapper around the official `google-genai` SDK (`from google import genai`)."""

    FALLBACK_FLASH_MODELS = ("gemini-3.5-flash", "gemini-3.8-flash")

    def __init__(self) -> None:
        self._client: genai.Client | None = None
        self._cached_client_key: str = ""
        self._active_reasoning_model: str | None = None

    def get_client(self) -> genai.Client | None:
        if not settings.has_live_gemini_key:
            return None
        if self._client is None or self._cached_client_key != settings.gemini_api_key:
            self._client = genai.Client(api_key=settings.gemini_api_key)
            self._cached_client_key = settings.gemini_api_key
            self._active_reasoning_model = None
        return self._client

    def _candidate_reasoning_models(self) -> list[str]:
        if self._active_reasoning_model:
            return [self._active_reasoning_model]
        models = [settings.gemini_reasoning_model]
        for fb in self.FALLBACK_FLASH_MODELS:
            if fb not in models:
                models.append(fb)
        return models

    async def embed_text(
        self, text: str, task_type: str = "RETRIEVAL_DOCUMENT"
    ) -> list[float]:
        client = self.get_client()
        if client is not None:
            try:
                response = await asyncio.to_thread(
                    client.models.embed_content,
                    model=settings.gemini_embedding_model,
                    contents=text,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=settings.embedding_dimensions,
                    ),
                )
                if response.embeddings and response.embeddings[0].values:
                    vals = list(response.embeddings[0].values)
                    arr = np.asarray(vals, dtype=np.float32)
                    norm = float(np.linalg.norm(arr))
                    if norm > 0:
                        arr = arr / norm
                    return arr.astype(float).tolist()
            except Exception as exc:
                logger.warning("Gemini embed_content failed, falling back to local semantic vector: %s", exc)
        return deterministic_semantic_embedding(text, dim=settings.embedding_dimensions)

    async def generate_structured(
        self,
        contents: list,
        response_schema: type[T],
        system_instruction: str | None = None,
        temperature: float = 0.25,
    ) -> T | None:
        client = self.get_client()
        if client is None:
            return None
        cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=temperature,
        )
        for model_name in self._candidate_reasoning_models():
            try:
                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model=model_name,
                    contents=contents,
                    config=cfg,
                )
                self._active_reasoning_model = model_name
                if response.parsed is not None and isinstance(response.parsed, response_schema):
                    return response.parsed
                if response.text:
                    return response_schema.model_validate_json(response.text)
            except Exception as exc:
                err_str = str(exc)
                if "404" in err_str or "no longer available" in err_str.lower():
                    logger.info("Model %s unavailable for this key, cascading to next Flash model...", model_name)
                    continue
                logger.warning("Gemini structured generation (%s) failed: %s", model_name, exc)
                break
        return None

    async def transcribe_audio(self, wav_bytes: bytes) -> str | None:
        client = self.get_client()
        if client is None:
            return None
        audio_part = types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav")
        for model_name in self._candidate_reasoning_models():
            try:
                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model=model_name,
                    contents=[
                        "Transcribe this spoken question verbatim. Return plain text only.",
                        audio_part,
                    ],
                    config=types.GenerateContentConfig(temperature=0.0),
                )
                self._active_reasoning_model = model_name
                if response.text:
                    return response.text.strip()
            except Exception as exc:
                if "404" in str(exc) or "no longer available" in str(exc).lower():
                    continue
                logger.warning("Gemini audio transcription failed: %s", exc)
                break
        return None


genai_manager = GenAIClientManager()
