"""Text extraction from supported document formats."""

from io import BytesIO

from pypdf import PdfReader

from app.services.file_validation import FileValidationError


def extract_text(filename: str, content: bytes) -> str:
    """Extract UTF-8 text from a TXT file or text-bearing PDF."""
    if filename.lower().endswith(".txt"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise FileValidationError("TXT files must use UTF-8 encoding") from exc
    else:
        try:
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise FileValidationError("Encrypted PDFs are not supported")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except FileValidationError:
            raise
        except Exception as exc:
            raise FileValidationError("Could not extract text from the PDF") from exc

    if not text.strip():
        raise FileValidationError("The uploaded document contains no extractable text")
    return text
