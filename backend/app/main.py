from __future__ import annotations

import time
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.metrics import setup_metrics
from app.core.rate_limit import limiter
from app.db.session import engine
from app.db.base import Base
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle management."""
    # ── Startup ──────────────────────────────────────────────────────────────
    setup_logging()
    logger.info("starting_up", app=settings.APP_NAME, version=settings.APP_VERSION)

    # Ensure DB tables exist (Alembic handles migrations in prod)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Initialise Qdrant collection
    from app.services.embedding_service import EmbeddingService
    await EmbeddingService().ensure_collection()

    # Warm up the reranker model
    from app.rag.reranker import Reranker
    Reranker()

    logger.info("startup_complete")
    yield

    # ── Shutdown ─────────────────────────────────────────────────────────────
    logger.info("shutting_down")
    await engine.dispose()
    logger.info("shutdown_complete")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Production-grade Enterprise RAG Platform – fully local, no paid APIs.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── State ─────────────────────────────────────────────────────────────────
    app.state.limiter = limiter

    # ── Exception Handlers ────────────────────────────────────────────────────
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # ── Middleware ────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["*"],  # Tighten in production
    )

    @app.middleware("http")
    async def add_request_id_and_timing(request: Request, call_next):
        import uuid
        request_id = str(uuid.uuid4())
        start = time.perf_counter()
        request.state.request_id = request_id

        response = await call_next(request)

        elapsed = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-ms"] = f"{elapsed:.2f}"
        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=round(elapsed, 2),
            request_id=request_id,
        )
        return response

    # ── Prometheus Metrics ────────────────────────────────────────────────────
    instrumentator = Instrumentator(
        should_group_status_codes=False,
        should_ignore_untemplated=True,
        should_respect_env_var=True,
        should_instrument_requests_inprogress=True,
        excluded_handlers=["/health", "/metrics"],
        env_var_name="PROMETHEUS_ENABLED",
    )
    instrumentator.instrument(app).expose(app, endpoint="/metrics", tags=["monitoring"])

    setup_metrics()

    # ── Routes ────────────────────────────────────────────────────────────────
    app.include_router(api_router, prefix=settings.API_V1_STR)

    @app.get("/health", tags=["monitoring"], include_in_schema=False)
    async def health():
        return {"status": "ok", "version": settings.APP_VERSION}

    return app


app = create_app()
