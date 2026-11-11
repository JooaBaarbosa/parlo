from collections.abc import Iterable
from typing import Any

from parlo.sessions.repository import WordStatus
from parlo.tutor.analysis import Correction


def compute_scoreboard(
    word_ids: list[int], usages: Iterable[list[dict[str, Any]]]
) -> dict[int, WordStatus]:
    """Per target word: correct beats incorrect beats not used. `usages` holds one stored
    `word_usage` list per successful analysis; the caller drops the unavailable ones."""
    seen: dict[int, set[str]] = {word_id: set() for word_id in word_ids}
    for word_usage in usages:
        for usage in word_usage:
            if usage["word_id"] in seen:
                seen[usage["word_id"]].add(usage["status"])
    board: dict[int, WordStatus] = {}
    for word_id in word_ids:
        statuses = seen[word_id]
        if "used_correctly" in statuses:
            board[word_id] = "used_correctly"
        elif "used_incorrectly" in statuses:
            board[word_id] = "used_incorrectly"
        else:
            board[word_id] = "not_used"
    return board


def group_corrections(corrections: Iterable[list[dict[str, Any]]]) -> dict[str, list[Correction]]:
    """Groups stored corrections (one list per successful analysis) by kind."""
    grouped: dict[str, list[Correction]] = {}
    for raws in corrections:
        for raw in raws:
            correction = Correction.model_validate(raw)
            grouped.setdefault(correction.kind, []).append(correction)
    return grouped
