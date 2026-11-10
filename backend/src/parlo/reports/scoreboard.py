from collections.abc import Sequence

from parlo.sessions.models import Analysis
from parlo.sessions.repository import WordStatus
from parlo.tutor.analysis import Correction


def compute_scoreboard(word_ids: list[int], analyses: Sequence[Analysis]) -> dict[int, WordStatus]:
    """Per target word: correct beats incorrect beats not used; unavailable analyses are ignored."""
    seen: dict[int, set[str]] = {word_id: set() for word_id in word_ids}
    for analysis in analyses:
        if analysis.status != "ok":
            continue
        for usage in analysis.word_usage:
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


def group_corrections(analyses: Sequence[Analysis]) -> dict[str, list[Correction]]:
    grouped: dict[str, list[Correction]] = {}
    for analysis in analyses:
        if analysis.status != "ok":
            continue
        for raw in analysis.corrections:
            correction = Correction.model_validate(raw)
            grouped.setdefault(correction.kind, []).append(correction)
    return grouped
