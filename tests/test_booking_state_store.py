"""Tests for Redis-backed booking state persistence."""

from uuid import UUID

import pytest

from app.schemas.bookings import BookingConversationState, BookingStatus
from app.services.booking_state_store import RedisBookingStateStore


class FakeRedis:
    def __init__(self) -> None:
        self.values = {}
        self.expirations = {}

    async def get(self, key):
        return self.values.get(key)

    async def set(self, key, value, ex):
        self.values[key] = value
        self.expirations[key] = ex

    async def delete(self, key):
        self.values.pop(key, None)


@pytest.mark.asyncio
async def test_booking_state_round_trips_with_expiration_and_can_be_cleared() -> None:
    redis = FakeRedis()
    store = RedisBookingStateStore(redis, ttl_seconds=1800)
    conversation_id = UUID("714628ed-72fb-44fe-a5d1-534cd17ce75a")
    state = BookingConversationState(
        status=BookingStatus.COLLECTING,
        candidate_name="Morgan Lee",
    )

    await store.save_state(conversation_id, state)
    restored = await store.get_state(conversation_id)
    key = f"conversation:{conversation_id}:booking"

    assert restored == state
    assert redis.expirations[key] == 1800
    await store.clear_state(conversation_id)
    assert await store.get_state(conversation_id) is None
