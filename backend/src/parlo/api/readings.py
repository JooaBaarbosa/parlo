from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.api.schemas import BookOut, GlossOut, GlossWordOut, PageOut
from parlo.db import get_db
from parlo.reading import repository as repo
from parlo.reading.models import ReadingBook
from parlo.scenarios.loader import Level

router = APIRouter()

DbDep = Annotated[AsyncSession, Depends(get_db)]
_CACHE_CONTROL = "public, max-age=3600"


def _book_out(book: ReadingBook, pages: int) -> BookOut:
    return BookOut(
        id=book.id,
        title=book.title,
        author=book.author,
        level=cast(Level, book.level),
        gutenberg_id=book.gutenberg_id,
        pages=pages,
    )


@router.get("/api/readings")
async def list_readings(response: Response, db: DbDep) -> list[BookOut]:
    response.headers["Cache-Control"] = _CACHE_CONTROL
    return [_book_out(book, pages) for book, pages in await repo.list_books(db)]


@router.get("/api/readings/{book_id}/pages/{n}")
async def get_reading_page(book_id: str, n: int, response: Response, db: DbDep) -> PageOut:
    found = await repo.get_page(db, book_id, n)
    book = await db.get(ReadingBook, book_id)
    if found is None or book is None:
        raise HTTPException(status_code=404, detail={"code": "page_not_found"})
    page, total = found
    glossary = {
        gloss.form: GlossOut(
            lemma=gloss.lemma,
            pos=gloss.pos,
            meaning_pt=gloss.meaning_pt,
            word=(
                GlossWordOut(
                    ipa=word.ipa, level=cast(Level, word.level), definition=word.definition
                )
                if word is not None
                else None
            ),
        )
        for gloss, word in await repo.list_glosses(db, page.id)
    }
    response.headers["Cache-Control"] = _CACHE_CONTROL
    return PageOut(
        book=_book_out(book, total),
        page=n,
        total_pages=total,
        section_title=page.section_title,
        paragraphs=page.text.split("\n\n"),
        glossary=glossary,
        source_url=f"https://www.gutenberg.org/ebooks/{book.gutenberg_id}",
    )
