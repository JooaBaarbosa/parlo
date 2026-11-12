from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo import cli
from parlo.reading import repository as repo
from parlo.reading.catalog import BookEntry, load_catalog
from parlo.reading.gutenberg import GutenbergFormatError
from parlo.reading.importer import ImportResult, fetch_book, import_book, import_catalog
from parlo.reading.models import ReadingBook, ReadingGloss, ReadingPage

READINGS = Path(__file__).parent / "data" / "readings"
REAL_CATALOG = Path(__file__).parents[1] / "readings.yaml"


def _entries() -> dict[str, BookEntry]:
    return {e.id: e for e in load_catalog(READINGS / "readings.yaml")}


def _raw(gutenberg_id: int) -> str:
    return (READINGS / f"pg{gutenberg_id}.txt").read_text(encoding="utf-8")


async def _pages(db: AsyncSession, book_id: str) -> list[ReadingPage]:
    result = await db.execute(
        select(ReadingPage)
        .where(ReadingPage.book_id == book_id)
        .order_by(ReadingPage.section, ReadingPage.page)
        .execution_options(populate_existing=True)
    )
    return list(result.scalars())


async def _add_gloss(db: AsyncSession, page_id: int, form: str) -> None:
    db.add(ReadingGloss(page_id=page_id, form=form, lemma=form, pos="verbo", meaning_pt="teste"))
    await db.commit()


async def _gloss_forms(db: AsyncSession) -> set[tuple[int, str]]:
    result = await db.execute(select(ReadingGloss.page_id, ReadingGloss.form))
    return {(page_id, form) for page_id, form in result}


def _write_catalog(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "readings.yaml"
    path.write_text(body, encoding="utf-8")
    return path


_BOOK = """
- id: {id}
  gutenberg_id: 1
  title: T
  author: A
  level: beginner
  section_pattern: '{pattern}'
  max_sections: 3
"""


def test_load_catalog_rejects_duplicate_and_bad_pattern(tmp_path: Path) -> None:
    ok = _BOOK.format(id="a", pattern="^CHAPTER")
    with pytest.raises(ValueError, match="a"):
        load_catalog(_write_catalog(tmp_path, ok + ok))
    with pytest.raises(ValueError):
        load_catalog(_write_catalog(tmp_path, _BOOK.format(id="b", pattern="^CHAPTER [")))
    with pytest.raises(ValueError):
        load_catalog(_write_catalog(tmp_path, ok.replace("max_sections: 3", "max_sections: 0")))
    assert [e.id for e in load_catalog(_write_catalog(tmp_path, ok))] == ["a"]


def test_real_catalog_has_nine_books_three_per_level() -> None:
    entries = load_catalog(REAL_CATALOG)
    assert len(entries) == 9
    assert Counter(e.level for e in entries) == {"beginner": 3, "intermediate": 3, "advanced": 3}
    assert {e.gutenberg_id for e in entries} == {19994, 2591, 1597, 11, 16, 1661, 46, 1342, 174}
    assert all(e.max_sections == 3 for e in entries)


async def test_import_book_creates_pages_in_order(db: AsyncSession) -> None:
    entry = _entries()["two-fables"]
    result = await import_book(db, entry, _raw(90002))
    assert result == ImportResult(pages=3, changed=3, removed=0)

    book = await db.get(ReadingBook, "two-fables")
    assert book is not None
    assert (book.gutenberg_id, book.title, book.author, book.level) == (
        90002,
        "Two Fables",
        "John Sample",
        "intermediate",
    )
    pages = await _pages(db, "two-fables")
    assert [(p.section, p.page) for p in pages] == [(0, 0), (0, 1), (1, 0)]
    assert [p.section_title for p in pages] == [
        "FABLE I. THE FOX AND THE CROW",
        "FABLE I. THE FOX AND THE CROW",
        "FABLE II. THE ANT AND THE GRASSHOPPER",
    ]
    assert pages[0].text.startswith("A crow was sitting on the branch")
    assert "\n\n" in pages[0].text
    assert pages[1].text.startswith("So the crow opened her beak")
    assert pages[2].text.endswith("a time for play.")
    assert all(len(p.content_hash) == 64 for p in pages)


async def test_import_title_mismatch_rejected(db: AsyncSession) -> None:
    entry = _entries()["small-tale"].model_copy(update={"title": "A Different Book"})
    with pytest.raises(GutenbergFormatError):
        await import_book(db, entry, _raw(90001))
    assert await db.get(ReadingBook, "small-tale") is None


async def test_reimport_same_text_keeps_glosses(db: AsyncSession) -> None:
    entry = _entries()["small-tale"]
    await import_book(db, entry, _raw(90001))
    pages = await _pages(db, "small-tale")
    await _add_gloss(db, pages[0].id, "harbour")

    result = await import_book(db, entry, _raw(90001))

    assert result == ImportResult(pages=3, changed=0, removed=0)
    assert [p.id for p in await _pages(db, "small-tale")] == [p.id for p in pages]
    assert await _gloss_forms(db) == {(pages[0].id, "harbour")}


async def test_reimport_changed_page_drops_its_glosses_only(db: AsyncSession) -> None:
    entry = _entries()["small-tale"]
    await import_book(db, entry, _raw(90001))
    pages = await _pages(db, "small-tale")
    await _add_gloss(db, pages[0].id, "harbour")
    await _add_gloss(db, pages[1].id, "noon")
    old_hash = pages[1].content_hash

    changed_raw = _raw(90001).replace("By noon the sun", "By midday the sun")
    result = await import_book(db, entry, changed_raw)

    assert result == ImportResult(pages=3, changed=1, removed=0)
    after = await _pages(db, "small-tale")
    assert after[1].id == pages[1].id
    assert after[1].text.startswith("By midday the sun")
    assert after[1].content_hash != old_hash
    assert await _gloss_forms(db) == {(pages[0].id, "harbour")}


async def test_reimport_with_fewer_sections_removes_old_pages(db: AsyncSession) -> None:
    entry = _entries()["small-tale"]
    await import_book(db, entry, _raw(90001))
    pages = await _pages(db, "small-tale")
    await _add_gloss(db, pages[2].id, "evening")

    result = await import_book(db, entry.model_copy(update={"max_sections": 2}), _raw(90001))

    assert result == ImportResult(pages=2, changed=0, removed=1)
    assert [(p.section, p.page) for p in await _pages(db, "small-tale")] == [(0, 0), (1, 0)]
    assert await _gloss_forms(db) == set()


async def test_import_catalog_continues_after_failure(db: AsyncSession) -> None:
    entries = _entries()
    bad = entries["small-tale"].model_copy(update={"title": "Not This Book"})
    results = await import_catalog(
        db, [bad, entries["two-fables"]], source_dir=READINGS, client=None
    )

    assert isinstance(results["small-tale"], GutenbergFormatError)
    assert results["two-fables"] == ImportResult(pages=3, changed=3, removed=0)
    assert len(await _pages(db, "two-fables")) == 3
    assert await db.get(ReadingBook, "small-tale") is None


async def test_fetch_book_uses_user_agent_and_url() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path.endswith("/pg404.txt"):
            return httpx2.Response(404)
        return httpx2.Response(200, text=_raw(90001))

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        text = await fetch_book(client, 11)
        with pytest.raises(httpx2.HTTPStatusError):
            await fetch_book(client, 404)

    assert text == _raw(90001)
    assert str(seen[0].url) == "https://www.gutenberg.org/cache/epub/11/pg11.txt"
    assert seen[0].headers["User-Agent"] == "Parlo/0.1 (estudo pessoal de ingles)"


async def test_import_catalog_downloads_with_pause_between_books(db: AsyncSession) -> None:
    pauses: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        pauses.append(seconds)

    def handler(request: httpx2.Request) -> httpx2.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        return httpx2.Response(200, text=(READINGS / name).read_text(encoding="utf-8"))

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as client:
        results = await import_catalog(
            db, list(_entries().values()), source_dir=None, client=client, sleep=fake_sleep
        )

    assert all(isinstance(r, ImportResult) for r in results.values())
    assert pauses == [2]


async def test_import_catalog_from_source_dir_never_sleeps(db: AsyncSession) -> None:
    pauses: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        pauses.append(seconds)

    results = await import_catalog(
        db, list(_entries().values()), source_dir=READINGS, client=None, sleep=fake_sleep
    )

    assert results == {
        "small-tale": ImportResult(pages=3, changed=3, removed=0),
        "two-fables": ImportResult(pages=3, changed=3, removed=0),
    }
    assert pauses == []


async def test_list_books_counts_pages_by_level(db: AsyncSession) -> None:
    await import_catalog(db, list(_entries().values()), source_dir=READINGS, client=None)
    books = await repo.list_books(db)
    assert [(b.id, total) for b, total in books] == [("small-tale", 3), ("two-fables", 3)]


async def test_get_page_numbering_and_total(db: AsyncSession) -> None:
    await import_book(db, _entries()["two-fables"], _raw(90002))

    found = [await repo.get_page(db, "two-fables", n) for n in (1, 2, 3)]

    assert all(f is not None for f in found)
    assert [(f[0].section, f[0].page) for f in found if f] == [(0, 0), (0, 1), (1, 0)]
    assert {f[1] for f in found if f} == {3}


async def test_get_page_out_of_range_is_none(db: AsyncSession) -> None:
    await import_book(db, _entries()["two-fables"], _raw(90002))

    assert await repo.get_page(db, "two-fables", 0) is None
    assert await repo.get_page(db, "two-fables", 4) is None
    assert await repo.get_page(db, "missing", 1) is None


async def test_glosses_and_pages_without_glossary(db: AsyncSession) -> None:
    await import_book(db, _entries()["small-tale"], _raw(90001))
    pages = await _pages(db, "small-tale")
    await _add_gloss(db, pages[0].id, "harbour")
    pages[0].glossed_at = datetime.now(UTC)
    await db.commit()

    glosses = await repo.list_glosses(db, pages[0].id)
    assert [(g.form, word) for g, word in glosses] == [("harbour", None)]
    assert [p.id for p in await repo.pages_without_glossary(db)] == [p.id for p in pages[1:]]


def test_cli_reports_each_book_and_exits_1_on_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_import(
        catalog: Path, source_dir: Path | None
    ) -> dict[str, ImportResult | Exception]:
        return {"alice": ImportResult(pages=9, changed=9, removed=0), "peter": KeyError("x")}

    monkeypatch.setattr(cli, "_import_readings", fake_import)
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["import-readings", "--catalog", str(READINGS / "readings.yaml")])

    assert exit_info.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        "alice: 9 páginas (9 novas ou alteradas, 0 removidas)",
        "peter: ERRO KeyError: 'x'",
    ]


def test_cli_exits_0_when_every_book_imports(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def fake_import(
        catalog: Path, source_dir: Path | None
    ) -> dict[str, ImportResult | Exception]:
        return {"alice": ImportResult(pages=9, changed=0, removed=1)}

    monkeypatch.setattr(cli, "_import_readings", fake_import)
    cli.main(["import-readings"])

    assert capsys.readouterr().out == "alice: 9 páginas (0 novas ou alteradas, 1 removidas)\n"


async def test_reimport_changed_page_returns_to_the_gloss_queue(db: AsyncSession) -> None:
    entry = _entries()["small-tale"]
    await import_book(db, entry, _raw(90001))
    pages = await _pages(db, "small-tale")
    for page in pages:
        page.glossed_at = datetime.now(UTC)
    await db.commit()
    assert await repo.pages_without_glossary(db) == []

    await import_book(db, entry, _raw(90001).replace("By noon the sun", "By midday the sun"))

    assert [p.id for p in await repo.pages_without_glossary(db)] == [pages[1].id]
