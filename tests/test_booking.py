"""Tests for interview booking collection, validation, and confirmation."""

from datetime import date, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.schemas.bookings import (
    BookingConversationState,
    BookingExtraction,
    BookingStatus,
)
from app.services.booking import BookingConversationService
from app.schemas.chat import ConversationMessage


class FakeStateStore:
    def __init__(self) -> None:
        self.states: dict[UUID, BookingConversationState] = {}

    async def get_state(self, conversation_id: UUID):
        state = self.states.get(conversation_id)
        return state.model_copy(deep=True) if state else None

    async def save_state(self, conversation_id: UUID, state: BookingConversationState):
        self.states[conversation_id] = state.model_copy(deep=True)

    async def clear_state(self, conversation_id: UUID) -> None:
        self.states.pop(conversation_id, None)


class FakeExtractor:
    def __init__(self, results: list[BookingExtraction]) -> None:
        self.results = results
        self.calls = 0

    async def extract_booking_fields(self, **kwargs) -> BookingExtraction:
        result = self.results[self.calls]
        self.calls += 1
        return result


class FakeBookingRepository:
    def __init__(self) -> None:
        self.bookings = {}
        self.create_count = 0

    async def get_by_conversation_id(self, conversation_id: UUID):
        return self.bookings.get(conversation_id)

    async def create_once(
        self,
        *,
        conversation_id,
        details,
        scheduled_at,
        timezone_name,
    ):
        existing = self.bookings.get(conversation_id)
        if existing is not None:
            return existing, False
        booking = SimpleNamespace(
            id=UUID("49d7ff69-611c-4ead-bf7d-54c279f46da8"),
            candidate_name=details.candidate_name,
            candidate_email=str(details.email_address),
            scheduled_at=scheduled_at,
            timezone_name=timezone_name,
            status="confirmed",
        )
        self.bookings[conversation_id] = booking
        self.create_count += 1
        return booking, True


def extraction(
    *,
    intent: bool = True,
    name: str | None = None,
    email: str | None = None,
    preferred_date: str | None = None,
    preferred_time: str | None = None,
) -> BookingExtraction:
    return BookingExtraction(
        booking_intent=intent,
        candidate_name=name,
        email_address=email,
        preferred_date=preferred_date,
        preferred_time=preferred_time,
    )


def make_service(extractions: list[BookingExtraction]):
    state_store = FakeStateStore()
    repository = FakeBookingRepository()
    extractor_service = FakeExtractor(extractions)
    service = BookingConversationService(
        state_store=state_store,
        extractor=extractor_service,
        repository=repository,
        timezone_name="UTC",
    )
    return service, state_store, repository, extractor_service


@pytest.mark.asyncio
async def test_incomplete_booking_asks_only_for_next_missing_field() -> None:
    service, state_store, repository, _ = make_service(
        [
            extraction(name=" Morgan Lee "),
            extraction(email="morgan@example.com"),
        ]
    )
    conversation_id = UUID("60cde15e-f13a-43a2-9815-cba6ec29a8e0")

    first = await service.handle_message(
        conversation_id=conversation_id,
        message="I want to book an interview. My name is Morgan Lee.",
        history=[],
    )
    second = await service.handle_message(
        conversation_id=conversation_id,
        message="morgan@example.com",
        history=[ConversationMessage(role="assistant", content=first.answer)],
    )

    state = state_store.states[conversation_id]
    assert first.answer == "What email address should I use for the candidate?"
    assert second.answer == "What future date would you prefer for the interview?"
    assert state.candidate_name == "Morgan Lee"
    assert str(state.email_address) == "morgan@example.com"
    assert state.status == BookingStatus.COLLECTING
    assert repository.create_count == 0


@pytest.mark.asyncio
async def test_non_booking_question_can_return_to_rag_during_collection() -> None:
    service, state_store, repository, _ = make_service([extraction(intent=False)])
    conversation_id = UUID("714628ed-72fb-44fe-a5d1-534cd17ce75a")
    state_store.states[conversation_id] = BookingConversationState(
        candidate_name="Morgan Lee"
    )

    result = await service.handle_message(
        conversation_id=conversation_id,
        message="What does the uploaded document say about holidays?",
        history=[],
    )

    assert result is None
    assert state_store.states[conversation_id].candidate_name == "Morgan Lee"
    assert repository.create_count == 0


@pytest.mark.asyncio
async def test_invalid_email_is_rejected_and_not_saved() -> None:
    service, state_store, repository, _ = make_service(
        [
            extraction(
                name="Morgan Lee",
                email="invalid-email",
                preferred_date=(date.today() + timedelta(days=10)).isoformat(),
                preferred_time="14:30",
            )
        ]
    )
    conversation_id = UUID("478c5d8e-0407-4c06-9028-a2176c344cb8")

    result = await service.handle_message(
        conversation_id=conversation_id,
        message=(
            "Book an interview for Morgan Lee, invalid-email, "
            "next week at 2:30 PM."
        ),
        history=[],
    )

    assert "email address is invalid" in result.answer
    assert state_store.states[conversation_id].email_address is None
    assert repository.create_count == 0


@pytest.mark.asyncio
async def test_past_date_is_rejected_and_not_saved() -> None:
    service, state_store, repository, _ = make_service(
        [
            extraction(
                name="Morgan Lee",
                email="morgan@example.com",
                preferred_date=(date.today() - timedelta(days=1)).isoformat(),
                preferred_time="14:30",
            )
        ]
    )
    conversation_id = UUID("4c57f3ed-688f-44e4-a752-5cfe1de90f95")

    result = await service.handle_message(
        conversation_id=conversation_id,
        message="Book yesterday for Morgan Lee at morgan@example.com, 2:30 PM.",
        history=[],
    )

    assert "date has already passed" in result.answer
    assert state_store.states[conversation_id].preferred_date is None
    assert repository.create_count == 0


@pytest.mark.asyncio
async def test_booking_saves_only_after_confirmation_and_is_idempotent() -> None:
    future_date = date.today() + timedelta(days=14)
    service, state_store, repository, extractor_service = make_service(
        [
            extraction(
                name="Morgan Lee",
                email="morgan@example.com",
                preferred_date=future_date.isoformat(),
                preferred_time="14:30",
            )
        ]
    )
    conversation_id = UUID("964989cf-47c6-40f8-8e24-9c2cac769fb2")

    confirmation_request = await service.handle_message(
        conversation_id=conversation_id,
        message="Schedule Morgan Lee at morgan@example.com in two weeks at 2:30 PM.",
        history=[],
    )
    assert "Please confirm this interview booking" in confirmation_request.answer
    assert repository.create_count == 0
    assert (
        state_store.states[conversation_id].status
        == BookingStatus.AWAITING_CONFIRMATION
    )

    first_confirmation = await service.handle_message(
        conversation_id=conversation_id,
        message="confirm",
        history=[],
    )
    repeated_confirmation = await service.handle_message(
        conversation_id=conversation_id,
        message="yes",
        history=[],
    )

    assert repository.create_count == 1
    assert (
        first_confirmation.booking.booking_id
        == repeated_confirmation.booking.booking_id
    )
    assert first_confirmation.booking.scheduled_at.tzinfo is not None
    assert state_store.states[conversation_id].status == BookingStatus.CONFIRMED
    assert extractor_service.calls == 1
