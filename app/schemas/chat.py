"""Pydantic request and response schemas for conversational RAG."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.bookings import BookingInfo


class ChatRequest(BaseModel):
    """A user question tied to one Redis-backed conversation."""

    conversation_id: UUID
    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        """Reject whitespace-only questions and remove surrounding whitespace."""
        question = value.strip()
        if not question:
            raise ValueError("question must not be blank")
        return question


class ConversationMessage(BaseModel):
    """A stored user or assistant message."""

    role: Literal["user", "assistant"]
    content: str


class RetrievedChunk(BaseModel):
    """A Qdrant hit with the payload needed for grounding and attribution."""

    document_id: UUID
    chunk_index: int = Field(ge=0)
    filename: str
    text: str
    score: float


class SourceReference(BaseModel):
    """A citation reference returned with the generated answer."""

    source_id: str
    document_id: UUID
    chunk_index: int
    filename: str
    score: float
    excerpt: str


class ChatResponse(BaseModel):
    """Grounded answer and its retrieved document references."""

    conversation_id: UUID
    question: str
    answer: str
    sources: list[SourceReference]
    booking: BookingInfo | None = None
