"""login failures and indexes

Revision ID: 0003_login_failures_and_indexes
Revises: 0002_sessions
Create Date: 2026-11-10
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_login_failures_and_indexes"
down_revision = "0002_sessions"
branch_labels = None
depends_on = None

# (index name, table, columns)
_INDEXES = [
    ("ix_llm_usage_owner_kind_created_at", "llm_usage", ["owner_kind", "created_at"]),
    ("ix_llm_usage_session_id", "llm_usage", ["session_id"]),
    ("ix_sessions_visitor_id", "sessions", ["visitor_id"]),
    ("ix_visitors_ip_created_at", "visitors", ["ip", "created_at"]),
    ("ix_login_failures_ip_created_at", "login_failures", ["ip", "created_at"]),
]


def upgrade() -> None:
    op.create_table(
        "login_failures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ip", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for name, table, _ in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
    op.drop_table("login_failures")
