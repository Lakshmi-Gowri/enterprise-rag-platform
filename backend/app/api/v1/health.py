import structlog
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.services.cache_service import CacheService
from app.services.llm_service import LLMService

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.get("/health/live")
async def liveness():
    """Kubernetes liveness probe."""
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness(db: AsyncSession = Depends(get_db)):
    """Kubernetes readiness probe – checks all dependencies."""
    checks = {}

    # PostgreSQL
    try:
        await db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {e}"

    # Redis
    try:
        cache = CacheService()
        checks["redis"] = "ok" if await cache.health_check() else "error"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    # Qdrant
    try:
        from app.services.embedding_service import get_qdrant_client
        client = get_qdrant_client()
        await client.get_collections()
        checks["qdrant"] = "ok"
    except Exception as e:
        checks["qdrant"] = f"error: {e}"

    # Ollama
    try:
        llm = LLMService()
        checks["ollama"] = "ok" if await llm.health_check() else "unavailable"
    except Exception as e:
        checks["ollama"] = f"error: {e}"

    all_ok = all(v == "ok" for k, v in checks.items() if k != "ollama")
    return {
        "status": "ready" if all_ok else "degraded",
        "version": settings.APP_VERSION,
        "checks": checks,
    }
