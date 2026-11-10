import csv
import json
from pathlib import Path
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from parlo.vocab.models import Word

_BATCH = 500


def _row_to_values(row: dict[str, str]) -> dict[str, Any]:
    return {
        "word": row["word"].strip(),
        "ipa": row["pronunciation"],
        "level": row["difficulty"].strip().lower(),
        "categories": json.loads(row["categories"] or "[]"),
        "definition": row["definition"],
        "examples": json.loads(row["examples"] or "[]"),
        "usage_notes": row["usage_notes"],
        "collocations": json.loads(row["collocations"] or "[]"),
    }


async def import_words(db: AsyncSession, csv_path: Path) -> int:
    """Upsert every CSV row into `words` by `word`. Returns the number of rows processed."""
    with csv_path.open(encoding="utf-8", newline="") as f:
        values = [_row_to_values(row) for row in csv.DictReader(f)]

    for start in range(0, len(values), _BATCH):
        chunk = values[start : start + _BATCH]
        stmt = insert(Word).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=[Word.word],
            set_={c: stmt.excluded[c] for c in chunk[0] if c != "word"},
        )
        await db.execute(stmt)
    await db.commit()
    return len(values)
