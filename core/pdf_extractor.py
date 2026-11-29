import io
from typing import Union, BinaryIO
import pypdf

def extract_text_from_pdf(pdf_source: Union[BinaryIO, bytes, str]) -> str:
    """
    Extracts text content cleanly from an uploaded PDF stream, bytes, or file path.
    Handles multi-page documents, skips blank pages, and normalizes line breaks.
    """
    try:
        if isinstance(pdf_source, bytes):
            stream = io.BytesIO(pdf_source)
        elif hasattr(pdf_source, "read"):
            # Streamlit UploadedFile or file-like object
            stream = pdf_source
        elif isinstance(pdf_source, str):
            stream = open(pdf_source, "rb")
        else:
            return ""

        reader = pypdf.PdfReader(stream)
        text_parts = []
        for page_num, page in enumerate(reader.pages):
            txt = page.extract_text()
            if txt and txt.strip():
                text_parts.append(txt.strip())

        return "\n\n".join(text_parts)
    except Exception as e:
        return ""
