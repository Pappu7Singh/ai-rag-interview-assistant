"""Redis persistence for bounded conversational history."""

import json
import logging
from typing import Protocol
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.schemas.chat import ConversationMessage

logger = logging.getLogger(__name__)


class ConversationHistory(Protocol):
    """Minimal conversation storage operations used by the RAG service."""

    async def get_history(self, conversation_id: UUID) -> list[ConversationMessage]: ...

    async def append_turn(
        self,
        conversation_id: UUID,
        user_message: str,
        assistant_message: str,
    ) -> None: ...


class ConversationStoreError(RuntimeError):
    """Raised when Redis conversation memory cannot be read or written."""


class RedisConversationStore:
    """Store recent conversation messages as JSON in Redis lists."""

    def __init__(
        self,
        client: Redis,
        max_messages: int,
        ttl_seconds: int,
    ) -> None:
        self._client = client
        self._max_messages = max_messages
        self._ttl_seconds = ttl_seconds

    async def get_history(self, conversation_id: UUID) -> list[ConversationMessage]:
        """Load history in chronological order, skipping damaged Redis entries."""
        try:
            entries = await self._client.lrange(self._key(conversation_id), 0, -1)
        except RedisError as exc:
            raise ConversationStoreError("Could not load conversation history") from exc

        messages: list[ConversationMessage] = []
        for entry in entries:
            try:
                messages.append(ConversationMessage.model_validate_json(entry))
            except (ValueError, TypeError):
                logger.warning("Ignoring malformed conversation history entry")
        return messages

    async def append_turn(
        self,
        conversation_id: UUID,
        user_message: str,
        assistant_message: str,
    ) -> None:
        """Atomically append both turns, trim history, and refresh its TTL."""
        key = self._key(conversation_id)
        user_json = ConversationMessage(
            role="user", content=user_message
        ).model_dump_json()
        assistant_json = ConversationMessage(
            role="assistant", content=assistant_message
        ).model_dump_json()
        try:
            pipeline = self._client.pipeline(transaction=True)
            pipeline.rpush(key, user_json, assistant_json)
            pipeline.ltrim(key, -self._max_messages, -1)
            pipeline.expire(key, self._ttl_seconds)
            await pipeline.execute()
        except RedisError as exc:
            raise ConversationStoreError("Could not save conversation turn") from exc

    @staticmethod
    def _key(conversation_id: UUID) -> str:
        return f"conversation:{conversation_id}:messages"
