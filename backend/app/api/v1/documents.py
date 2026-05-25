import os
import uuid
from pathlib import Path

import aiofiles
import structlog
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi import Query as QueryParam
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.models.document import Document, DocumentStatus, DocumentType
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.document import (
    DocumentListResponse,
    DocumentRead,
    DocumentUploadResponse,
)
from app.tasks.ingestion import ingest_document

router = APIRouter()
logger = structlog.get_logger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".tiff"}
MAX_SIZE = settings.MAX_FILE_SIZE_MB * 1024 * 1024


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a document for async ingestion.

    Supported: PDF, DOCX, TXT, PNG, JPEG, TIFF.
    Scanned PDFs are automatically OCR'd.
    Returns immediately – processing happens asynchronously via Celery.
    """
    # Validate extension
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type: {suffix}. Allowed: {ALLOWED_EXTENSIONS}",
        )

    # Read and size-check
    content = await file.read()
    if len(content) > MAX_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {settings.MAX_FILE_SIZE_MB} MB limit",
        )

    # Determine file type
    type_map = {
        ".pdf": DocumentType.PDF,
        ".docx": DocumentType.DOCX,
        ".txt": DocumentType.TXT,
    }
    file_type = type_map.get(suffix, DocumentType.IMAGE)

    # Save to disk
    doc_id = uuid.uuid4()
    safe_filename = f"{doc_id}{suffix}"
    upload_path = Path(settings.UPLOAD_DIR)
    upload_path.mkdir(parents=True, exist_ok=True)
    file_path = upload_path / safe_filename

    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)

    # Create DB record
    document = Document(
        id=doc_id,
        owner_id=current_user.id,
        filename=safe_filename,
        original_filename=file.filename or safe_filename,
        file_type=file_type,
        file_size_bytes=len(content),
        status=DocumentStatus.PENDING,
    )
    db.add(document)
    await db.flush()
    await db.refresh(document)

    # Dispatch Celery task
    task = ingest_document.apply_async(
        kwargs={
            "document_id": str(doc_id),
            "file_path": str(file_path),
            "original_filename": file.filename,
        },
        queue="ingestion",
    )
    document.celery_task_id = task.id
    db.add(document)

    logger.info(
        "document_upload_queued",
        document_id=str(doc_id),
        filename=file.filename,
        size_bytes=len(content),
        task_id=task.id,
    )

    return document


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    page: int = QueryParam(default=1, ge=1),
    page_size: int = QueryParam(default=20, ge=1, le=100),
    status_filter: DocumentStatus | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List documents owned by the current user."""
    q = select(Document).where(Document.owner_id == current_user.id)
    if status_filter:
        q = q.where(Document.status == status_filter)

    count_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(count_q)).scalar_one()

    q = q.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    docs = (await db.execute(q)).scalars().all()

    return DocumentListResponse(items=docs, total=total, page=page, page_size=page_size)


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific document by ID."""
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.owner_id == current_user.id,
        )
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return doc


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a document and its embeddings."""
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.owner_id == current_user.id,
        )
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    # Remove from Qdrant
    from app.services.embedding_service import EmbeddingService
    await EmbeddingService().delete_document_chunks(str(document_id))

    # Remove file
    try:
        file_path = Path(settings.UPLOAD_DIR) / doc.filename
        if file_path.exists():
            os.remove(file_path)
    except Exception as e:
        logger.warning("file_delete_failed", error=str(e))

    await db.delete(doc)
    logger.info("document_deleted", document_id=str(document_id))
