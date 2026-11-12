"""Download Gutenberg books and store them as pages."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx2
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.reading.catalog import BookEntry
from parlo.reading.gutenberg import GutenbergFormatError, header_title, strip_boilerplate
from parlo.reading.models import ReadingBook, ReadingGloss, ReadingPage
from parlo.reading.paging import paginate, split_sections

USER_AGENT = "Parlo/0.1 (estudo pessoal de ingles)"
DOWNLOAD_PAUSE_SECONDS = 2


@dataclass(frozen=True)
class ImportResult:
    pages: int
    changed: int
    removed: int


def book_url(gutenberg_id: int) -> str:
    return f"https://www.gutenberg.org/cache/epub/{gutenberg_id}/pg{gutenberg_id}.txt"


async def fetch_book(client: httpx2.AsyncClient, gutenberg_id: int) -> str:
    url = book_url(gutenberg_id)
    response = await client.get(url, headers={"User-Agent": USER_AGENT})
    if response.status_code != 200:
        raise httpx2.HTTPStatusError(
            f"HTTP {response.status_code} ao baixar {url}",
            request=response.request,
            response=response,
        )
    return response.text


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def import_book(db: AsyncSession, entry: BookEntry, raw: str) -> ImportResult:
    """Upsert the book and its pages; a page whose text changed loses its glossary."""
    title = header_title(raw)
    if not title.casefold().startswith(entry.title.casefold()):
        raise GutenbergFormatError(
            f"título não bate: esperado {entry.title!r}, encontrado {title!r}"
        )
    sections = split_sections(strip_boilerplate(raw), entry.section_pattern, entry.max_sections)

    book = {
        "gutenberg_id": entry.gutenberg_id,
        "title": entry.title,
        "author": entry.author,
        "level": entry.level,
    }
    stmt = insert(ReadingBook).values(id=entry.id, **book)
    await db.execute(stmt.on_conflict_do_update(index_elements=[ReadingBook.id], set_=book))

    existing = {
        (p.section, p.page): p
        for p in (
            await db.execute(select(ReadingPage).where(ReadingPage.book_id == entry.id))
        ).scalars()
    }
    pages = changed = 0
    for section_index, section in enumerate(sections):
        section_title = " ".join(section.title.split())
        for page_index, paragraphs in enumerate(paginate(section.paragraphs)):
            pages += 1
            text = "\n\n".join(paragraphs)
            content_hash = _content_hash(text)
            page = existing.pop((section_index, page_index), None)
            if page is None:
                db.add(
                    ReadingPage(
                        book_id=entry.id,
                        section=section_index,
                        page=page_index,
                        section_title=section_title,
                        text=text,
                        content_hash=content_hash,
                    )
                )
                changed += 1
                continue
            page.section_title = section_title
            if page.content_hash != content_hash:
                page.text = text
                page.content_hash = content_hash
                page.glossed_at = None
                await db.execute(delete(ReadingGloss).where(ReadingGloss.page_id == page.id))
                changed += 1

    if existing:
        stale = [p.id for p in existing.values()]
        await db.execute(delete(ReadingPage).where(ReadingPage.id.in_(stale)))
    await db.commit()
    return ImportResult(pages=pages, changed=changed, removed=len(existing))


async def import_catalog(
    db: AsyncSession,
    entries: Sequence[BookEntry],
    *,
    source_dir: Path | None,
    client: httpx2.AsyncClient | None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, ImportResult | Exception]:
    """Import every book; with `source_dir` read `pg{id}.txt` from it instead of downloading.

    A failure is recorded for that book and the others still run.
    """
    if source_dir is None and client is None:
        raise ValueError("informe source_dir ou client")
    results: dict[str, ImportResult | Exception] = {}
    for index, entry in enumerate(entries):
        try:
            if source_dir is not None:
                path = source_dir / f"pg{entry.gutenberg_id}.txt"
                raw = path.read_text(encoding="utf-8-sig")
            else:
                assert client is not None
                if index > 0:
                    await sleep(DOWNLOAD_PAUSE_SECONDS)
                raw = await fetch_book(client, entry.gutenberg_id)
            results[entry.id] = await import_book(db, entry, raw)
        except Exception as exc:  # one bad book must not stop the others
            await db.rollback()
            results[entry.id] = exc
    return results
