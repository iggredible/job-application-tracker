"""create story_bullet_drafts and its ai_feature values

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # IF NOT EXISTS: the values survive a downgrade, so upgrading again must not fail.
    op.execute("ALTER TYPE ai_feature ADD VALUE IF NOT EXISTS 'story_disagreements'")
    op.execute("ALTER TYPE ai_feature ADD VALUE IF NOT EXISTS 'story_bullets'")
    status = postgresql.ENUM(name="review_status", create_type=False)  # from migration 0004
    op.create_table(
        "story_bullet_drafts",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("posting", sa.Text(), nullable=False),
        sa.Column("bullets", postgresql.JSONB(), nullable=False),
        sa.Column("flags", postgresql.JSONB(), nullable=False),
        sa.Column("decisions", postgresql.JSONB(), nullable=False),
        sa.Column("ai_call_id", sa.BigInteger(), sa.ForeignKey("ai_calls.id"), nullable=False),
        sa.Column("status", status, nullable=False, server_default="draft"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    # The ai_feature values stay: PostgreSQL cannot drop them, and ai_calls is append-only.
    op.drop_table("story_bullet_drafts")
