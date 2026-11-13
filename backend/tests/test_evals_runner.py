import yaml
from evals.run import (
    CASES_PATH,
    GLOSS_CASES_PATH,
    WRITING_CASES_PATH,
    CaseScore,
    GlossCaseScore,
    WritingCaseScore,
    score_case,
    score_gloss_case,
    score_writing_case,
    summarize,
    summarize_gloss,
    summarize_writing,
)

from parlo.config import Settings
from parlo.reading.glossary import GlossEntry, PageGlossary
from parlo.reading.words import iter_words, normalize
from parlo.scenarios.loader import load_scenarios
from parlo.tutor.analysis import Correction, TurnAnalysis, WordUsage
from parlo.writing.engine import WritingFeedback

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


WRITING_CASE = {
    "id": "w1",
    "level": "intermediate",
    "scenario_id": "work-meeting",
    "item_kind": "sentence",
    "target_words": ["deadline"],
    "text": "We need to move the deadline for tomorrow.",
    "expected_verdict": "needs_work",
    "expected_usage": {"deadline": "used_correctly"},
    "must_flag": ["for tomorrow"],
}


def _feedback(verdict: str, originals: list[str], usage: list[WordUsage]) -> WritingFeedback:
    return WritingFeedback(
        verdict=verdict,  # type: ignore[arg-type]
        corrections=[_fix(o) for o in originals],
        word_usage=usage,
        improved_version="x",
        comment="y",
    )


def test_writing_cases_file_is_valid() -> None:
    cases = yaml.safe_load(WRITING_CASES_PATH.read_text(encoding="utf-8"))
    scenarios = load_scenarios(Settings().scenarios_path)
    assert len(cases) >= 12
    assert len({c["id"] for c in cases}) == len(cases)
    fields = {
        "id",
        "level",
        "scenario_id",
        "item_kind",
        "target_words",
        "text",
        "expected_verdict",
        "expected_usage",
        "must_flag",
    }
    for c in cases:
        assert set(c) == fields, c["id"]
        assert c["scenario_id"] in scenarios, c["id"]
        assert c["item_kind"] in ("sentence", "task"), c["id"]
        assert c["expected_verdict"] in ("correct", "needs_work"), c["id"]
        assert set(c["expected_usage"]) == set(c["target_words"]), c["id"]
        assert all(m in c["text"] for m in c["must_flag"]), c["id"]
        if c["item_kind"] == "sentence":
            assert len(c["target_words"]) == 1, c["id"]
        if c["item_kind"] == "task":
            limits = scenarios[c["scenario_id"]].writing_task.words[c["level"]]
            assert limits.min <= len(c["text"].split()) <= limits.max, c["id"]
        if c["expected_verdict"] == "correct":
            assert c["must_flag"] == [], c["id"]
    kinds = [(c["item_kind"], c["expected_verdict"]) for c in cases]
    assert kinds.count(("sentence", "correct")) >= 4
    assert kinds.count(("task", "correct")) >= 2
    assert kinds.count(("task", "needs_work")) >= 2
    wrong_target = [c for c in cases if "used_incorrectly" in c["expected_usage"].values()]
    assert len(wrong_target) >= 4


def test_score_writing_case_counts_verdict_and_usage() -> None:
    feedback = _feedback(
        "needs_work", ["for tomorrow"], [WordUsage(word="Deadline", status="used_correctly")]
    )
    score = score_writing_case(WRITING_CASE, feedback)
    assert score == WritingCaseScore(
        id="w1",
        verdict_correct=True,
        usage_correct=1,
        usage_total=1,
        flag_hit=1,
        flag_total=1,
    )

    wrong = _feedback("correct", ["other"], [])  # missing word counts as not_used
    score = score_writing_case(WRITING_CASE, wrong)
    assert score.verdict_correct is False
    assert score.usage_correct == 0
    assert (score.flag_hit, score.flag_total) == (0, 1)


def test_summarize_writing_totals_and_empty() -> None:
    scores = [
        WritingCaseScore("a", True, 1, 2, 1, 1),
        WritingCaseScore("b", False, 1, 1, 0, 0),
    ]
    total = summarize_writing(scores)
    assert total.verdict_accuracy == 1 / 2
    assert total.usage_accuracy == 2 / 3
    assert total.flag_recall == 1.0
    empty = summarize_writing([])
    assert empty.verdict_accuracy is None
    assert empty.usage_accuracy is None
    assert empty.flag_recall is None


GLOSS_CASE = {
    "id": "g1",
    "text": "We sat on the bank of the river.",
    "form": "bank",
    "accepted": ["margem", "beira"],
}


def _glossary(*entries: tuple[str, str]) -> PageGlossary:
    return PageGlossary(
        entries=[GlossEntry(form=f, lemma=f, pos="substantivo", meaning_pt=m) for f, m in entries]
    )


def test_gloss_cases_file_is_valid() -> None:
    cases = yaml.safe_load(GLOSS_CASES_PATH.read_text(encoding="utf-8"))
    assert len(cases) >= 10
    assert len({c["id"] for c in cases}) == len(cases)
    for c in cases:
        assert set(c) == {"id", "text", "form", "accepted"}, c["id"]
        assert normalize(c["form"]) in set(iter_words(c["text"])), c["id"]
        assert c["accepted"] and all(isinstance(a, str) and a for a in c["accepted"]), c["id"]
    forms = {normalize(c["form"]) for c in cases}
    assert {"bank", "bark", "light", "match", "fair"} <= forms


def test_score_gloss_case() -> None:
    hit = score_gloss_case(GLOSS_CASE, _glossary(("Bank", "Margem do rio")))
    assert hit == GlossCaseScore(id="g1", correct=True)

    miss = score_gloss_case(GLOSS_CASE, _glossary(("bank", "banco")))
    assert miss.correct is False

    absent = score_gloss_case(GLOSS_CASE, _glossary(("river", "rio")))
    assert absent.correct is False


def test_summarize_gloss_totals_and_empty() -> None:
    total = summarize_gloss([GlossCaseScore("a", True), GlossCaseScore("b", False)])
    assert total.accuracy == 1 / 2
    assert summarize_gloss([]).accuracy is None
