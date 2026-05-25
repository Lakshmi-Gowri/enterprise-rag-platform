from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path

import structlog
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.metrics import chunks_created_total, documents_ingested_total, ingestion_latency
from app.db.models.document import Document, DocumentStatus
from app.services.cache_service import CacheService
from app.services.document_processor import DocumentProcessor
from app.services.embedding_service import EmbeddingService
from app.tasks.celery_app import celery_app

logger = structlog.get_logger(__name__)

# Sync SQLAlchemy engine for Celery workers
_sync_engine = None
_SyncSession = None


def get_sync_session():
    global _sync_engine, _SyncSession
    if _sync_engine is None:
        _sync_engine = create_engine(settings.DATABASE_URL_SYNC, pool_pre_ping=True)
        _SyncSession = sessionmaker(bind=_sync_engine, autoflush=False)
    return _SyncSession()


def run_async(coro):
    """Run an async coroutine from Celery (sync context)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@celery_app.task(
    bind=True,
    name="app.tasks.ingestion.ingest_document",
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
)
def ingest_document(
    self,
    document_id: str,
    file_path: str,
    original_filename: str,
):
    """
    Async document ingestion pipeline:
    1. Read file
    2. Parse (PDF/DOCX/TXT) with OCR if needed
    3. Chunk text
    4. Generate embeddings
    5. Upsert to Qdrant
    6. Store BM25 corpus in Redis
    7. Update document status in PostgreSQL
    """
    logger.info(
        "ingestion_started",
        document_id=document_id,
        filename=original_filename,
        task_id=self.request.id,
    )

    t_start = time.perf_counter()
    session = get_sync_session()
    processor = DocumentProcessor()
    cache_service = CacheService()

    async def _run_pipeline():
        """All async work in one event loop."""
        embedding_service = EmbeddingService()
        chunks, doc_metadata = await processor.process(
            file_content, original_filename, document_id
        )
        if not chunks:
            raise ValueError("No text could be extracted from the document")
        await embedding_service.ensure_collection()
        await embedding_service.upsert_chunks(document_id, chunks)
        bm25_entries = [
            {"text": c["text"], "metadata": c["metadata"]}
            for c in chunks
        ]
        await cache_service.store_bm25_index(document_id, bm25_entries)
        return chunks, doc_metadata

    try:
        # Update status to PROCESSING
        _update_status(session, document_id, DocumentStatus.PROCESSING)

        # Read file
        file_content = Path(file_path).read_bytes()

        # Run all async work in a single event loop
        chunks, doc_metadata = run_async(_run_pipeline())

        # Update document record
        elapsed = (time.perf_counter() - t_start)
        _update_status(
            session,
            document_id,
            DocumentStatus.COMPLETED,
            chunk_count=len(chunks),
            page_count=doc_metadata["page_count"],
            ocr_applied=doc_metadata["ocr_applied"],
        )

        # Metrics
        file_type = doc_metadata["file_type"]
        documents_ingested_total.labels(status="success", file_type=file_type).inc()
        ingestion_latency.labels(file_type=file_type).observe(elapsed)
        chunks_created_total.inc(len(chunks))

        logger.info(
            "ingestion_completed",
            document_id=document_id,
            chunks=len(chunks),
            pages=doc_metadata["page_count"],
            ocr=doc_metadata["ocr_applied"],
            elapsed_s=round(elapsed, 2),
        )

        return {
            "document_id": document_id,
            "chunks": len(chunks),
            "pages": doc_metadata["page_count"],
            "ocr_applied": doc_metadata["ocr_applied"],
        }

    except Exception as exc:
        logger.error(
            "ingestion_failed",
            document_id=document_id,
            error=str(exc),
            retries=self.request.retries,
        )
        _update_status(session, document_id, DocumentStatus.FAILED, error=str(exc))
        documents_ingested_total.labels(status="failed", file_type="unknown").inc()

        # Retry with exponential backoff
        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1))
    finally:
        session.close()


def _update_status(
    session,
    document_id: str,
    status: DocumentStatus,
    chunk_count: int = None,
    page_count: int = None,
    ocr_applied: bool = None,
    error: str = None,
) -> None:
    doc = session.execute(
        select(Document).where(Document.id == uuid.UUID(document_id))
    ).scalar_one_or_none()

    if doc:
        doc.status = status
        if error:
            doc.error_message = error
        if chunk_count is not None:
            doc.chunk_count = chunk_count
        if page_count is not None:
            doc.page_count = page_count
        if ocr_applied is not None:
            doc.ocr_applied = ocr_applied
        session.commit()


@celery_app.task(name="app.tasks.ingestion.cleanup_old_logs")
def cleanup_old_logs():
    """Remove query logs older than 90 days."""
    from datetime import datetime, timedelta, timezone
    from app.db.models.query_log import QueryLog

    session = get_sync_session()
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=90)
        deleted = (
            session.query(QueryLog)
            .filter(QueryLog.created_at < cutoff)
            .delete()
        )
        session.commit()
        logger.info("cleanup_done", deleted_logs=deleted)
    finally:
        session.close()
