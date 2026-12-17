"""Validated interview booking data and conversation state schemas."""

from datetime import date, datetime, time
from enum import StrEnum
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)


class BookingExtraction(BaseModel):
    """Structured fields extracted by the LLM from the latest chat message."""

    model_config = ConfigDict(extra="forbid")

    booking_intent: bool
    candidate_name: str | None
    email_address: str | None
    preferred_date: str | None
    preferred_time: str | None


class BookingStatus(StrEnum):
    """Redis booking-conversation states."""

    COLLECTING = "collecting"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    CONFIRMED = "confirmed"


class BookingConversationState(BaseModel):
    """Validated booking fields kept independently from RAG message history."""

    status: BookingStatus = BookingStatus.COLLECTING
    candidate_name: str | None = Field(default=None, min_length=1, max_length=200)
    email_address: EmailStr | None = None
    preferred_date: date | None = None
    preferred_time: time | None = None
    booking_id: UUID | None = None

    @field_validator("candidate_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("candidate name cannot be blank")
        return normalized

    @field_validator("preferred_time")
    @classmethod
    def require_local_time(cls, value: time | None) -> time | None:
        if value is not None and value.tzinfo is not None:
            raise ValueError("preferred time should not include a timezone offset")
        return value


class BookingDetails(BaseModel):
    """Complete validated interview details, checked against the current time."""

    candidate_name: str = Field(min_length=1, max_length=200)
    email_address: EmailStr
    preferred_date: date
    preferred_time: time

    @field_validator("candidate_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("candidate name cannot be blank")
        return normalized

    @field_validator("preferred_time")
    @classmethod
    def require_local_time(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("preferred time should not include a timezone offset")
        return value

    @model_validator(mode="after")
    def reject_past_schedule(self, info: ValidationInfo) -> "BookingDetails":
        """Reject a preferred local date/time that has already passed."""
        context = info.context or {}
        timezone_name = context.get("timezone", "UTC")
        zone = ZoneInfo(timezone_name)
        now = context.get("now") or datetime.now(zone)
        if now.tzinfo is None:
            now = now.replace(tzinfo=zone)
        scheduled = datetime.combine(
            self.preferred_date,
            self.preferred_time,
            tzinfo=zone,
        )
        if scheduled <= now.astimezone(zone):
            raise ValueError("preferred date and time must be in the future")
        return self


class BookingInfo(BaseModel):
    """Confirmed booking returned to the chat client."""

    model_config = ConfigDict(from_attributes=True)

    booking_id: UUID = Field(validation_alias="id")
    candidate_name: str
    candidate_email: EmailStr
    scheduled_at: datetime
    timezone_name: str
    status: Literal["confirmed"]


class BookingTurn(BaseModel):
    """A booking-related chat reply and optional confirmed booking."""

    answer: str
    booking: BookingInfo | None = None
