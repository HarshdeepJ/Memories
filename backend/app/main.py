from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes_chat import router as chat_router
from app.api.routes_ingest import router as ingest_router
from app.api.routes_live import router as live_router
from app.api.routes_vault import router as vault_router
from app.config import settings
from app.services.storage_service import storage_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    storage_service.local_media_dir.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(
    title="Memories — Consent-Locked Multimodal Digital Legacy Vault",
    version="1.0.0",
    description="Grounded speaking-style & acoustic digital legacy vault built with Gemini 2.5 Flash.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

storage_service.local_media_dir.mkdir(parents=True, exist_ok=True)
app.mount(
    "/static/media",
    StaticFiles(directory=str(storage_service.local_media_dir)),
    name="static_media",
)

app.include_router(vault_router)
app.include_router(ingest_router)
app.include_router(chat_router)
app.include_router(live_router)


@app.get("/health")
async def health_check() -> dict:
    return {
        "status": "ok",
        "service": "memories-backend",
        "region": settings.google_cloud_region,
        "use_local_store": settings.use_local_store,
        "live_gemini_configured": settings.has_live_gemini_key,
        "live_elevenlabs_configured": settings.has_live_elevenlabs_key,
        "chirp_custom_enabled": settings.enable_chirp_custom_voice,
    }
