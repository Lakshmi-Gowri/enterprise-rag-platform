from __future__ import annotations

import io
from typing import List

import structlog

logger = structlog.get_logger(__name__)


class OCRService:
    """
    OCR service using pytesseract (Tesseract backend).

    Handles:
    - Scanned PDF pages (via pdf2image)
    - Image files (PNG, JPEG, TIFF)
    """

    async def ocr_pdf(self, pdf_bytes: bytes) -> List[str]:
        """
        Convert each PDF page to image and OCR it.

        Returns a list of extracted text strings (one per page).
        """
        try:
            import pytesseract
            from pdf2image import convert_from_bytes

            images = convert_from_bytes(
                pdf_bytes,
                dpi=300,
                fmt="png",
                thread_count=4,
            )
            pages: List[str] = []
            for img in images:
                text = pytesseract.image_to_string(img, lang="eng", config="--psm 3")
                pages.append(text)

            logger.info("ocr_pdf_done", pages=len(pages))
            return pages

        except Exception as e:
            logger.error("ocr_pdf_failed", error=str(e))
            return []

    async def ocr_image(self, image_bytes: bytes) -> str:
        """OCR a single image file."""
        try:
            import pytesseract
            from PIL import Image

            image = Image.open(io.BytesIO(image_bytes))
            # Convert to RGB if needed (handles CMYK, RGBA, etc.)
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")

            text = pytesseract.image_to_string(image, lang="eng", config="--psm 3")
            logger.info("ocr_image_done", text_len=len(text))
            return text

        except Exception as e:
            logger.error("ocr_image_failed", error=str(e))
            return ""
