from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel

from app.db.models.document import DocumentStatus, DocumentType


class DocumentUploadResponse(BaseModel):
    id: uuid.UUID
    filename: str
    original_filename: str
    file_type: DocumentType
    file_size_bytes: int
    status: DocumentStatus
    celery_task_id: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentRead(BaseModel):
    id: uuid.UUID
    filename: str
    original_filename: str
    file_type: DocumentType
    file_size_bytes: int
    status: DocumentStatus
    error_message: Optional[str]
    chunk_count: int
    page_count: int
    ocr_applied: bool
    metadata_: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    items: list[DocumentRead]
    total: int
    page: int
    page_size: int


class DocumentStatusUpdate(BaseModel):
    status: DocumentStatus
    error_message: Optional[str] = None
    chunk_count: Optional[int] = None
    page_count: Optional[int] = None
    ocr_applied: Optional[bool] = None
