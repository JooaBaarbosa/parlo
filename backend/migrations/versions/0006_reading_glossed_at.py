"""reading: glossed_at marks pages already sent to the glossary job

Revision ID: 0006_reading_glossed_at
Revises: 0005_reading
Create Date: 2026-11-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_reading_glossed_at"
down_revision = "0005_reading"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reading_pages", sa.Column("glossed_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Pages that already have glosses were processed before this column existed.
    op.execute(
        "UPDATE reading_pages SET glossed_at = now() "
        "WHERE EXISTS (SELECT 1 FROM reading_glosses WHERE page_id = reading_pages.id)"
    )


def downgrade() -> None:
    op.drop_column("reading_pages", "glossed_at")
