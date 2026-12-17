"""Conversational retrieval-augmented answer API."""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.repositories.bookings import BookingRepository
from app.schemas.bookings import BookingTurn
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.booking import BookingConversationError, BookingConversationService
from app.services.booking_state_store import BookingStateStoreError
from app.services.conversation_store import ConversationStoreError
from app.services.rag import ConversationalRAGService, RAGGenerationError
from app.services.vector_store import QdrantVectorStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/chat", tags=["chat"])


@router.post("", response_model=ChatResponse, response_model_exclude_none=True)
async def chat(
    request: Request,
    payload: ChatRequest,
    session: AsyncSession = Depends(get_db_session),
) -> ChatResponse:
    """Answer a question with retrieved document evidence and Redis history."""
    settings = request.app.state.settings
    try:
        history = await request.app.state.conversation_store.get_history(
            payload.conversation_id
        )
        booking_service = BookingConversationService(
            state_store=request.app.state.booking_state_store,
            extractor=request.app.state.chat_generator,
            repository=BookingRepository(session),
            timezone_name=settings.booking_timezone,
        )
        booking_turn: BookingTurn | None = await booking_service.handle_message(
            conversation_id=payload.conversation_id,
            message=payload.question,
            history=history,
        )
        if booking_turn is not None:
            await request.app.state.conversation_store.append_turn(
                payload.conversation_id,
                payload.question,
                booking_turn.answer,
            )
            return ChatResponse(
                conversation_id=payload.conversation_id,
                question=payload.question,
                answer=booking_turn.answer,
                sources=[],
                booking=booking_turn.booking,
            )
    except (ConversationStoreError, BookingStateStoreError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation memory is unavailable",
        ) from exc
    except BookingConversationError as exc:
        logger.exception("Could not process interview booking conversation")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not process the interview booking request",
        ) from exc

    service = ConversationalRAGService(
        conversations=request.app.state.conversation_store,
        embedder=request.app.state.embedding_provider,
        retriever=QdrantVectorStore(request.app.state.qdrant_client, settings),
        answer_generator=request.app.state.chat_generator,
        top_k=settings.rag_top_k,
        max_context_chars=settings.max_rag_context_chars,
        max_history_messages=settings.max_conversation_history_messages,
        max_history_chars=settings.max_conversation_history_chars,
    )
    try:
        return await service.answer(
            payload.conversation_id,
            payload.question,
            history=history,
        )
    except ConversationStoreError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation memory is unavailable",
        ) from exc
    except RAGGenerationError as exc:
        logger.exception("Could not complete RAG request")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not retrieve documents or generate an answer",
        ) from exc
