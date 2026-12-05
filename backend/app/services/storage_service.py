import asyncio
from datetime import timedelta
import logging
from pathlib import Path
import uuid

from app.config import settings

logger = logging.getLogger(__name__)


class StorageService:
    """
    Persists photo and sanitized WAV artifacts to Google Cloud Storage (GCS)
    with V4 Signed URL generation, falling back transparently to local static
    file storage when USE_LOCAL_STORE=true or GCP credentials are absent.
    """

    def __init__(self) -> None:
        self.local_media_dir: Path = settings.local_data_dir / "media"
        self.local_media_dir.mkdir(parents=True, exist_ok=True)
        self._gcs_client = None

    def _get_gcs_client(self):
        if settings.use_local_store or not settings.google_cloud_project:
            return None
        if self._gcs_client is None:
            try:
                from google.cloud import storage

                self._gcs_client = storage.Client(project=settings.google_cloud_project)
            except Exception as exc:
                logger.warning("Could not initialize GCS client, using local fallback: %s", exc)
                return None
        return self._gcs_client

    async def upload_bytes(
        self,
        vault_id: str,
        category: str,
        filename: str,
        data: bytes,
        content_type: str,
    ) -> str:
        ext = Path(filename).suffix or (".wav" if "audio" in content_type else ".jpg")
        object_key = f"{vault_id}/{category}/{uuid.uuid4().hex[:12]}{ext}"

        gcs_client = self._get_gcs_client()
        if gcs_client is not None:
            try:
                def _upload() -> str:
                    bucket = gcs_client.bucket(settings.gcs_bucket_name)
                    blob = bucket.blob(object_key)
                    blob.upload_from_string(data, content_type=content_type)
                    return f"gs://{settings.gcs_bucket_name}/{object_key}"

                return await asyncio.to_thread(_upload)
            except Exception as exc:
                logger.warning("GCS upload failed, saving locally instead: %s", exc)

        dest = self.local_media_dir / object_key
        dest.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(dest.write_bytes, data)
        return f"local://{object_key}"

    async def resolve_signed_url(self, uri: str | None, expiration_minutes: int = 30) -> str:
        if not uri:
            return ""
        if uri.startswith("http://") or uri.startswith("https://") or uri.startswith("data:"):
            return uri
        if uri.startswith("local://"):
            rel_path = uri.removeprefix("local://").lstrip("/")
            base = settings.backend_public_url.rstrip("/")
            return f"{base}/static/media/{rel_path}"
        if uri.startswith("gs://"):
            without_scheme = uri.removeprefix("gs://")
            bucket_name, _, blob_name = without_scheme.partition("/")
            gcs_client = self._get_gcs_client()
            if gcs_client is not None and blob_name:
                try:
                    def _sign() -> str:
                        import google.auth
                        import google.auth.transport.requests

                        bucket = gcs_client.bucket(bucket_name)
                        blob = bucket.blob(blob_name)
                        creds, _ = google.auth.default()
                        if hasattr(creds, "service_account_email") and not hasattr(
                            creds, "signer"
                        ):
                            creds.refresh(google.auth.transport.requests.Request())
                            return blob.generate_signed_url(
                                version="v4",
                                expiration=timedelta(minutes=expiration_minutes),
                                method="GET",
                                service_account_email=creds.service_account_email,
                                access_token=creds.token,
                            )
                        return blob.generate_signed_url(
                            version="v4",
                            expiration=timedelta(minutes=expiration_minutes),
                            method="GET",
                        )

                    return await asyncio.to_thread(_sign)
                except Exception as exc:
                    logger.warning(
                        "GCS V4 signing unavailable for %s, serving via backend media proxy: %s",
                        uri,
                        exc,
                    )
            base = settings.backend_public_url.rstrip("/")
            return f"{base}/api/v1/media/{blob_name}"
        return uri

    async def read_bytes(self, uri: str | None) -> tuple[bytes, str] | None:
        """Loads stored artifact bytes + MIME type so Gemini can inspect the photograph during RAG."""
        if not uri:
            return None

        def _guess_mime(path_str: str) -> str:
            low = path_str.lower()
            if low.endswith(".png"):
                return "image/png"
            if low.endswith(".webp"):
                return "image/webp"
            if low.endswith(".mp4") or low.endswith(".m4v"):
                return "video/mp4"
            if low.endswith(".mov"):
                return "video/quicktime"
            if low.endswith(".webm"):
                return "video/webm"
            return "image/jpeg"

        if uri.startswith("local://"):
            rel_path = uri.removeprefix("local://").lstrip("/")
            fp = self.local_media_dir / rel_path
            if fp.exists():
                data = await asyncio.to_thread(fp.read_bytes)
                return data, _guess_mime(rel_path)
            return None

        if uri.startswith("gs://"):
            without_scheme = uri.removeprefix("gs://")
            bucket_name, _, blob_name = without_scheme.partition("/")
            gcs_client = self._get_gcs_client()
            if gcs_client is not None and blob_name:
                try:
                    def _dl() -> bytes:
                        return gcs_client.bucket(bucket_name).blob(blob_name).download_as_bytes()

                    data = await asyncio.to_thread(_dl)
                    return data, _guess_mime(blob_name)
                except Exception as exc:
                    logger.warning("GCS read_bytes failed for %s: %s", uri, exc)
        return None


storage_service = StorageService()
