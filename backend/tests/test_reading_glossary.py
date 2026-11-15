import asyncio
import string
from datetime import UTC, datetime
from decimal import Decimal
from itertools import product

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parlo import cli
from parlo.config import Settings
from parlo.db import make_session_factory
from parlo.llm.base import ChatMessage, LLMError, LLMInvalidOutput, Usage
from parlo.llm.fake import FakeLLM
from parlo.reading import repository as repo
from parlo.reading.glossary import (
    GLOSS_BATCH_SIZE,
    GLOSS_MAX_TOKENS,
    GlossEntry,
    PageGlossary,
    estimate_gloss_cost,
    gloss_messages,
    gloss_page,
)
from parlo.reading.models import ReadingBook, ReadingGloss, ReadingPage
from parlo.sessions.models import LLMUsage
from parlo.tutor.engine import demo_responder
from parlo.vocab.models import Word

TEXT = "The harbour was quiet. Don't wake the old sailor, said the harbour master."
TEXT_FORMS = ["harbour", "quiet", "wake", "old", "sailor", "said", "master"]


def _entry(form: str, meaning: str = "significado", lemma: str | None = None) -> GlossEntry:
    return GlossEntry(form=form, lemma=lemma or form, pos="substantivo", meaning_pt=meaning)


async def _page(db: AsyncSession, text: str = TEXT, *, number: int = 1) -> ReadingPage:
    if await db.get(ReadingBook, "b") is None:
        db.add(ReadingBook(id="b", gutenberg_id=1, title="T", author="A", level="beginner"))
        await db.commit()
    page = ReadingPage(
        book_id="b", section=1, page=number, section_title="S", text=text, content_hash=str(number)
    )
    db.add(page)
    await db.commit()
    return page


def _scripted(*outputs: list[GlossEntry] | Exception) -> FakeLLM:
    items: list[BaseModel | Exception] = [
        o if isinstance(o, Exception) else PageGlossary(entries=o) for o in outputs
    ]
    return FakeLLM(structured_responses=items)


async def _glosses(db: AsyncSession, page_id: int) -> dict[str, ReadingGloss]:
    result = await db.execute(
        select(ReadingGloss)
        .where(ReadingGloss.page_id == page_id)
        .execution_options(populate_existing=True)
    )
    return {g.form: g for g in result.scalars()}


async def test_gloss_page_saves_entries_and_usage(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    llm = _scripted([_entry("harbour", "porto"), _entry("sailor", "marinheiro")])

    saved = await gloss_page(db, llm, settings, page)

    assert saved == 2
    glosses = await _glosses(db, page.id)
    assert {f: g.meaning_pt for f, g in glosses.items()} == {
        "harbour": "porto",
        "sailor": "marinheiro",
    }
    assert llm.calls[0]["model"] == settings.gloss_model
    usage = (await db.execute(select(LLMUsage))).scalars().all()
    assert len(usage) == 1
    assert usage[0].session_id is None
    assert usage[0].owner_kind == "owner"
    assert usage[0].model == settings.gloss_model
    assert usage[0].estimated_cost > 0


async def test_extra_and_duplicate_forms_dropped(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    llm = _scripted(
        [_entry("harbour", "porto"), _entry("Harbour", "outra"), _entry("elephant"), _entry("the")]
    )

    assert await gloss_page(db, llm, settings, page) == 1
    glosses = await _glosses(db, page.id)
    assert list(glosses) == ["harbour"]
    assert glosses["harbour"].meaning_pt == "porto"


async def test_missing_forms_left_without_gloss(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)

    assert await gloss_page(db, _scripted([_entry("harbour")]), settings, page) == 1
    assert list(await _glosses(db, page.id)) == ["harbour"]


async def test_long_meaning_truncated_to_60(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)

    await gloss_page(db, _scripted([_entry("harbour", "x" * 200)]), settings, page)
    assert (await _glosses(db, page.id))["harbour"].meaning_pt == "x" * 60


async def test_form_normalized_before_matching(db: AsyncSession, settings: Settings) -> None:
    # "don't" is a function word and never glossable, so the curly apostrophe is
    # exercised with a content word.
    page = await _page(db, "The sailor’s boat")

    saved = await gloss_page(db, _scripted([_entry("Sailor’s", "do marinheiro")]), settings, page)

    assert saved == 1
    assert list(await _glosses(db, page.id)) == ["sailor's"]


async def test_word_id_linked_by_form_or_lemma(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db, "Quiet sailors waved.")
    for word in ("quiet", "wave"):
        db.add(
            Word(
                word=word,
                ipa="",
                level="beginner",
                categories=[],
                definition="",
                examples=[],
                usage_notes="",
                collocations=[],
            )
        )
    await db.commit()
    ids = {w: i for i, w in (await db.execute(select(Word.id, Word.word))).all()}
    llm = _scripted(
        [
            _entry("quiet", "calmo"),
            _entry("sailors", "marinheiros", lemma="sailor"),
            _entry("waved", "acenou", lemma="Wave"),
        ]
    )

    await gloss_page(db, llm, settings, page)
    glosses = await _glosses(db, page.id)
    assert glosses["quiet"].word_id == ids["quiet"]
    assert glosses["sailors"].word_id is None
    assert glosses["waved"].word_id == ids["wave"]


async def test_invalid_output_retried_once(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    llm = _scripted(LLMInvalidOutput("bad json"), [_entry("harbour")])

    assert await gloss_page(db, llm, settings, page) == 1
    assert len(llm.calls) == 2


async def test_invalid_output_twice_raises(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    llm = _scripted(LLMInvalidOutput("bad"), LLMInvalidOutput("bad again"))

    with pytest.raises(LLMError):
        await gloss_page(db, llm, settings, page)
    assert len(llm.calls) == 2
    assert await _glosses(db, page.id) == {}


async def test_function_words_not_requested(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    llm = _scripted([_entry("harbour")])

    await gloss_page(db, llm, settings, page)
    content = llm.calls[0]["messages"][0].content
    words_line, _, rest = content.partition("\nText:\n")
    assert words_line == "Words: " + ", ".join(TEXT_FORMS)
    assert rest == TEXT


def test_estimate_gloss_cost_positive(settings: Settings) -> None:
    pages = [
        ReadingPage(book_id="b", section=1, page=n, section_title="S", text=TEXT, content_hash="h")
        for n in (1, 2)
    ]
    one = estimate_gloss_cost(pages[:1], settings)
    price = settings.model_prices[settings.gloss_model]
    # One batch, counting the retry: at least two full answers.
    assert one > price.output * GLOSS_MAX_TOKENS * 2 / 1_000_000
    assert estimate_gloss_cost(pages, settings) == one * 2
    assert estimate_gloss_cost([], settings) == Decimal(0)


def test_demo_responder_returns_page_glossary() -> None:
    messages = gloss_messages("Quiet harbour", ["quiet", "harbour"])
    assert messages == [
        ChatMessage(role="user", content="Words: quiet, harbour\nText:\nQuiet harbour")
    ]

    result = demo_responder(PageGlossary, messages)

    assert isinstance(result, PageGlossary)
    assert [(e.form, e.lemma, e.pos, e.meaning_pt) for e in result.entries] == [
        ("quiet", "quiet", "palavra", "quiet (demonstração)"),
        ("harbour", "harbour", "palavra", "harbour (demonstração)"),
    ]


def _cli(argv: list[str]) -> int:
    try:
        cli.main(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0


async def _gloss_count(engine: AsyncEngine) -> int:
    async with make_session_factory(engine)() as session:
        return (await session.execute(select(func.count()).select_from(ReadingGloss))).scalar_one()


async def test_cli_aborts_without_confirmation(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await _page(db)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    for answer in ("n", ""):
        monkeypatch.setattr("builtins.input", lambda _prompt, a=answer: a)
        assert await asyncio.to_thread(_cli, ["gloss-readings"]) == 1

    def eof(_prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert await asyncio.to_thread(_cli, ["gloss-readings"]) == 1
    out = capsys.readouterr().out
    assert "1 páginas, custo estimado até US$" in out
    assert "contando uma nova tentativa por lote" in out
    assert await _gloss_count(engine) == 0


async def test_cli_with_yes_glosses_pending_pages_only(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    done = await _page(db, number=1)
    todo = await _page(db, number=2)
    db.add(ReadingGloss(page_id=done.id, form="harbour", lemma="harbour", pos="x", meaning_pt="y"))
    done.glossed_at = datetime.now(UTC)
    await db.commit()
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    assert await asyncio.to_thread(_cli, ["gloss-readings", "--yes"]) == 0

    async with make_session_factory(engine)() as session:
        assert len(await _glosses(session, done.id)) == 1
        assert set(await _glosses(session, todo.id)) == set(TEXT_FORMS)
        assert await repo.pages_without_glossary(session) == []


async def test_cli_unknown_model_price_errors(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await _page(db)
    unpriced = settings.model_copy(update={"gloss_model": "claude-unpriced"})
    monkeypatch.setattr(cli, "get_settings", lambda: unpriced)

    assert await asyncio.to_thread(_cli, ["gloss-readings", "--yes"]) == 1
    assert "claude-unpriced" in capsys.readouterr().err
    assert await _gloss_count(engine) == 0


async def _reload(db: AsyncSession, page_id: int) -> ReadingPage:
    result = await db.execute(
        select(ReadingPage)
        .where(ReadingPage.id == page_id)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one()


async def test_page_without_glossable_forms_skips_llm_and_leaves_queue(
    db: AsyncSession, settings: Settings
) -> None:
    page = await _page(db, "The and of it.")
    llm = _scripted()

    assert await gloss_page(db, llm, settings, page) == 0

    assert llm.calls == []
    assert (await _reload(db, page.id)).glossed_at is not None
    assert await repo.pages_without_glossary(db) == []


async def test_response_without_valid_forms_leaves_queue(
    db: AsyncSession, settings: Settings
) -> None:
    page = await _page(db)

    assert await gloss_page(db, _scripted([_entry("elephant")]), settings, page) == 0

    assert await _glosses(db, page.id) == {}
    assert (await _reload(db, page.id)).glossed_at is not None
    assert await repo.pages_without_glossary(db) == []


async def test_gloss_page_marks_glossed_at(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    assert page.glossed_at is None

    await gloss_page(db, _scripted([_entry("harbour")]), settings, page)

    assert (await _reload(db, page.id)).glossed_at is not None


def test_estimate_gloss_cost_ignores_pages_without_forms(settings: Settings) -> None:
    with_forms = ReadingPage(
        book_id="b", section=1, page=1, section_title="S", text=TEXT, content_hash="h"
    )
    without = ReadingPage(
        book_id="b", section=1, page=2, section_title="S", text="The and of.", content_hash="h"
    )
    assert estimate_gloss_cost([with_forms, without], settings) == estimate_gloss_cost(
        [with_forms], settings
    )
    assert estimate_gloss_cost([without], settings) == Decimal(0)


async def test_invalid_output_usage_is_recorded_too(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db)
    billed = Usage(model=settings.gloss_model, input_tokens=100, output_tokens=50)
    llm = _scripted(LLMInvalidOutput("bad json", usage=billed), [_entry("harbour")])

    assert await gloss_page(db, llm, settings, page) == 1

    rows = (await db.execute(select(LLMUsage).order_by(LLMUsage.id))).scalars().all()
    assert len(rows) == 2
    assert (rows[0].input_tokens, rows[0].output_tokens) == (100, 50)
    assert rows[0].estimated_cost > 0


async def test_cli_failed_page_does_not_stop_the_others(
    db: AsyncSession,
    engine: AsyncEngine,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = await _page(db, number=1)
    second = await _page(db, number=2)
    llm = _scripted(
        LLMInvalidOutput("bad"), LLMInvalidOutput("bad again"), [_entry("harbour", "porto")]
    )
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "make_llm", lambda _settings: llm)

    assert await asyncio.to_thread(_cli, ["gloss-readings", "--yes"]) == 1

    async with make_session_factory(engine)() as session:
        assert await _glosses(session, first.id) == {}
        assert list(await _glosses(session, second.id)) == ["harbour"]
        assert [p.id for p in await repo.pages_without_glossary(session)] == [first.id]
    out = capsys.readouterr().out
    summary = out.split("Páginas que falharam:")[1]
    assert "b seção 1 página 1" in summary
    assert "página 2" not in summary


def _many_forms(count: int) -> list[str]:
    letters = string.ascii_lowercase
    return ["zq" + a + b for a, b in product(letters, letters)][:count]


BIG_FORMS = _many_forms(250)
BIG_TEXT = " ".join(BIG_FORMS) + "."


def _requested_forms(call: dict[str, object]) -> list[str]:
    messages = call["messages"]
    assert isinstance(messages, list)
    words_line, _, rest = messages[0].content.partition("\nText:\n")
    assert rest == BIG_TEXT
    return words_line.removeprefix("Words: ").split(", ")


async def test_large_page_glossed_in_batches(db: AsyncSession, settings: Settings) -> None:
    page = await _page(db, BIG_TEXT)
    batches = [BIG_FORMS[:100], BIG_FORMS[100:200], BIG_FORMS[200:]]
    llm = _scripted(*[[_entry(f) for f in batch] for batch in batches])

    assert await gloss_page(db, llm, settings, page) == 250

    assert GLOSS_BATCH_SIZE == 100
    assert len(llm.calls) == 3
    assert [_requested_forms(c) for c in llm.calls] == batches
    assert set(await _glosses(db, page.id)) == set(BIG_FORMS)
    usage = (await db.execute(select(LLMUsage))).scalars().all()
    assert len(usage) == 3
    assert (await _reload(db, page.id)).glossed_at is not None


async def test_batch_invalid_twice_fails_whole_page_but_keeps_usage(
    db: AsyncSession, settings: Settings
) -> None:
    page = await _page(db, BIG_TEXT)
    billed = Usage(model=settings.gloss_model, input_tokens=100, output_tokens=8192)
    llm = _scripted(
        [_entry(f) for f in BIG_FORMS[:100]],
        LLMInvalidOutput("truncated", usage=billed),
        LLMInvalidOutput("truncated again", usage=billed),
    )

    with pytest.raises(LLMError):
        await gloss_page(db, llm, settings, page)
    await db.rollback()

    assert len(llm.calls) == 3
    assert await _glosses(db, page.id) == {}
    assert (await _reload(db, page.id)).glossed_at is None
    rows = (await db.execute(select(LLMUsage).order_by(LLMUsage.id))).scalars().all()
    # The successful first batch and both invalid attempts were billed.
    assert len(rows) == 3
    assert [r.output_tokens for r in rows].count(8192) == 2


def test_estimate_gloss_cost_counts_every_batch_with_retry(settings: Settings) -> None:
    big = ReadingPage(
        book_id="b", section=1, page=1, section_title="S", text=BIG_TEXT, content_hash="h"
    )
    price = settings.model_prices[settings.gloss_model]
    worst_output = price.output * GLOSS_MAX_TOKENS / 1_000_000
    # 3 batches, each with one retry.
    assert estimate_gloss_cost([big], settings) > worst_output * 6
