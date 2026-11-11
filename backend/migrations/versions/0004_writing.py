"""writing sessions: items and attempts

Revision ID: 0004_writing
Revises: 0003_login_failures_and_indexes
Create Date: 2026-11-11
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_writing"
down_revision = "0003_login_failures_and_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("kind", sa.Text(), nullable=False, server_default="conversation"),
    )
    op.create_table(
        "writing_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("word_id", sa.Integer(), sa.ForeignKey("words.id"), nullable=True),
        sa.UniqueConstraint("session_id", "position"),
    )
    op.create_table(
        "writing_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "item_id",
            sa.Integer(),
            sa.ForeignKey("writing_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt", sa.SmallInteger(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("feedback", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("item_id", "attempt"),
        sa.CheckConstraint("attempt IN (1, 2)", name="ck_writing_attempts_attempt"),
    )


def downgrade() -> None:
    op.drop_table("writing_attempts")
    op.drop_table("writing_items")
    op.drop_column("sessions", "kind")
