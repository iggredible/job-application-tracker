from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, enum_type
from app.models.resume import ReviewStatus


class StoryBulletDraft(Base):
    """Resume bullets written from the base resume and the storybank for one posting. Every row
    starts as a draft; only the user's approve or reject changes the status."""

    __tablename__ = "story_bullet_drafts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    posting: Mapped[str] = mapped_column(Text)
    # Each: job_id, job, text, source_ids.
    bullets: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)  # [{bullet, source_id, message}]
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)  # a disagreement and the choice
    ai_call_id: Mapped[int] = mapped_column(ForeignKey("ai_calls.id"))
    status: Mapped[ReviewStatus] = mapped_column(
        enum_type(ReviewStatus, "review_status"),
        server_default=ReviewStatus.DRAFT.value,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
