"""reading: books, pages and glosses

Revision ID: 0005_reading
Revises: 0004_writing
Create Date: 2026-11-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_reading"
down_revision = "0004_writing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reading_books",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("gutenberg_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("author", sa.Text(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
    )
    op.create_table(
        "reading_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "book_id",
            sa.Text(),
            sa.ForeignKey("reading_books.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("section", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("section_title", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.UniqueConstraint("book_id", "section", "page"),
    )
    op.create_table(
        "reading_glosses",
        sa.Column(
            "page_id",
            sa.Integer(),
            sa.ForeignKey("reading_pages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("form", sa.Text(), primary_key=True),
        sa.Column("lemma", sa.Text(), nullable=False),
        sa.Column("pos", sa.Text(), nullable=False),
        sa.Column("meaning_pt", sa.Text(), nullable=False),
        sa.Column("word_id", sa.Integer(), sa.ForeignKey("words.id"), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("reading_glosses")
    op.drop_table("reading_pages")
    op.drop_table("reading_books")
