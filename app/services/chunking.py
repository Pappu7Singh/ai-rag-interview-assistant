"""Manual fixed-size and recursive character text chunking."""

from collections.abc import Iterable

def fixed_size_chunks(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split text into character windows with a configurable overlap."""
    _validate_chunk_settings(chunk_size, overlap)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        if end == len(text):
            break
        start = end - overlap
    return chunks


def recursive_character_chunks(
    text: str,
    chunk_size: int,
    overlap: int,
    separators: tuple[str, ...] = ("\n\n", "\n", " ", ""),
) -> list[str]:
    """Recursively split at paragraph, line, word, then character boundaries.

    The separator hierarchy determines preferred chunk ends. Oversized sections
    recurse through the remaining separators, while overlap is applied between
    emitted chunks just as it is for fixed-size chunking.
    """
    _validate_chunk_settings(chunk_size, overlap)
    if not text:
        return []

    boundaries = _recursive_boundaries(text, separators, chunk_size)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        limit = min(start + chunk_size, len(text))
        end = limit
        if limit < len(text):
            boundary = _find_boundary(boundaries, start, limit, start + overlap)
            if boundary is not None:
                end = boundary
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        if end == len(text):
            break
        start = end - overlap
    return chunks


def _recursive_boundaries(
    text: str,
    separators: Iterable[str],
    chunk_size: int,
) -> set[int]:
    """Return split ends using recursive separator priority and size limits."""
    separators = tuple(separators)
    if len(text) <= chunk_size or not separators:
        return {len(text)}

    separator = next((item for item in separators if item and item in text), None)
    if separator is None:
        return {len(text)}

    remaining = separators[separators.index(separator) + 1 :]
    boundaries: set[int] = set()
    offset = 0
    parts = text.split(separator)
    for index, part in enumerate(parts):
        # Keep separators attached to the preceding section so joining all
        # recursive pieces reconstructs the original text exactly.
        piece = part + (separator if index < len(parts) - 1 else "")
        if piece:
            if len(piece) > chunk_size and remaining:
                boundaries.update(
                    offset + point
                    for point in _recursive_boundaries(
                        piece, remaining, chunk_size
                    )
                )
            else:
                boundaries.add(offset + len(piece))
        offset += len(piece)
    return boundaries


def _find_boundary(
    boundaries: set[int],
    start: int,
    limit: int,
    minimum_boundary: int,
) -> int | None:
    """Find the furthest recursive split boundary within the current window."""
    candidates = [
        boundary
        for boundary in boundaries
        if minimum_boundary < boundary <= limit
    ]
    return max(candidates) if candidates else None


def _validate_chunk_settings(chunk_size: int, overlap: int) -> None:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be non-negative and smaller than chunk_size")
