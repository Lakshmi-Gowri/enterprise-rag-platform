from __future__ import annotations

import io
import mimetypes
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple

import structlog
from langchain.text_splitter import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from app.core.config import settings
from app.services.ocr_service import OCRService

logger = structlog.get_logger(__name__)

SUPPORTED_TYPES = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/plain": "txt",
    "image/png": "image",
    "image/jpeg": "image",
    "image/tiff": "image",
}


class DocumentProcessor:
    """
    Handles document parsing, OCR, and chunking.

    Pipeline:
    1. Detect MIME type
    2. Extract text (with OCR fallback for scanned PDFs/images)
    3. Split into chunks with overlap
    4. Attach metadata to each chunk
    """

    def __init__(self):
        self.ocr = OCRService()
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
            separators=["\n\n", "\n", ". ", "! ", "? ", " ", ""],
            length_function=len,
        )

    def detect_file_type(self, filename: str, content: bytes) -> str:
        """Detect document type from filename and magic bytes."""
        # PDF magic bytes
        if content[:4] == b"%PDF":
            return "pdf"
        # DOCX (ZIP-based)
        if content[:2] == b"PK":
            return "docx"
        # Plain text heuristic
        try:
            content[:512].decode("utf-8")
            return "txt"
        except UnicodeDecodeError:
            pass
        # Fallback to extension
        ext = Path(filename).suffix.lower().lstrip(".")
        return ext if ext in ("pdf", "docx", "txt") else "unknown"

    async def process(
        self, file_content: bytes, filename: str, document_id: str
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Process a document and return (chunks, document_metadata).

        Each chunk: {id, text, metadata: {document_id, chunk_index, page, ...}}
        """
        file_type = self.detect_file_type(filename, file_content)
        logger.info("processing_document", filename=filename, file_type=file_type)

        ocr_applied = False

        if file_type == "pdf":
            texts, page_count, ocr_applied = await self._extract_pdf(file_content, filename)
        elif file_type == "docx":
            texts, page_count = self._extract_docx(file_content)
        elif file_type == "txt":
            texts, page_count = self._extract_txt(file_content)
        elif file_type == "image":
            texts, page_count = await self._extract_image(file_content)
            ocr_applied = True
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

        # Build chunks
        chunks: List[Dict[str, Any]] = []
        for page_idx, text in enumerate(texts):
            if not text.strip():
                continue
            page_chunks = self.splitter.split_text(text)
            for chunk_idx, chunk_text in enumerate(page_chunks):
                chunk_id = str(uuid.uuid4())
                chunks.append(
                    {
                        "id": chunk_id,
                        "text": chunk_text,
                        "metadata": {
                            "document_id": document_id,
                            "filename": filename,
                            "original_filename": filename,
                            "file_type": file_type,
                            "page": page_idx + 1,
                            "chunk_index": chunk_idx,
                            "chunk_id": chunk_id,
                        },
                    }
                )

        doc_metadata = {
            "file_type": file_type,
            "page_count": page_count,
            "chunk_count": len(chunks),
            "ocr_applied": ocr_applied,
        }

        logger.info(
            "document_processed",
            document_id=document_id,
            chunks=len(chunks),
            pages=page_count,
            ocr=ocr_applied,
        )
        return chunks, doc_metadata

    async def _extract_pdf(
        self, content: bytes, filename: str
    ) -> Tuple[List[str], int, bool]:
        """Extract text from PDF. Falls back to OCR if text layer is absent."""
        reader = PdfReader(io.BytesIO(content))
        pages: List[str] = []
        ocr_applied = False

        for page in reader.pages:
            text = page.extract_text() or ""
            pages.append(text)

        total_text = "".join(pages).strip()

        # Trigger OCR if PDF has no readable text (scanned PDF)
        if len(total_text) < 100 and len(reader.pages) > 0:
            logger.info("scanned_pdf_detected", filename=filename, text_len=len(total_text))
            ocr_pages = await self.ocr.ocr_pdf(content)
            if ocr_pages:
                pages = ocr_pages
                ocr_applied = True

        return pages, len(reader.pages), ocr_applied

    def _extract_docx(self, content: bytes) -> Tuple[List[str], int]:
        """Extract text from DOCX."""
        from docx import Document as DocxDocument

        doc = DocxDocument(io.BytesIO(content))
        text = "\n".join(para.text for para in doc.paragraphs if para.text.strip())
        return [text], 1

    def _extract_txt(self, content: bytes) -> Tuple[List[str], int]:
        """Extract text from plain text files."""
        for encoding in ("utf-8", "latin-1", "ascii"):
            try:
                text = content.decode(encoding)
                return [text], 1
            except UnicodeDecodeError:
                continue
        return [content.decode("utf-8", errors="replace")], 1

    async def _extract_image(self, content: bytes) -> Tuple[List[str], int]:
        """Extract text from image using OCR."""
        text = await self.ocr.ocr_image(content)
        return [text], 1
