"""Page glossaries: one LLM call per page, paid by the owner, run from the CLI."""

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
                cost = estimate_cost(exc.usage, settings.model_prices)
                await usage_repo.record_usage(
                    db, session_id=None, owner_kind="owner", usage=exc.usage, cost=cost
                )
    raise LLMError("Invalid glossary output twice") from last_error


async def gloss_page(
    db: AsyncSession, llm: LLMClient, settings: Settings, page: ReadingPage
) -> int:
    """Gloss one page and return how many entries were saved.

    The entries and the usage row go out in a single commit (the one inside `record_usage`),
    so a page ends up with its whole glossary or with none.
    """
    forms = glossable_forms(page.text)
    if not forms:
        page.glossed_at = datetime.now(UTC)
        await db.commit()
        return 0
    glossary, usage = await _request_glossary(db, llm, settings, page.text, forms)

    allowed = set(forms)
    kept: dict[str, GlossEntry] = {}
    for entry in glossary.entries:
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
    cost = estimate_cost(usage, settings.model_prices)
    await usage_repo.record_usage(db, session_id=None, owner_kind="owner", usage=usage, cost=cost)
    return len(kept)


def estimate_gloss_cost(pages: list[ReadingPage], settings: Settings) -> Decimal:
    """Worst case: the estimated input of each page plus a full `GLOSS_MAX_TOKENS` answer."""
    system = gloss_system()
    total = Decimal(0)
    for page in pages:
        forms = glossable_forms(page.text)
        if not forms:
            continue
        usage = Usage(
            model=settings.gloss_model,
            input_tokens=estimate_input_tokens(system, gloss_messages(page.text, forms)),
            output_tokens=GLOSS_MAX_TOKENS,
        )
        total += estimate_cost(usage, settings.model_prices)
    return total
