import yaml
from evals.run import CASES_PATH, CaseScore, score_case, summarize

from parlo.tutor.analysis import Correction, TurnAnalysis, WordUsage

CASE = {
    "id": "c1",
    "level": "intermediate",
    "target_words": ["borrow", "invoice"],
    "user_text": "I borrowed a book yesterday and I have wrote the invoice.",
    "expected_usage": {"borrow": "used_correctly", "invoice": "used_correctly"},
    "must_flag": ["have wrote"],
}

CLEAN = {
    "id": "c2",
    "level": "beginner",
    "target_words": ["borrow"],
    "user_text": "I borrow books from the library.",
    "expected_usage": {"borrow": "used_correctly"},
    "must_flag": [],
}


def _fix(original: str) -> Correction:
    return Correction(original=original, suggestion="x", kind="grammar", explanation="y")


def test_perfect_score() -> None:
    analysis = TurnAnalysis(
        corrections=[_fix("have wrote")],
        word_usage=[
            WordUsage(word="borrow", status="used_correctly"),
            WordUsage(word="invoice", status="used_correctly"),
        ],
    )
    score = score_case(CASE, analysis)
    assert score == CaseScore(
        id="c1", usage_correct=2, usage_total=2, flag_hit=1, flag_total=1, false_positive=False
    )


def test_wrong_word_status_and_missing_word() -> None:
    analysis = TurnAnalysis(
        corrections=[_fix("have wrote")],
        word_usage=[WordUsage(word="Borrow", status="used_incorrectly")],
    )
    score = score_case(CASE, analysis)
    assert score.usage_correct == 0  # wrong status, and a missing word counts as not_used
    assert score.usage_total == 2


def test_missing_must_flag() -> None:
    analysis = TurnAnalysis(
        corrections=[_fix("something else")],
        word_usage=[
            WordUsage(word="borrow", status="used_correctly"),
            WordUsage(word="invoice", status="used_correctly"),
        ],
    )
    score = score_case(CASE, analysis)
    assert (score.flag_hit, score.flag_total) == (0, 1)
    assert score.false_positive is False


def test_false_positive_on_clean_sentence() -> None:
    analysis = TurnAnalysis(
        corrections=[_fix("borrow books")],
        word_usage=[WordUsage(word="borrow", status="used_correctly")],
    )
    score = score_case(CLEAN, analysis)
    assert score.false_positive is True
    assert score.flag_total == 0


def test_summarize_totals() -> None:
    scores = [
        CaseScore("a", 1, 2, 1, 1, False),
        CaseScore("b", 1, 1, 0, 0, True),
        CaseScore("c", 1, 1, 0, 0, False),
    ]
    total = summarize(scores)
    assert total.usage_accuracy == 3 / 4
    assert total.flag_recall == 1.0
    assert total.false_positive_rate == 1 / 2


def test_summarize_empty_is_not_applicable() -> None:
    total = summarize([])
    assert total.usage_accuracy is None
    assert total.flag_recall is None
    assert total.false_positive_rate is None


def test_summarize_no_clean_cases_has_no_false_positive_rate() -> None:
    total = summarize([CaseScore("a", 1, 1, 1, 1, False)])
    assert total.false_positive_rate is None


def test_cases_file_is_consistent() -> None:

    cases = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))
    assert len(cases) == 20
    assert len({c["id"] for c in cases}) == 20
    for c in cases:
        assert set(c["expected_usage"]) == set(c["target_words"])
        assert all(m in c["user_text"] for m in c["must_flag"]), c["id"]
