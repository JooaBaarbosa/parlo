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
    """Upsert CSV rows into `words` by `word`; duplicate words in the file keep the last row.

    Returns the number of unique words processed.
    """
    with csv_path.open(encoding="utf-8", newline="") as f:
        values = [_row_to_values(row) for row in csv.DictReader(f)]

    # Collapse duplicate keys across the whole file (last row wins): Postgres rejects an
    # ON CONFLICT DO UPDATE that touches the same row twice.
    values = list({v["word"]: v for v in values}.values())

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
