"""LLM-assisted interview booking conversation and confirmation workflow."""

import logging
import re
from datetime import UTC, date, datetime, time
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    TypeAdapter,
    field_validator,
)

from app.models.interview_booking import InterviewBooking
from app.schemas.bookings import (
    BookingConversationState,
    BookingDetails,
    BookingExtraction,
    BookingInfo,
    BookingStatus,
    BookingTurn,
)
from app.schemas.chat import ConversationMessage
from app.services.booking_state_store import BookingStateStore, BookingStateStoreError

logger = logging.getLogger(__name__)

_EMAIL_ADAPTER = TypeAdapter(EmailStr)
_DATE_ADAPTER = TypeAdapter(date)
_TIME_ADAPTER = TypeAdapter(time)


class BookingFieldExtractor(Protocol):
    """LLM extraction operation used by the booking workflow."""

    async def extract_booking_fields(
        self,
        *,
        user_message: str,
        history: list[ConversationMessage],
        existing_fields: dict[str, str | None],
        current_date: date,
        timezone_name: str,
        booking_active: bool,
    ) -> BookingExtraction: ...


class BookingRepositoryPort(Protocol):
    """Persistence operations required for confirmation and idempotency."""

    async def get_by_conversation_id(
        self,
        conversation_id: UUID,
    ) -> InterviewBooking | None: ...

    async def create_once(
        self,
        *,
        conversation_id: UUID,
        details: BookingDetails,
        scheduled_at: datetime,
        timezone_name: str,
    ) -> tuple[InterviewBooking, bool]: ...


class BookingConversationError(RuntimeError):
    """Raised when an active booking cannot be safely processed."""


class _CandidateName(BaseModel):
    value: str = Field(min_length=1, max_length=200)

    @field_validator("value")
    @classmethod
    def strip_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("candidate name cannot be blank")
        return normalized


class BookingConversationService:
    """Collect fields one at a time and save only after explicit confirmation."""

    def __init__(
        self,
        *,
        state_store: BookingStateStore,
        extractor: BookingFieldExtractor,
        repository: BookingRepositoryPort,
        timezone_name: str,
    ) -> None:
        self._state_store = state_store
        self._extractor = extractor
        self._repository = repository
        self._timezone_name = timezone_name
        self._zone = ZoneInfo(timezone_name)

    async def handle_message(
        self,
        *,
        conversation_id: UUID,
        message: str,
        history: list[ConversationMessage],
    ) -> BookingTurn | None:
        """Handle an active booking or claim a new booking-intent message."""
        try:
            state = await self._state_store.get_state(conversation_id)
        except BookingStateStoreError:
            raise
        except Exception as exc:
            raise BookingStateStoreError("Could not load booking state") from exc

        if state is not None and state.status == BookingStatus.CONFIRMED:
            if not is_explicit_confirmation(message):
                return None
            try:
                booking = await self._get_existing(conversation_id)
            except Exception as exc:
                raise BookingConversationError(
                    "Could not load the confirmed booking"
                ) from exc
            if booking is None:
                raise BookingConversationError(
                    "Confirmed booking state has no persistent booking"
                )
            return BookingTurn(
                answer=(
                    "This booking is already confirmed. "
                    f"Booking ID: {booking.id}."
                ),
                booking=BookingInfo.model_validate(booking),
            )

        now = datetime.now(self._zone)
        if (
            state is not None
            and state.status == BookingStatus.AWAITING_CONFIRMATION
            and is_explicit_confirmation(message)
        ):
            invalid_schedule = _past_schedule_field(state, now)
            if invalid_schedule is not None:
                if invalid_schedule == "preferred_date":
                    state.preferred_date = None
                else:
                    state.preferred_time = None
                state.status = BookingStatus.COLLECTING
                await self._save_state(conversation_id, state)
                return BookingTurn(answer=_past_schedule_prompt(invalid_schedule))
            return await self._confirm(conversation_id, state, now)

        if state is not None and is_cancellation(message):
            await self._clear_state(conversation_id)
            return BookingTurn(
                answer="The interview booking request has been cancelled."
            )

        try:
            extraction = await self._extractor.extract_booking_fields(
                user_message=message,
                history=history,
                existing_fields=_state_fields(state),
                current_date=now.date(),
                timezone_name=self._timezone_name,
                booking_active=state is not None,
            )
        except Exception as exc:
            if state is None:
                # A booking detector outage should not prevent ordinary RAG requests.
                logger.warning("Booking intent detection failed; continuing to RAG")
                return None
            raise BookingConversationError(
                "Could not process the active booking conversation"
            ) from exc

        has_booking_field = any(
            (
                extraction.candidate_name,
                extraction.email_address,
                extraction.preferred_date,
                extraction.preferred_time,
            )
        )
        if (
            state is not None
            and not extraction.booking_intent
            and not has_booking_field
        ):
            return None

        if state is None:
            if not extraction.booking_intent:
                return None
            try:
                existing = await self._get_existing(conversation_id)
            except Exception as exc:
                raise BookingConversationError(
                    "Could not check for an existing booking"
                ) from exc
            if existing is not None:
                confirmed_state = BookingConversationState(
                    status=BookingStatus.CONFIRMED,
                    candidate_name=existing.candidate_name,
                    email_address=existing.candidate_email,
                    preferred_date=existing.scheduled_at.astimezone(
                        self._zone
                    ).date(),
                    preferred_time=existing.scheduled_at.astimezone(
                        self._zone
                    ).time().replace(tzinfo=None),
                    booking_id=existing.id,
                )
                await self._save_state(conversation_id, confirmed_state)
                return BookingTurn(
                    answer=(
                        "This booking is already confirmed. "
                        f"Booking ID: {existing.id}."
                    ),
                    booking=BookingInfo.model_validate(existing),
                )
            state = BookingConversationState()

        state, invalid_field = _merge_extracted_fields(state, extraction)
        state.status = BookingStatus.COLLECTING
        if invalid_field is not None:
            await self._save_state(conversation_id, state)
            return BookingTurn(answer=_invalid_field_prompt(invalid_field))

        invalid_schedule = _past_schedule_field(state, now)
        if invalid_schedule is not None:
            if invalid_schedule == "preferred_date":
                state.preferred_date = None
            else:
                state.preferred_time = None
            await self._save_state(conversation_id, state)
            return BookingTurn(answer=_past_schedule_prompt(invalid_schedule))

        missing = _first_missing_field(state)
        if missing is not None:
            await self._save_state(conversation_id, state)
            return BookingTurn(answer=_missing_field_prompt(missing))

        state.status = BookingStatus.AWAITING_CONFIRMATION
        await self._save_state(conversation_id, state)
        return BookingTurn(answer=_confirmation_prompt(state, self._timezone_name))

    async def _confirm(
        self,
        conversation_id: UUID,
        state: BookingConversationState,
        now: datetime,
    ) -> BookingTurn:
        try:
            details = BookingDetails.model_validate(
                {
                    "candidate_name": state.candidate_name,
                    "email_address": state.email_address,
                    "preferred_date": state.preferred_date,
                    "preferred_time": state.preferred_time,
                },
                context={"timezone": self._timezone_name, "now": now},
            )
            local_datetime = datetime.combine(
                details.preferred_date,
                details.preferred_time,
                tzinfo=self._zone,
            )
            booking, created = await self._repository.create_once(
                conversation_id=conversation_id,
                details=details,
                scheduled_at=local_datetime.astimezone(UTC),
                timezone_name=self._timezone_name,
            )
        except Exception as exc:
            raise BookingConversationError(
                "Could not confirm interview booking"
            ) from exc

        state.status = BookingStatus.CONFIRMED
        state.booking_id = booking.id
        await self._save_state(conversation_id, state)
        prefix = "Interview booked" if created else "This booking was already confirmed"
        return BookingTurn(
            answer=f"{prefix}. Booking ID: {booking.id}.",
            booking=BookingInfo.model_validate(booking),
        )

    async def _get_existing(self, conversation_id: UUID) -> InterviewBooking | None:
        return await self._repository.get_by_conversation_id(conversation_id)

    async def _save_state(
        self,
        conversation_id: UUID,
        state: BookingConversationState,
    ) -> None:
        try:
            await self._state_store.save_state(conversation_id, state)
        except BookingStateStoreError:
            raise
        except Exception as exc:
            raise BookingStateStoreError("Could not save booking state") from exc

    async def _clear_state(self, conversation_id: UUID) -> None:
        try:
            await self._state_store.clear_state(conversation_id)
        except BookingStateStoreError:
            raise
        except Exception as exc:
            raise BookingStateStoreError("Could not clear booking state") from exc


def is_explicit_confirmation(message: str) -> bool:
    """Recognize clear affirmative confirmations without trusting model guesses."""
    normalized = re.sub(r"[^a-z0-9' ]", "", message.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized in {
        "yes",
        "yes please",
        "i confirm",
        "confirm",
        "confirm booking",
        "looks good",
        "that's correct",
        "that is correct",
        "go ahead",
        "book it",
        "proceed",
    }


def is_cancellation(message: str) -> bool:
    """Recognize explicit cancellation phrases during an unfinished booking."""
    normalized = re.sub(r"[^a-z0-9' ]", "", message.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized in {
        "no",
        "no thanks",
        "cancel",
        "cancel booking",
        "cancel it",
        "don't book",
        "do not book",
    }


def _state_fields(
    state: BookingConversationState | None,
) -> dict[str, str | None]:
    if state is None:
        return {
            "candidate_name": None,
            "email_address": None,
            "preferred_date": None,
            "preferred_time": None,
        }
    fields = state.model_dump(mode="json", exclude={"status", "booking_id"})
    return fields


def _merge_extracted_fields(
    state: BookingConversationState,
    extraction: BookingExtraction,
) -> tuple[BookingConversationState, str | None]:
    updates: dict[str, object] = {}
    candidates = (
        ("candidate_name", extraction.candidate_name, _validate_name),
        ("email_address", extraction.email_address, _validate_email),
        ("preferred_date", extraction.preferred_date, _validate_date),
        ("preferred_time", extraction.preferred_time, _validate_time),
    )
    invalid_field: str | None = None
    for field_name, raw_value, validator in candidates:
        if raw_value is None:
            continue
        try:
            updates[field_name] = validator(raw_value)
        except (ValueError, TypeError):
            updates[field_name] = None
            if invalid_field is None:
                invalid_field = field_name
    return state.model_copy(update=updates), invalid_field


def _validate_name(value: str) -> str:
    return _CandidateName(value=value).value


def _validate_email(value: str) -> EmailStr:
    return _EMAIL_ADAPTER.validate_python(value)


def _validate_date(value: str) -> date:
    return _DATE_ADAPTER.validate_python(value)


def _validate_time(value: str) -> time:
    result = _TIME_ADAPTER.validate_python(value)
    if result.tzinfo is not None:
        raise ValueError("time must be expressed in the configured booking timezone")
    return result


def _first_missing_field(state: BookingConversationState) -> str | None:
    for field_name in (
        "candidate_name",
        "email_address",
        "preferred_date",
        "preferred_time",
    ):
        if getattr(state, field_name) is None:
            return field_name
    return None


def _past_schedule_field(
    state: BookingConversationState,
    now: datetime,
) -> str | None:
    if state.preferred_date is None:
        return None
    local_now = now if now.tzinfo else now.replace(tzinfo=UTC)
    if state.preferred_date < local_now.date():
        return "preferred_date"
    if (
        state.preferred_date == local_now.date()
        and state.preferred_time is not None
        and state.preferred_time <= local_now.time().replace(tzinfo=None)
    ):
        return "preferred_time"
    return None


def _invalid_field_prompt(field_name: str) -> str:
    prompts = {
        "candidate_name": "Please provide a valid candidate name.",
        "email_address": (
            "That email address is invalid. Please enter a valid email address."
        ),
        "preferred_date": (
            "That date is invalid. Please provide a future date in YYYY-MM-DD format."
        ),
        "preferred_time": "That time is invalid. Please provide a time like 14:30.",
    }
    return prompts[field_name]


def _past_schedule_prompt(field_name: str) -> str:
    if field_name == "preferred_date":
        return "That date has already passed. Please provide a future interview date."
    return "That time has already passed. Please provide a future interview time."


def _missing_field_prompt(field_name: str) -> str:
    prompts = {
        "candidate_name": "What is the candidate's name?",
        "email_address": "What email address should I use for the candidate?",
        "preferred_date": "What future date would you prefer for the interview?",
        "preferred_time": (
            "What time would you prefer? Please use the configured booking timezone."
        ),
    }
    return prompts[field_name]


def _confirmation_prompt(
    state: BookingConversationState,
    timezone_name: str,
) -> str:
    return (
        "Please confirm this interview booking: "
        f"{state.candidate_name}, {state.email_address}, "
        f"{state.preferred_date.isoformat()} at "
        f"{state.preferred_time.strftime('%H:%M')} ({timezone_name}). "
        "Reply 'confirm' to save it or 'cancel' to discard it."
    )
