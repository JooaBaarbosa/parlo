import random

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.vocab.models import Word
from parlo.vocab.selection import pick_target_words


def _word(name: str, level: str, categories: list[str]) -> Word:
    return Word(
        word=name,
        ipa="/x/",
        level=level,
        categories=categories,
        definition="d",
        examples=["e"],
        usage_notes="u",
        collocations=["c"],
    )


@pytest.fixture
async def words(db: AsyncSession) -> list[Word]:
    rows = (
        [_word(f"food{i}", "beginner", ["Food"]) for i in range(8)]
        + [_word(f"mix{i}", "beginner", ["Food", "Travel"]) for i in range(2)]
        + [_word(f"trip{i}", "beginner", ["Travel"]) for i in range(4)]
        + [_word(f"hard{i}", "advanced", ["Food"]) for i in range(6)]
    )
    db.add_all(rows)
    await db.commit()
    return rows


async def test_picks_six_from_matching_level_and_categories(
    db: AsyncSession, words: list[Word]
) -> None:
    picked = await pick_target_words(
        db, level="beginner", categories=["Food"], mastered_ids=set(), rng=random.Random(1)
    )
    assert len(picked) == 6
    assert all(w.level == "beginner" for w in picked)
    assert all("Food" in w.categories for w in picked)


async def test_fills_from_same_level_when_not_enough_matches(
    db: AsyncSession, words: list[Word]
) -> None:
    db.add(_word("solo1", "beginner", ["Rare"]))
    db.add(_word("solo2", "beginner", ["Rare"]))
    await db.commit()
    picked = await pick_target_words(
        db, level="beginner", categories=["Rare"], mastered_ids=set(), rng=random.Random(2)
    )
    names = {w.word for w in picked}
    assert len(picked) == 6
    assert {"solo1", "solo2"} <= names
    assert all(w.level == "beginner" for w in picked)


async def test_no_duplicates(db: AsyncSession, words: list[Word]) -> None:
    for seed in range(20):
        picked = await pick_target_words(
            db, level="beginner", categories=["Travel"], mastered_ids=set(), rng=random.Random(seed)
        )
        assert len({w.id for w in picked}) == len(picked) == 6


async def test_mastered_words_are_less_likely(db: AsyncSession, words: list[Word]) -> None:
    candidates = [w for w in words if w.level == "beginner" and "Food" in w.categories]
    mastered, normal = candidates[0], candidates[1]
    rng = random.Random(42)
    hits = {mastered.id: 0, normal.id: 0}
    for _ in range(500):
        picked = await pick_target_words(
            db, level="beginner", categories=["Food"], mastered_ids={mastered.id}, rng=rng, count=3
        )
        for w in picked:
            if w.id in hits:
                hits[w.id] += 1
    assert hits[mastered.id] < hits[normal.id]
