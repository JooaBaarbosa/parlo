from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.reading.models import ReadingBook, ReadingGloss, ReadingPage
from parlo.vocab.models import Word

_LEVEL_ORDER = case(
    (ReadingBook.level == "beginner", 0),
    (ReadingBook.level == "intermediate", 1),
    else_=2,
)


async def list_books(db: AsyncSession) -> list[tuple[ReadingBook, int]]:
    """Every book with its page count, ordered by level and title."""
    result = await db.execute(
        select(ReadingBook, func.count(ReadingPage.id))
        .outerjoin(ReadingPage, ReadingPage.book_id == ReadingBook.id)
        .group_by(ReadingBook.id)
        .order_by(_LEVEL_ORDER, ReadingBook.title)
    )
    return [(book, total) for book, total in result]


async def get_page(db: AsyncSession, book_id: str, n: int) -> tuple[ReadingPage, int] | None:
    """Page `n` of the book, counted from 1 in (section, page) order, and the total."""
    if n < 1:
        return None
    total = (
        await db.execute(
            select(func.count()).select_from(ReadingPage).where(ReadingPage.book_id == book_id)
        )
    ).scalar_one()
    if n > total:
        return None
    page = (
        await db.execute(
            select(ReadingPage)
            .where(ReadingPage.book_id == book_id)
            .order_by(ReadingPage.section, ReadingPage.page)
            .offset(n - 1)
            .limit(1)
        )
    ).scalar_one()
    return page, total


async def list_glosses(db: AsyncSession, page_id: int) -> list[tuple[ReadingGloss, Word | None]]:
    result = await db.execute(
        select(ReadingGloss, Word)
        .outerjoin(Word, Word.id == ReadingGloss.word_id)
        .where(ReadingGloss.page_id == page_id)
        .order_by(ReadingGloss.form)
    )
    return [(gloss, word) for gloss, word in result]


async def pages_without_glossary(db: AsyncSession) -> list[ReadingPage]:
    has_gloss = select(ReadingGloss.page_id).where(ReadingGloss.page_id == ReadingPage.id)
    result = await db.execute(
        select(ReadingPage)
        .where(~has_gloss.exists())
        .order_by(ReadingPage.book_id, ReadingPage.section, ReadingPage.page)
    )
    return list(result.scalars())
