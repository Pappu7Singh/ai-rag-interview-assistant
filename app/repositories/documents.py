"""PostgreSQL persistence operations for document metadata."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.schemas.documents import ChunkingStrategy, DocumentUploadOptions


class DocumentRepository:
    """Persist document ingestion state using an async SQLAlchemy session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_processing(
        self,
        *,
        filename: str,
        content_type: str,
        file_size_bytes: int,
        sha256: str,
        options: DocumentUploadOptions,
    ) -> Document:
        """Commit a processing record before calling external services."""
        document = Document(
            filename=filename,
            content_type=content_type,
            file_size_bytes=file_size_bytes,
            sha256=sha256,
            chunking_strategy=options.strategy.value,
            chunk_size=options.chunk_size,
            chunk_overlap=options.overlap,
            chunk_count=0,
            status="processing",
        )
        self._session.add(document)
        await self._session.commit()
        await self._session.refresh(document)
        return document

    async def mark_ready(self, document: Document, chunk_count: int) -> Document:
        """Mark ingestion complete after all vectors have been stored."""
        document.chunk_count = chunk_count
        document.status = "ready"
        await self._session.commit()
        await self._session.refresh(document)
        return document

    async def mark_failed(self, document: Document) -> None:
        """Persist a failed status without storing sensitive provider errors."""
        await self._session.rollback()
        document.status = "failed"
        await self._session.commit()
