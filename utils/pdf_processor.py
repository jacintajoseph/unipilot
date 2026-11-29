import io
from typing import Optional

class PDFProcessor:
    """PDF text processing and extraction helper."""

    @staticmethod
    def extract_text(file_bytes: bytes) -> str:
        """Extracts text from PDF bytes with multi-engine fallback."""
        from core.syllabus_extractor import SyllabusExtractor
        return SyllabusExtractor.extract_text_from_pdf(file_bytes)
