"""Upload validation independent of FastAPI and external services."""

from pathlib import PurePath


class FileValidationError(ValueError):
    """Raised when an uploaded file violates ingestion constraints."""

    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


def sanitize_filename(filename: str | None) -> str:
    """Reduce an untrusted upload name to a bounded basename."""
    if not filename or not filename.strip():
        raise FileValidationError("A filename is required")
    normalized = filename.replace("\\", "/").rsplit("/", maxsplit=1)[-1].strip()
    if (
        not normalized
        or len(normalized) > 512
        or any(ord(character) < 32 for character in normalized)
    ):
        raise FileValidationError("The filename is invalid")
    return normalized


def validate_upload(
    filename: str | None,
    content_type: str | None,
    content: bytes,
    max_size_bytes: int,
) -> str:
    """Validate upload name, declared type, byte size, and basic file signature."""
    filename = sanitize_filename(filename)
    if not content:
        raise FileValidationError("The uploaded file is empty")
    if len(content) > max_size_bytes:
        raise FileValidationError("File exceeds the maximum allowed size", 413)

    extension = PurePath(filename).suffix.lower()
    media_type = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
    if extension == ".pdf":
        if media_type != "application/pdf" or b"%PDF-" not in content[:1024]:
            raise FileValidationError(
                "PDF extension, media type, or signature is invalid", 415
            )
        return "application/pdf"
    if extension == ".txt":
        if media_type not in {"text/plain", "application/octet-stream"}:
            raise FileValidationError("TXT extension and media type do not match", 415)
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise FileValidationError("TXT files must use UTF-8 encoding") from exc
        return "text/plain"

    raise FileValidationError("Only PDF and TXT files are supported", 415)
