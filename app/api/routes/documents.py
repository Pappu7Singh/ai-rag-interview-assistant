"""Document ingestion API routes."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi import status as http_status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.repositories.documents import DocumentRepository
from app.schemas.documents import (
    ChunkingStrategy,
    DocumentIngestionResponse,
    DocumentUploadOptions,
)
from app.services.embeddings import OpenAIEmbeddingService
from app.services.file_validation import FileValidationError
from app.services.ingestion import DocumentIngestionError, DocumentIngestionService
from app.services.vector_store import QdrantVectorStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.post(
    "",
    response_model=DocumentIngestionResponse,
    status_code=http_status.HTTP_201_CREATED,
)
async def upload_document(
    request: Request,
    file: Annotated[UploadFile, File(...)],
    strategy: Annotated[ChunkingStrategy, Form()] = ChunkingStrategy.FIXED_SIZE,
    chunk_size: Annotated[int, Form(ge=1, le=10000)] = 1000,
    overlap: Annotated[int, Form(ge=0, le=9999)] = 200,
    session: AsyncSession = Depends(get_db_session),
) -> DocumentIngestionResponse:
    """Validate and ingest a PDF or TXT upload into PostgreSQL and Qdrant."""
    settings = request.app.state.settings
    try:
        content = await file.read(settings.max_upload_file_size_bytes + 1)
        options = DocumentUploadOptions(
            strategy=strategy,
            chunk_size=chunk_size,
            overlap=overlap,
        )
        service = DocumentIngestionService(
            repository=DocumentRepository(session),
            embedding_provider=request.app.state.embedding_provider,
            vector_store=QdrantVectorStore(
                request.app.state.qdrant_client, settings
            ),
            max_file_size_bytes=settings.max_upload_file_size_bytes,
        )
        document = await service.ingest(
            filename=file.filename,
            content_type=file.content_type,
            content=content,
            options=options,
        )
    except FileValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(include_input=False, include_context=False),
        ) from exc
    except DocumentIngestionError as exc:
        logger.exception("Document ingestion failed for %r", file.filename)
        raise HTTPException(
            status_code=http_status.HTTP_502_BAD_GATEWAY,
            detail="Document ingestion failed; check service configuration and logs",
        ) from exc
    finally:
        await file.close()

    return DocumentIngestionResponse.model_validate(document)
