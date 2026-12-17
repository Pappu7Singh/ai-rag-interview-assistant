"""Document ingestion orchestration."""

import hashlib
import logging
from typing import Protocol
from uuid import UUID

from app.models.document import Document
from app.repositories.documents import DocumentRepository
from app.schemas.documents import ChunkingStrategy, DocumentUploadOptions
from app.services.chunking import fixed_size_chunks, recursive_character_chunks
from app.services.file_validation import sanitize_filename, validate_upload
from app.services.text_extraction import extract_text

logger = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    """Minimal embedding interface used by the ingestion workflow."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class VectorStore(Protocol):
    """Minimal Qdrant operations used by the ingestion workflow."""

    async def ensure_collection(self) -> None: ...

    async def store_chunks(
        self,
        document_id: UUID,
        filename: str,
        chunks: list[str],
        embeddings: list[list[float]],
    ) -> None: ...

    async def delete_document_chunks(self, document_id: UUID) -> None: ...


class DocumentIngestionError(RuntimeError):
    """Raised when an external or persistence step prevents ingestion."""


class DocumentIngestionService:
    """Validate, extract, chunk, embed, index, and persist one document."""

    def __init__(
        self,
        repository: DocumentRepository,
        embedding_provider: EmbeddingProvider,
        vector_store: VectorStore,
        max_file_size_bytes: int,
    ) -> None:
        self._repository = repository
        self._embedding_provider = embedding_provider
        self._vector_store = vector_store
        self._max_file_size_bytes = max_file_size_bytes

    async def ingest(
        self,
        *,
        filename: str | None,
        content_type: str | None,
        content: bytes,
        options: DocumentUploadOptions,
    ) -> Document:
        """Ingest a PDF/TXT upload and return its ready metadata record."""
        filename = sanitize_filename(filename)
        normalized_type = validate_upload(
            filename, content_type, content, self._max_file_size_bytes
        )
        text = extract_text(filename, content)
        if options.strategy == ChunkingStrategy.FIXED_SIZE:
            chunks = fixed_size_chunks(text, options.chunk_size, options.overlap)
        else:
            chunks = recursive_character_chunks(
                text, options.chunk_size, options.overlap
            )
        if not chunks:
            raise ValueError("The document did not produce any text chunks")

        document = await self._repository.create_processing(
            filename=filename,
            content_type=normalized_type,
            file_size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            options=options,
        )
        vectors_may_exist = False
        try:
            embeddings = await self._embedding_provider.embed_texts(chunks)
            if len(embeddings) != len(chunks):
                raise RuntimeError(
                    "Embedding provider returned an invalid vector count"
                )
            await self._vector_store.ensure_collection()
            vectors_may_exist = True
            await self._vector_store.store_chunks(
                document.id, filename, chunks, embeddings
            )
            return await self._repository.mark_ready(document, len(chunks))
        except Exception as exc:
            if vectors_may_exist:
                try:
                    await self._vector_store.delete_document_chunks(document.id)
                except Exception:
                    logger.exception(
                        "Could not clean up vectors for document %s", document.id
                    )
            try:
                await self._repository.mark_failed(document)
            except Exception:
                logger.exception(
                    "Could not mark document %s as failed", document.id
                )
            raise DocumentIngestionError("Document ingestion failed") from exc
