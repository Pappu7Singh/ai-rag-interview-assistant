"""Tests for document text chunking strategies."""

import pytest

from app.services.chunking import fixed_size_chunks, recursive_character_chunks


def test_fixed_size_chunking_applies_overlap() -> None:
    chunks = fixed_size_chunks("abcdefghij", chunk_size=4, overlap=1)

    assert chunks == ["abcd", "defg", "ghij"]
    assert all(len(chunk) <= 4 for chunk in chunks)


def test_fixed_size_rejects_invalid_overlap() -> None:
    with pytest.raises(ValueError, match="overlap"):
        fixed_size_chunks("text", chunk_size=4, overlap=4)


def test_recursive_chunking_prefers_character_boundaries_and_overlaps() -> None:
    text = "alpha beta\ngamma delta\n\nepsilon zeta"
    chunks = recursive_character_chunks(text, chunk_size=14, overlap=3)

    assert len(chunks) > 1
    assert all(len(chunk) <= 14 for chunk in chunks)
    assert any("\n\n" in chunk for chunk in chunks)
    assert all(left[-3:] == right[:3] for left, right in zip(chunks, chunks[1:]))


def test_recursive_chunking_splits_long_unbroken_text() -> None:
    chunks = recursive_character_chunks("abcdefghijkl", chunk_size=5, overlap=2)

    assert all(len(chunk) <= 5 for chunk in chunks)
    assert chunks[0] == "abcde"
    assert chunks[1].startswith(chunks[0][-2:])


def test_recursive_chunking_recurses_from_paragraphs_to_lines() -> None:
    text = "first line\nsecond line\nthird line"

    chunks = recursive_character_chunks(text, chunk_size=14, overlap=2)

    assert all(len(chunk) <= 14 for chunk in chunks)
    assert any("\n" in chunk for chunk in chunks)
    assert "".join(
        chunk if index == 0 else chunk[2:]
        for index, chunk in enumerate(chunks)
    ).strip() == text.strip()
