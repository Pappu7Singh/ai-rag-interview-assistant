"""Tests for supported document text extraction."""

from types import SimpleNamespace

import pytest

from app.services.file_validation import FileValidationError
from app.services.text_extraction import extract_text


def test_extracts_utf8_txt() -> None:
    assert extract_text("notes.txt", b"\xef\xbb\xbfHello\nworld") == "Hello\nworld"


def test_extracts_text_from_pdf_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_reader = SimpleNamespace(
        is_encrypted=False,
        pages=[
            SimpleNamespace(extract_text=lambda: "Page one"),
            SimpleNamespace(extract_text=lambda: "Page two"),
        ],
    )
    monkeypatch.setattr(
        "app.services.text_extraction.PdfReader",
        lambda _stream, strict: fake_reader,
    )

    assert extract_text("report.pdf", b"%PDF-1.7") == "Page one\nPage two"


def test_rejects_pdf_without_extractable_text(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_reader = SimpleNamespace(
        is_encrypted=False,
        pages=[SimpleNamespace(extract_text=lambda: "")],
    )
    monkeypatch.setattr(
        "app.services.text_extraction.PdfReader",
        lambda _stream, strict: fake_reader,
    )

    with pytest.raises(FileValidationError, match="no extractable text"):
        extract_text("empty.pdf", b"%PDF-1.7")
