"""Create confirmed interview bookings."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_interview_bookings"
down_revision: Union[str, None] = "0001_documents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create booking storage with a conversation-level idempotency constraint."""
    op.create_table(
        "interview_bookings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_name", sa.String(length=200), nullable=False),
        sa.Column("candidate_email", sa.String(length=320), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id",
            name="uq_booking_conversation_id",
        ),
    )
    op.create_index(
        "ix_interview_bookings_candidate_email",
        "interview_bookings",
        ["candidate_email"],
        unique=False,
    )
    op.create_index(
        "ix_interview_bookings_scheduled_at",
        "interview_bookings",
        ["scheduled_at"],
        unique=False,
    )


def downgrade() -> None:
    """Drop confirmed interview booking storage."""
    op.drop_index(
        "ix_interview_bookings_scheduled_at",
        table_name="interview_bookings",
    )
    op.drop_index(
        "ix_interview_bookings_candidate_email",
        table_name="interview_bookings",
    )
    op.drop_table("interview_bookings")
