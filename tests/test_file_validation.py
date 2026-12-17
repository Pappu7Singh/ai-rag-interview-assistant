"""Tests for PDF/TXT upload validation."""

import pytest

from app.services.file_validation import FileValidationError, validate_upload


def test_accepts_valid_pdf_signature() -> None:
    assert (
        validate_upload("report.pdf", "application/pdf", b"%PDF-1.7\nbody", 100)
        == "application/pdf"
    )


def test_accepts_valid_utf8_txt() -> None:
    assert (
        validate_upload("notes.txt", "text/plain; charset=utf-8", "hello".encode(), 100)
        == "text/plain"
    )


@pytest.mark.parametrize(
    ("filename", "media_type", "content", "limit", "message"),
    [
        ("report.pdf", "text/plain", b"%PDF-1.7", 100, "PDF"),
        ("notes.csv", "text/plain", b"hello", 100, "Only PDF and TXT"),
        ("notes.txt", "text/plain", b"\xff", 100, "UTF-8"),
        ("notes.txt", "text/plain", b"more than limit", 3, "maximum"),
    ],
)
def test_rejects_invalid_upload(
    filename: str,
    media_type: str,
    content: bytes,
    limit: int,
    message: str,
) -> None:
    with pytest.raises(FileValidationError, match=message):
        validate_upload(filename, media_type, content, limit)


def test_rejects_empty_upload() -> None:
    with pytest.raises(FileValidationError, match="empty"):
        validate_upload("notes.txt", "text/plain", b"", 100)
