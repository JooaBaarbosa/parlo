from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from parlo.db import Base


class ReadingBook(Base):
    __tablename__ = "reading_books"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    gutenberg_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)  # beginner | intermediate | advanced


class ReadingPage(Base):
    __tablename__ = "reading_pages"
    __table_args__ = (UniqueConstraint("book_id", "section", "page"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[str] = mapped_column(ForeignKey("reading_books.id", ondelete="CASCADE"))
    section: Mapped[int] = mapped_column(Integer)
    page: Mapped[int] = mapped_column(Integer)
    section_title: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)  # paragraphs joined by a blank line
    content_hash: Mapped[str] = mapped_column(Text)  # sha256 hex of `text`
    # Set once the glossary job has handled the page, even when it ended with no entries.
    glossed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReadingGloss(Base):
    __tablename__ = "reading_glosses"

    page_id: Mapped[int] = mapped_column(
        ForeignKey("reading_pages.id", ondelete="CASCADE"), primary_key=True
    )
    form: Mapped[str] = mapped_column(Text, primary_key=True)
    lemma: Mapped[str] = mapped_column(Text)
    pos: Mapped[str] = mapped_column(Text)
    meaning_pt: Mapped[str] = mapped_column(Text)
    word_id: Mapped[int | None] = mapped_column(ForeignKey("words.id"), nullable=True)
