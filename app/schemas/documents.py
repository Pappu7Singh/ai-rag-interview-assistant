"""Schemas and validated options for document ingestion."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ChunkingStrategy(StrEnum):
    """Supported text chunking algorithms."""

    FIXED_SIZE = "fixed_size"
    RECURSIVE_CHARACTER = "recursive_character"


class DocumentUploadOptions(BaseModel):
    """Chunking controls supplied with an upload."""

    strategy: ChunkingStrategy = ChunkingStrategy.FIXED_SIZE
    chunk_size: int = Field(default=1000, ge=1, le=10000)
    overlap: int = Field(default=200, ge=0, le=9999)

    @model_validator(mode="after")
    def validate_overlap(self) -> "DocumentUploadOptions":
        """Require overlap to be smaller than the chunk size."""
        if self.overlap >= self.chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")
        return self


class DocumentIngestionResponse(BaseModel):
    """Public document metadata returned after successful ingestion."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    content_type: str
    file_size_bytes: int
    chunking_strategy: ChunkingStrategy
    chunk_size: int
    chunk_overlap: int
    chunk_count: int
    status: str
    created_at: datetime
