import csv
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.vocab.importer import import_words
from parlo.vocab.models import Word

SAMPLE = Path(__file__).parent / "data" / "words_sample.csv"


async def _count(db: AsyncSession) -> int:
    return (await db.execute(select(func.count()).select_from(Word))).scalar_one()


async def test_import_parses_json_list_columns(db: AsyncSession) -> None:
    processed = await import_words(db, SAMPLE)
    assert processed == 5

    word = (await db.execute(select(Word).where(Word.word == "a couple"))).scalar_one()
    with SAMPLE.open(encoding="utf-8", newline="") as f:
        rows = {r["word"]: r for r in csv.DictReader(f)}
    expected_ipa = rows["a couple"]["pronunciation"]
    assert word.categories == ["Everyday Conversation"]
    assert len(word.examples) == 2
    assert word.ipa == expected_ipa
    assert "ə" in word.ipa
    assert word.level == "beginner"


async def test_import_is_idempotent(db: AsyncSession) -> None:
    await import_words(db, SAMPLE)
    await import_words(db, SAMPLE)
    assert await _count(db) == 5


async def test_import_updates_existing_word(db: AsyncSession, tmp_path: Path) -> None:
    await import_words(db, SAMPLE)

    with SAMPLE.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    rows[0]["definition"] = "Brand new definition."
    changed = tmp_path / "changed.csv"
    with changed.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    await import_words(db, changed)

    db.expire_all()
    word = (await db.execute(select(Word).where(Word.word == rows[0]["word"]))).scalar_one()
    assert word.definition == "Brand new definition."
    assert await _count(db) == 5


async def test_import_duplicate_words_last_row_wins(db: AsyncSession, tmp_path: Path) -> None:
    with SAMPLE.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    first = dict(rows[0])
    dup = dict(rows[0])
    dup["word"] = first["word"] + " "  # strip() makes it collide with the first row
    dup["definition"] = "Last row wins."
    path = tmp_path / "dups.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows([first, *rows[1:], dup])

    processed = await import_words(db, path)

    assert processed == 5
    assert await _count(db) == 5
    word = (await db.execute(select(Word).where(Word.word == first["word"]))).scalar_one()
    assert word.definition == "Last row wins."
