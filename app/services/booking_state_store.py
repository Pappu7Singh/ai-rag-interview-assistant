"""Redis storage for the multi-turn interview booking workflow."""

import logging
from typing import Protocol
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.schemas.bookings import BookingConversationState

logger = logging.getLogger(__name__)


class BookingStateStoreError(RuntimeError):
    """Raised when booking conversation state cannot be accessed in Redis."""


class BookingStateStore(Protocol):
    """State operations required by the booking conversation service."""

    async def get_state(
        self,
        conversation_id: UUID,
    ) -> BookingConversationState | None: ...

    async def save_state(
        self,
        conversation_id: UUID,
        state: BookingConversationState,
    ) -> None: ...

    async def clear_state(self, conversation_id: UUID) -> None: ...


class RedisBookingStateStore:
    """Store typed booking state under a Redis key separate from RAG history."""

    def __init__(self, client: Redis, ttl_seconds: int) -> None:
        self._client = client
        self._ttl_seconds = ttl_seconds

    async def get_state(self, conversation_id: UUID) -> BookingConversationState | None:
        key = self._key(conversation_id)
        try:
            value = await self._client.get(key)
            if value is None:
                return None
            try:
                return BookingConversationState.model_validate_json(value)
            except (ValueError, TypeError):
                logger.warning(
                    "Discarding malformed booking state for %s", conversation_id
                )
                await self._client.delete(key)
                return None
        except RedisError as exc:
            raise BookingStateStoreError("Could not load booking state") from exc

    async def save_state(
        self,
        conversation_id: UUID,
        state: BookingConversationState,
    ) -> None:
        try:
            await self._client.set(
                self._key(conversation_id),
                state.model_dump_json(),
                ex=self._ttl_seconds,
            )
        except RedisError as exc:
            raise BookingStateStoreError("Could not save booking state") from exc

    async def clear_state(self, conversation_id: UUID) -> None:
        try:
            await self._client.delete(self._key(conversation_id))
        except RedisError as exc:
            raise BookingStateStoreError("Could not clear booking state") from exc

    @staticmethod
    def _key(conversation_id: UUID) -> str:
        return f"conversation:{conversation_id}:booking"
