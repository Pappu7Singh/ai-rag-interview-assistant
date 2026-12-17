"""Tests for the end-to-end ingestion workflow with external services faked."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.schemas.documents import ChunkingStrategy, DocumentUploadOptions
from app.services.ingestion import DocumentIngestionError, DocumentIngestionService


class FakeRepository:
    def __init__(self) -> None:
        self.document = None

    async def create_processing(self, **values: object) -> SimpleNamespace:
        self.document = SimpleNamespace(
            id=uuid4(), status="processing", chunk_count=0, **values
        )
        self.document.chunking_strategy = values["options"].strategy.value
        self.document.file_size_bytes = values["file_size_bytes"]
        return self.document

    async def mark_ready(
        self, document: SimpleNamespace, chunk_count: int
    ) -> SimpleNamespace:
        document.status = "ready"
        document.chunk_count = chunk_count
        return document

    async def mark_failed(self, document: SimpleNamespace) -> None:
        document.status = "failed"


class FakeEmbeddings:
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [[float(index), 1.0] for index, _ in enumerate(texts)]


class FakeVectorStore:
    def __init__(self, fail: bool = False) -> None:
        self.chunks: list[str] = []
        self.document_id = None
        self.cleaned_up = False
        self.fail = fail

    async def ensure_collection(self) -> None:
        return None

    async def store_chunks(
        self,
        document_id: object,
        filename: str,
        chunks: list[str],
        embeddings: list[list[float]],
    ) -> None:
        self.document_id = document_id
        self.chunks = chunks
        if self.fail:
            raise RuntimeError("simulated Qdrant failure")

    async def delete_document_chunks(self, document_id: object) -> None:
        self.cleaned_up = document_id == self.document_id


@pytest.mark.asyncio
async def test_ingestion_persists_metadata_and_stores_source_chunks() -> None:
    repository = FakeRepository()
    vector_store = FakeVectorStore()
    service = DocumentIngestionService(
        repository=repository,  # type: ignore[arg-type]
        embedding_provider=FakeEmbeddings(),
        vector_store=vector_store,
        max_file_size_bytes=1000,
    )
    options = DocumentUploadOptions(
        strategy=ChunkingStrategy.RECURSIVE_CHARACTER,
        chunk_size=12,
        overlap=2,
    )

    document = await service.ingest(
        filename="notes.txt",
        content_type="text/plain",
        content=b"First paragraph.\n\nSecond paragraph.",
        options=options,
    )

    assert document.status == "ready"
    assert document.chunk_count == len(vector_store.chunks)
    assert document.chunking_strategy == "recursive_character"
    assert document.file_size_bytes == len(b"First paragraph.\n\nSecond paragraph.")
    assert vector_store.document_id == document.id
    assert vector_store.chunks


@pytest.mark.asyncio
async def test_ingestion_marks_metadata_failed_and_cleans_vectors_on_error() -> None:
    repository = FakeRepository()
    vector_store = FakeVectorStore(fail=True)
    service = DocumentIngestionService(
        repository=repository,  # type: ignore[arg-type]
        embedding_provider=FakeEmbeddings(),
        vector_store=vector_store,
        max_file_size_bytes=1000,
    )

    with pytest.raises(DocumentIngestionError):
        await service.ingest(
            filename="notes.txt",
            content_type="text/plain",
            content=b"Some document content.",
            options=DocumentUploadOptions(chunk_size=10, overlap=2),
        )

    assert repository.document.status == "failed"
    assert vector_store.cleaned_up
