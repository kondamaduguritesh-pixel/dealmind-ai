from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from app.core.config import settings
from app.api.demo_memory import router as demo_memory_router
from app.api.conversation_intelligence import router as conversation_intelligence_router
from app.api.demo_intelligence import router as demo_intelligence_router
from app.api.crm import router as crm_router

app = FastAPI(
    title="DealMind API",
    description="Sales intelligence API for the DealMind application.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Organization-ID"],
)

app.include_router(demo_memory_router)
app.include_router(conversation_intelligence_router)
app.include_router(demo_intelligence_router)
app.include_router(crm_router)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "dealmind-api"}

