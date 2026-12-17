"""PostgreSQL operations for confirmed interview bookings."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.interview_booking import InterviewBooking
from app.schemas.bookings import BookingDetails


class BookingRepository:
    """Persist confirmed bookings with conversation-level idempotency."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_conversation_id(
        self,
        conversation_id: UUID,
    ) -> InterviewBooking | None:
        """Return the booking already created for this conversation, if any."""
        result = await self._session.scalar(
            select(InterviewBooking).where(
                InterviewBooking.conversation_id == conversation_id
            )
        )
        return result

    async def create_once(
        self,
        *,
        conversation_id: UUID,
        details: BookingDetails,
        scheduled_at: datetime,
        timezone_name: str,
    ) -> tuple[InterviewBooking, bool]:
        """Create one booking or return the existing row for this conversation."""
        existing = await self.get_by_conversation_id(conversation_id)
        if existing is not None:
            return existing, False

        booking = InterviewBooking(
            conversation_id=conversation_id,
            candidate_name=details.candidate_name,
            candidate_email=str(details.email_address),
            scheduled_at=scheduled_at,
            timezone_name=timezone_name,
            status="confirmed",
        )
        self._session.add(booking)
        try:
            await self._session.commit()
            await self._session.refresh(booking)
        except IntegrityError:
            await self._session.rollback()
            existing = await self.get_by_conversation_id(conversation_id)
            if existing is None:
                raise
            return existing, False
        return booking, True
