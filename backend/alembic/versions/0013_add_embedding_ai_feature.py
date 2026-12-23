"""add the embedding value to ai_feature

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # IF NOT EXISTS: the value survives a downgrade, so upgrading again must not fail.
    op.execute("ALTER TYPE ai_feature ADD VALUE IF NOT EXISTS 'embedding'")


def downgrade() -> None:
    # PostgreSQL cannot drop an enum value, and ai_calls rows that use it are append-only.
    # Migration 0005's downgrade drops the whole type.
    pass
