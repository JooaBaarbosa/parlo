import random

from sqlalchemy import ARRAY, Text, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.vocab.models import Word

MASTERED_WEIGHT = 0.25


def _weighted_sample(
    pool: list[Word], k: int, mastered_ids: set[int], rng: random.Random
) -> list[Word]:
    """Weighted sampling without replacement."""
    pool = list(pool)
    picked: list[Word] = []
    while pool and len(picked) < k:
        weights = [MASTERED_WEIGHT if w.id in mastered_ids else 1.0 for w in pool]
        chosen = rng.choices(pool, weights=weights, k=1)[0]
        picked.append(chosen)
        pool.remove(chosen)
    return picked


async def pick_target_words(
    db: AsyncSession,
    *,
    level: str,
    categories: list[str],
    mastered_ids: set[int],
    rng: random.Random,
    count: int = 6,
) -> list[Word]:
    base = select(Word).where(Word.level == level).order_by(Word.id)
    overlaps = Word.categories.op("&&")(cast(categories, ARRAY(Text)))
    candidates = list((await db.execute(base.where(overlaps))).scalars())
    picked = _weighted_sample(candidates, count, mastered_ids, rng)
    if len(picked) < count:
        taken = {w.id for w in candidates}
        others = list((await db.execute(base.where(Word.id.not_in(taken)))).scalars())
        picked += _weighted_sample(others, count - len(picked), mastered_ids, rng)
    return picked
