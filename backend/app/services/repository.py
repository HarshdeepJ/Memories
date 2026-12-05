import asyncio
import json
import logging
from pathlib import Path
from typing import Protocol
import numpy as np

from app.config import settings
from app.schemas.memory_node import LockedCapsuleMetadata, MemoryNode, MilestoneLock
from app.schemas.vault import VaultProfile

logger = logging.getLogger(__name__)


def cosine_distance(vec_a: list[float], vec_b: list[float]) -> float:
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 1.0
    sim = float(np.dot(a, b) / denom)
    return float(max(0.0, min(2.0, 1.0 - sim)))


def is_lock_satisfied(
    lock: MilestoneLock,
    recipient_age: int,
    detected_soft_intents: list[str],
) -> bool:
    if lock.lock_type == "NONE" or lock.is_manually_unlocked:
        return True
    if lock.lock_type == "HARD_AGE" and lock.unlock_age is not None:
        return recipient_age >= lock.unlock_age
    if lock.lock_type == "SOFT_INTENT" and lock.soft_intent_tag:
        return lock.soft_intent_tag in detected_soft_intents
    return False


class LockedMetadataIndexRecord(LockedCapsuleMetadata):
    """Persisted separately so Query B never reads transcripts or photo URIs."""
    metadata_embedding: list[float]


class VaultRepositoryProtocol(Protocol):
    async def save_vault(self, vault: VaultProfile) -> VaultProfile: ...
    async def get_vault(self, vault_id: str) -> VaultProfile | None: ...
    async def list_vaults(self) -> list[VaultProfile]: ...
    async def save_memory(
        self, memory: MemoryNode, locked_metadata_embedding: list[float] | None = None
    ) -> MemoryNode: ...
    async def unlock_memory_capsule(self, vault_id: str, memory_id: str) -> MemoryNode | None: ...
    async def list_memories_masked(
        self, vault_id: str, recipient_age: int
    ) -> list[tuple[bool, MemoryNode | None, MilestoneLock, str, str]]: ...
    async def search_unlocked_memories(
        self,
        vault_id: str,
        query_embedding: list[float],
        recipient_age: int,
        detected_soft_intents: list[str],
        top_k: int = 3,
    ) -> list[tuple[MemoryNode, float]]: ...
    async def search_locked_capsule_metadata(
        self,
        vault_id: str,
        query_embedding: list[float],
        recipient_age: int,
        detected_soft_intents: list[str],
    ) -> list[tuple[LockedCapsuleMetadata, float]]: ...


class LocalJsonVectorRepository:
    """
    Zero-config local JSON + NumPy cosine similarity store.
    Maintains a physically separated `capsule_headers.json` index so Query B
    strictly evaluates `{memory_id, milestone_label, unlock_age, topic_hint}`
    without ever loading locked transcripts or photo URIs into memory.
    """

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or settings.local_data_dir) / "store"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._lock = asyncio.Lock()

    def _vault_dir(self, vault_id: str) -> Path:
        d = self.base_dir / vault_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _vault_path(self, vault_id: str) -> Path:
        return self._vault_dir(vault_id) / "profile.json"

    def _memories_dir(self, vault_id: str) -> Path:
        d = self._vault_dir(vault_id) / "memories"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _headers_path(self, vault_id: str) -> Path:
        return self._vault_dir(vault_id) / "capsule_headers.json"

    async def save_vault(self, vault: VaultProfile) -> VaultProfile:
        async with self._lock:
            path = self._vault_path(vault.vault_id)
            await asyncio.to_thread(
                path.write_text, vault.model_dump_json(indent=2), "utf-8"
            )
        return vault

    async def get_vault(self, vault_id: str) -> VaultProfile | None:
        path = self._vault_path(vault_id)
        if not path.exists():
            return None
        raw = await asyncio.to_thread(path.read_text, "utf-8")
        return VaultProfile.model_validate_json(raw)

    async def list_vaults(self) -> list[VaultProfile]:
        results: list[VaultProfile] = []
        if not self.base_dir.exists():
            return results
        for sub in sorted(self.base_dir.iterdir()):
            prof = sub / "profile.json"
            if prof.exists():
                raw = await asyncio.to_thread(prof.read_text, "utf-8")
                results.append(VaultProfile.model_validate_json(raw))
        return results

    def _load_headers_sync(self, vault_id: str) -> dict[str, dict]:
        hp = self._headers_path(vault_id)
        if not hp.exists():
            return {}
        return json.loads(hp.read_text("utf-8"))

    def _save_headers_sync(self, vault_id: str, headers: dict[str, dict]) -> None:
        hp = self._headers_path(vault_id)
        hp.write_text(json.dumps(headers, indent=2), "utf-8")

    async def save_memory(
        self, memory: MemoryNode, locked_metadata_embedding: list[float] | None = None
    ) -> MemoryNode:
        async with self._lock:
            mem_path = self._memories_dir(memory.vault_id) / f"{memory.memory_id}.json"
            await asyncio.to_thread(
                mem_path.write_text, memory.model_dump_json(indent=2), "utf-8"
            )
            headers = await asyncio.to_thread(self._load_headers_sync, memory.vault_id)
            headers[memory.memory_id] = {
                "memory_id": memory.memory_id,
                "created_at": memory.created_at.isoformat(),
                "chronological_decade": memory.chronological_decade,
                "milestone_lock": memory.milestone_lock.model_dump(),
                "metadata_embedding": locked_metadata_embedding or [],
            }
            await asyncio.to_thread(self._save_headers_sync, memory.vault_id, headers)
        return memory

    async def clear_vault_memories(self, vault_id: str) -> None:
        async with self._lock:
            mem_dir = self._memories_dir(vault_id)
            for f in mem_dir.glob("*.json"):
                f.unlink(missing_ok=True)
            hp = self._headers_path(vault_id)
            hp.unlink(missing_ok=True)

    async def unlock_memory_capsule(
        self, vault_id: str, memory_id: str
    ) -> MemoryNode | None:
        async with self._lock:
            mem_path = self._memories_dir(vault_id) / f"{memory_id}.json"
            if not mem_path.exists():
                return None
            raw = await asyncio.to_thread(mem_path.read_text, "utf-8")
            node = MemoryNode.model_validate_json(raw)
            node.milestone_lock.is_manually_unlocked = True
            await asyncio.to_thread(
                mem_path.write_text, node.model_dump_json(indent=2), "utf-8"
            )
            headers = await asyncio.to_thread(self._load_headers_sync, vault_id)
            if memory_id in headers:
                headers[memory_id]["milestone_lock"] = node.milestone_lock.model_dump()
                await asyncio.to_thread(self._save_headers_sync, vault_id, headers)
            return node

    async def list_memories_masked(
        self, vault_id: str, recipient_age: int
    ) -> list[tuple[bool, MemoryNode | None, MilestoneLock, str, str]]:
        """
        Inspects headers FIRST. Only loads MemoryNode JSON from disk if unlocked!
        Returns tuples of (is_locked, unlocked_node_or_none, lock, created_at_iso, decade).
        """
        headers = await asyncio.to_thread(self._load_headers_sync, vault_id)
        items: list[tuple[bool, MemoryNode | None, MilestoneLock, str, str]] = []
        for memory_id, hdr in headers.items():
            lock = MilestoneLock.model_validate(hdr["milestone_lock"])
            unlocked = is_lock_satisfied(lock, recipient_age, detected_soft_intents=[])
            created_iso = hdr.get("created_at", "")
            decade = hdr.get("chronological_decade", "")
            if unlocked:
                mem_path = self._memories_dir(vault_id) / f"{memory_id}.json"
                if mem_path.exists():
                    raw = await asyncio.to_thread(mem_path.read_text, "utf-8")
                    node = MemoryNode.model_validate_json(raw)
                    items.append((False, node, lock, created_iso, decade))
            else:
                # Never load the locked MemoryNode file!
                fake_lock_copy = lock.model_copy()
                items.append((True, None, fake_lock_copy, created_iso, decade))
        items.sort(key=lambda x: x[3], reverse=True)
        return items

    async def search_unlocked_memories(
        self,
        vault_id: str,
        query_embedding: list[float],
        recipient_age: int,
        detected_soft_intents: list[str],
        top_k: int = 3,
    ) -> list[tuple[MemoryNode, float]]:
        """
        Query A: Evaluates lock rules on headers FIRST, then loads ONLY unlocked
        MemoryNode files and computes NumPy cosine distance.
        """
        headers = await asyncio.to_thread(self._load_headers_sync, vault_id)
        scored: list[tuple[MemoryNode, float]] = []
        for memory_id, hdr in headers.items():
            lock = MilestoneLock.model_validate(hdr["milestone_lock"])
            if not is_lock_satisfied(lock, recipient_age, detected_soft_intents):
                continue
            mem_path = self._memories_dir(vault_id) / f"{memory_id}.json"
            if not mem_path.exists():
                continue
            raw = await asyncio.to_thread(mem_path.read_text, "utf-8")
            node = MemoryNode.model_validate_json(raw)
            dist = cosine_distance(query_embedding, node.embedding)
            scored.append((node, dist))
        scored.sort(key=lambda pair: pair[1])
        return scored[:top_k]

    async def search_locked_capsule_metadata(
        self,
        vault_id: str,
        query_embedding: list[float],
        recipient_age: int,
        detected_soft_intents: list[str],
    ) -> list[tuple[LockedCapsuleMetadata, float]]:
        """
        Query B: Strictly reads `capsule_headers.json` ONLY.
        Secret transcripts and photo URIs are never opened or loaded into RAM.
        """
        headers = await asyncio.to_thread(self._load_headers_sync, vault_id)
        scored: list[tuple[LockedCapsuleMetadata, float]] = []
        for memory_id, hdr in headers.items():
            lock = MilestoneLock.model_validate(hdr["milestone_lock"])
            if is_lock_satisfied(lock, recipient_age, detected_soft_intents):
                continue
            if lock.lock_type == "NONE":
                continue
            meta_emb = hdr.get("metadata_embedding") or []
            if not meta_emb:
                continue
            dist = cosine_distance(query_embedding, meta_emb)
            meta = LockedCapsuleMetadata(
                memory_id=memory_id,
                lock_type=lock.lock_type,
                milestone_label=lock.milestone_label,
                unlock_age=lock.unlock_age,
                soft_intent_tag=lock.soft_intent_tag,
                topic_hint=lock.topic_hint,
            )
            scored.append((meta, dist))
        scored.sort(key=lambda pair: pair[1])
        return scored


class FirestoreVectorRepository:
    """
    Production Cloud Firestore (Native Mode) with Vector Search (`find_nearest`).
    Stores locked metadata headers in a separate `capsule_headers` subcollection
    or projection so locked transcripts and photo URIs are never fetched in Query B.
    """

    def __init__(self) -> None:
        from google.cloud import firestore

        self.db = firestore.Client(project=settings.google_cloud_project)

    async def save_vault(self, vault: VaultProfile) -> VaultProfile:
        def _write() -> None:
            doc_ref = self.db.collection("vaults").document(vault.vault_id)
            doc_ref.set(json.loads(vault.model_dump_json()))

        await asyncio.to_thread(_write)
        return vault

    async def get_vault(self, vault_id: str) -> VaultProfile | None:
        def _read():
            snap = self.db.collection("vaults").document(vault_id).get()
            return snap.to_dict() if snap.exists else None

        data = await asyncio.to_thread(_read)
        return VaultProfile.model_validate(data) if data else None

    async def list_vaults(self) -> list[VaultProfile]:
        def _list():
            return [doc.to_dict() for doc in self.db.collection("vaults").stream()]

        rows = await asyncio.to_thread(_list)
        return [VaultProfile.model_validate(r) for r in rows]

    async def save_memory(
        self, memory: MemoryNode, locked_metadata_embedding: list[float] | None = None
    ) -> MemoryNode:
        from google.cloud.firestore_v1.vector import Vector

        def _write() -> None:
            vault_ref = self.db.collection("vaults").document(memory.vault_id)
            payload = json.loads(memory.model_dump_json())
            payload["embedding_vector"] = Vector(memory.embedding)
            vault_ref.collection("memories").document(memory.memory_id).set(payload)

            hdr_payload = {
                "memory_id": memory.memory_id,
                "created_at": memory.created_at.isoformat(),
                "chronological_decade": memory.chronological_decade,
                "milestone_lock": memory.milestone_lock.model_dump(),
                "metadata_embedding": locked_metadata_embedding or [],
            }
            vault_ref.collection("capsule_headers").document(memory.memory_id).set(
                hdr_payload
            )

        await asyncio.to_thread(_write)
        return memory

    async def clear_vault_memories(self, vault_id: str) -> None:
        def _clear() -> None:
            vault_ref = self.db.collection("vaults").document(vault_id)
            for col in ("memories", "capsule_headers"):
                for doc in vault_ref.collection(col).stream():
                    doc.reference.delete()

        await asyncio.to_thread(_clear)

    async def unlock_memory_capsule(
        self, vault_id: str, memory_id: str
    ) -> MemoryNode | None:
        def _unlock():
            vault_ref = self.db.collection("vaults").document(vault_id)
            mem_ref = vault_ref.collection("memories").document(memory_id)
            snap = mem_ref.get()
            if not snap.exists:
                return None
            mem_ref.update({"milestone_lock.is_manually_unlocked": True})
            vault_ref.collection("capsule_headers").document(memory_id).update(
                {"milestone_lock.is_manually_unlocked": True}
            )
            updated = mem_ref.get().to_dict()
            updated.pop("embedding_vector", None)
            return updated

        data = await asyncio.to_thread(_unlock)
        return MemoryNode.model_validate(data) if data else None

    async def list_memories_masked(
        self, vault_id: str, recipient_age: int
    ) -> list[tuple[bool, MemoryNode | None, MilestoneLock, str, str]]:
        def _fetch():
            vault_ref = self.db.collection("vaults").document(vault_id)
            headers = [d.to_dict() for d in vault_ref.collection("capsule_headers").stream()]
            out = []
            for hdr in headers:
                lock = MilestoneLock.model_validate(hdr["milestone_lock"])
                unlocked = is_lock_satisfied(lock, recipient_age, detected_soft_intents=[])
                created_iso = hdr.get("created_at", "")
                decade = hdr.get("chronological_decade", "")
                if unlocked:
                    snap = vault_ref.collection("memories").document(hdr["memory_id"]).get()
                    if snap.exists:
                        d = snap.to_dict()
                        d.pop("embedding_vector", None)
                        out.append((False, MemoryNode.model_validate(d), lock, created_iso, decade))
                else:
                    out.append((True, None, lock, created_iso, decade))
            out.sort(key=lambda x: x[3], reverse=True)
            return out

        return await asyncio.to_thread(_fetch)

    async def search_unlocked_memories(
        self,
        vault_id: str,
        query_embedding: list[float],
        recipient_age: int,
        detected_soft_intents: list[str],
        top_k: int = 3,
    ) -> list[tuple[MemoryNode, float]]:
        from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
        from google.cloud.firestore_v1.vector import Vector

        def _search():
            vault_ref = self.db.collection("vaults").document(vault_id)
            headers = {
                d.id: MilestoneLock.model_validate(d.to_dict()["milestone_lock"])
                for d in vault_ref.collection("capsule_headers").stream()
            }
            unlocked_ids = {
                mid
                for mid, lk in headers.items()
                if is_lock_satisfied(lk, recipient_age, detected_soft_intents)
            }
            if not unlocked_ids:
                return []

            vec_query = vault_ref.collection("memories").find_nearest(
                vector_field="embedding_vector",
                query_vector=Vector(query_embedding),
                distance_measure=DistanceMeasure.COSINE,
                limit=max(top_k * 3, 10),
            )
            results: list[tuple[MemoryNode, float]] = []
            for snap in vec_query.stream():
                if snap.id not in unlocked_ids:
                    continue
                d = snap.to_dict()
                d.pop("embedding_vector", None)
                node = MemoryNode.model_validate(d)
                dist = cosine_distance(query_embedding, node.embedding)
                results.append((node, dist))
            results.sort(key=lambda x: x[1])
            return results[:top_k]

        return await asyncio.to_thread(_search)

    async def search_locked_capsule_metadata(
        self,
        vault_id: str,
        query_embedding: list[float],
        recipient_age: int,
        detected_soft_intents: list[str],
    ) -> list[tuple[LockedCapsuleMetadata, float]]:
        def _search_headers():
            vault_ref = self.db.collection("vaults").document(vault_id)
            scored: list[tuple[LockedCapsuleMetadata, float]] = []
            for snap in vault_ref.collection("capsule_headers").stream():
                hdr = snap.to_dict()
                lock = MilestoneLock.model_validate(hdr["milestone_lock"])
                if is_lock_satisfied(lock, recipient_age, detected_soft_intents) or lock.lock_type == "NONE":
                    continue
                meta_emb = hdr.get("metadata_embedding") or []
                if not meta_emb:
                    continue
                dist = cosine_distance(query_embedding, meta_emb)
                scored.append(
                    (
                        LockedCapsuleMetadata(
                            memory_id=hdr["memory_id"],
                            lock_type=lock.lock_type,
                            milestone_label=lock.milestone_label,
                            unlock_age=lock.unlock_age,
                            soft_intent_tag=lock.soft_intent_tag,
                            topic_hint=lock.topic_hint,
                        ),
                        dist,
                    )
                )
            scored.sort(key=lambda x: x[1])
            return scored

        return await asyncio.to_thread(_search_headers)


def create_repository() -> LocalJsonVectorRepository | FirestoreVectorRepository:
    if not settings.use_local_store and settings.google_cloud_project:
        try:
            return FirestoreVectorRepository()
        except Exception as exc:
            logger.warning("Failed to connect to Cloud Firestore, falling back to LocalJsonVectorRepository: %s", exc)
    return LocalJsonVectorRepository()


repository = create_repository()
