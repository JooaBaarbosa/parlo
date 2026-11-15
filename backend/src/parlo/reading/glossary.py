"""Page glossaries: one LLM call per batch of forms, paid by the owner, run from the CLI."""

from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.config import Settings
from parlo.llm.base import ChatMessage, LLMClient, LLMError, LLMInvalidOutput, SystemPrompt, Usage
from parlo.llm.pricing import estimate_cost
from parlo.reading.models import ReadingGloss, ReadingPage
from parlo.reading.words import glossable_forms, normalize
from parlo.sessions import repository as usage_repo
from parlo.tutor.spend import estimate_input_tokens
from parlo.vocab.models import Word

GLOSS_MAX_TOKENS = 8192
GLOSS_BATCH_SIZE = 100
MEANING_MAX_CHARS = 60

_SYSTEM = """\
You build a reading glossary for a Brazilian learner of English who is reading a page of a \
public-domain book.

You receive a list of word forms ("Words:") and the page they come from ("Text:"). For each \
requested form, return one entry with:
- form: the word exactly as requested.
- lemma: the base form of the word, in English.
- pos: the part of speech, written in Portuguese (for example "substantivo", "verbo", \
"adjetivo", "advérbio").
- meaning_pt: the meaning the word has in the context of this text, in Brazilian Portuguese. \
Keep it short: a few words, never a full sentence.

Return exactly one entry per requested form. Do not add forms that were not requested, even if \
they appear in the text."""


class GlossEntry(BaseModel):
    form: str
    lemma: str
    pos: str
    meaning_pt: str


class PageGlossary(BaseModel):
    entries: list[GlossEntry]


def gloss_system() -> SystemPrompt:
    return SystemPrompt(stable=_SYSTEM)


def gloss_messages(page_text: str, forms: list[str]) -> list[ChatMessage]:
    return [ChatMessage(role="user", content=f"Words: {', '.join(forms)}\nText:\n{page_text}")]


async def _request_glossary(
    db: AsyncSession, llm: LLMClient, settings: Settings, page_text: str, forms: list[str]
) -> tuple[PageGlossary, Usage]:
    """Ask for the glossary; invalid output gets one more try. Tokens billed for an invalid
    answer are recorded when the provider reports them."""
    system = gloss_system()
    messages = gloss_messages(page_text, forms)
    last_error: LLMInvalidOutput | None = None
    for _ in range(2):
        try:
            return await llm.structured(
                model=settings.gloss_model,
                system=system,
                messages=messages,
                schema=PageGlossary,
                max_tokens=GLOSS_MAX_TOKENS,
            )
        except LLMInvalidOutput as exc:
            last_error = exc
            if exc.usage is not None:
                await _record(db, settings, exc.usage, commit=True)
    raise LLMError("Invalid glossary output twice") from last_error


def _batches(forms: list[str]) -> list[list[str]]:
    return [forms[i : i + GLOSS_BATCH_SIZE] for i in range(0, len(forms), GLOSS_BATCH_SIZE)]


async def _record(db: AsyncSession, settings: Settings, usage: Usage, *, commit: bool) -> None:
    cost = estimate_cost(usage, settings.model_prices)
    await usage_repo.record_usage(
        db, session_id=None, owner_kind="owner", usage=usage, cost=cost, commit=commit
    )


async def gloss_page(
    db: AsyncSession, llm: LLMClient, settings: Settings, page: ReadingPage
) -> int:
    """Gloss one page and return how many entries were saved.

    The forms go out in batches of `GLOSS_BATCH_SIZE`, each with the whole page text, so a
    long page does not overflow `GLOSS_MAX_TOKENS`. The entries and the usage rows of every
    batch go out in a single commit, so a page ends up with its whole glossary or with none.
    If a batch fails, only the usage already billed is stored.
    """
    forms = glossable_forms(page.text)
    if not forms:
        page.glossed_at = datetime.now(UTC)
        await db.commit()
        return 0
    entries: list[GlossEntry] = []
    usages: list[Usage] = []
    try:
        for batch in _batches(forms):
            glossary, usage = await _request_glossary(db, llm, settings, page.text, batch)
            entries.extend(glossary.entries)
            usages.append(usage)
    except LLMError:
        for usage in usages:
            await _record(db, settings, usage, commit=False)
        await db.commit()
        raise

    allowed = set(forms)
    kept: dict[str, GlossEntry] = {}
    for entry in entries:
        form = normalize(entry.form)
        if form in allowed:
            kept.setdefault(form, entry)

    candidates = {form for form in kept} | {normalize(e.lemma) for e in kept.values()}
    rows = await db.execute(select(Word.word, Word.id).where(Word.word.in_(candidates)))
    word_ids = {word: word_id for word, word_id in rows}
    for form, entry in kept.items():
        db.add(
            ReadingGloss(
                page_id=page.id,
                form=form,
                lemma=entry.lemma,
                pos=entry.pos,
                meaning_pt=entry.meaning_pt[:MEANING_MAX_CHARS],
                word_id=word_ids.get(form, word_ids.get(normalize(entry.lemma))),
            )
        )
    page.glossed_at = datetime.now(UTC)
    for usage in usages:
        await _record(db, settings, usage, commit=False)
    await db.commit()
    return len(kept)


def estimate_gloss_cost(pages: list[ReadingPage], settings: Settings) -> Decimal:
    """Worst case: for every batch, the estimated input plus a full `GLOSS_MAX_TOKENS` answer,
    counted twice because an invalid answer gets one more try."""
    system = gloss_system()
    total = Decimal(0)
    for page in pages:
        for batch in _batches(glossable_forms(page.text)):
            usage = Usage(
                model=settings.gloss_model,
                input_tokens=estimate_input_tokens(system, gloss_messages(page.text, batch)),
                output_tokens=GLOSS_MAX_TOKENS,
            )
            total += 2 * estimate_cost(usage, settings.model_prices)
    return total
