from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.reading.models import ReadingBook, ReadingGloss, ReadingPage
from parlo.vocab.models import Word


async def _seed(db: AsyncSession) -> list[ReadingPage]:
    db.add_all(
        [
            ReadingBook(id="b-adv", gutenberg_id=3, title="Zeta", author="C", level="advanced"),
            ReadingBook(id="b-beg", gutenberg_id=1, title="Alpha", author="A", level="beginner"),
        ]
    )
    await db.flush()
    pages = [
        ReadingPage(
            book_id="b-beg",
            section=1,
            page=p,
            section_title="Chapter I",
            text=f"First paragraph {p}.\n\nSecond paragraph {p}.",
            content_hash=f"h{p}",
        )
        for p in (1, 2)
    ]
    db.add_all(pages)
    await db.commit()
    return pages


async def test_list_books_with_page_counts_without_login(client: AsyncClient, db: AsyncSession):
    await _seed(db)
    r = await client.get("/api/readings")
    assert r.status_code == 200
    assert r.json() == [
        {
            "id": "b-beg",
            "title": "Alpha",
            "author": "A",
            "level": "beginner",
            "gutenberg_id": 1,
            "pages": 2,
        },
        {
            "id": "b-adv",
            "title": "Zeta",
            "author": "C",
            "level": "advanced",
            "gutenberg_id": 3,
            "pages": 0,
        },
    ]


async def test_page_returns_paragraphs_glossary_and_credit(client: AsyncClient, db: AsyncSession):
    pages = await _seed(db)
    db.add(
        ReadingGloss(
            page_id=pages[0].id,
            form="running",
            lemma="run",
            pos="verb",
            meaning_pt="correr",
            word_id=None,
        )
    )
    await db.commit()
    r = await client.get("/api/readings/b-beg/pages/1")
    assert r.status_code == 200
    body = r.json()
    assert body["book"]["id"] == "b-beg"
    assert body["book"]["pages"] == 2
    assert body["page"] == 1
    assert body["total_pages"] == 2
    assert body["section_title"] == "Chapter I"
    assert body["paragraphs"] == ["First paragraph 1.", "Second paragraph 1."]
    assert body["glossary"] == {
        "running": {"lemma": "run", "pos": "verb", "meaning_pt": "correr", "word": None}
    }
    assert body["source_url"] == "https://www.gutenberg.org/ebooks/1"


async def test_glossary_includes_dataset_word_when_linked(client: AsyncClient, db: AsyncSession):
    pages = await _seed(db)
    word = Word(
        word="run",
        ipa="/rʌn/",
        level="beginner",
        categories=[],
        definition="to move fast",
        examples=[],
        usage_notes="",
        collocations=[],
    )
    db.add(word)
    await db.flush()
    db.add(
        ReadingGloss(
            page_id=pages[0].id,
            form="ran",
            lemma="run",
            pos="verb",
            meaning_pt="correr",
            word_id=word.id,
        )
    )
    await db.commit()
    body = (await client.get("/api/readings/b-beg/pages/1")).json()
    assert body["glossary"]["ran"]["word"] == {
        "ipa": "/rʌn/",
        "level": "beginner",
        "definition": "to move fast",
    }


async def test_page_zero_and_past_end_and_unknown_book_404(client: AsyncClient, db: AsyncSession):
    await _seed(db)
    for url in (
        "/api/readings/b-beg/pages/0",
        "/api/readings/b-beg/pages/3",
        "/api/readings/nope/pages/1",
    ):
        r = await client.get(url)
        assert r.status_code == 404, url
        assert r.json() == {"detail": {"code": "page_not_found"}}


async def test_page_without_glossary_returns_empty_map(client: AsyncClient, db: AsyncSession):
    await _seed(db)
    body = (await client.get("/api/readings/b-beg/pages/2")).json()
    assert body["glossary"] == {}
    assert body["paragraphs"] == ["First paragraph 2.", "Second paragraph 2."]


async def test_cache_control_header(client: AsyncClient, db: AsyncSession):
    await _seed(db)
    for url in ("/api/readings", "/api/readings/b-beg/pages/1"):
        r = await client.get(url)
        assert r.headers["cache-control"] == "public, max-age=3600", url
