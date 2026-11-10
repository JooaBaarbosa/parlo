from parlo.tutor.analysis import Correction, TurnAnalysis, WordUsage, normalize_word_usage

TARGETS = {"coffee": 1, "ticket": 2, "delay": 3}


def _analysis(*usage: WordUsage) -> TurnAnalysis:
    return TurnAnalysis(
        corrections=[
            Correction(original="I is", suggestion="I am", kind="grammar", explanation="Use am.")
        ],
        word_usage=list(usage),
    )


def test_normalize_is_case_insensitive() -> None:
    analysis = _analysis(
        WordUsage(word="  Coffee ", status="used_correctly"),
        WordUsage(word="TICKET", status="used_incorrectly"),
        WordUsage(word="delay", status="not_used"),
    )
    assert normalize_word_usage(analysis, TARGETS) == [
        {"word_id": 1, "status": "used_correctly"},
        {"word_id": 2, "status": "used_incorrectly"},
        {"word_id": 3, "status": "not_used"},
    ]


def test_normalize_ignores_unknown_words() -> None:
    analysis = _analysis(
        WordUsage(word="coffee", status="used_correctly"),
        WordUsage(word="banana", status="used_correctly"),
        WordUsage(word="ticket", status="not_used"),
        WordUsage(word="delay", status="used_incorrectly"),
    )
    result = normalize_word_usage(analysis, TARGETS)
    assert {item["word_id"] for item in result} == {1, 2, 3}
    assert len(result) == 3


def test_normalize_fills_missing_targets_as_not_used() -> None:
    analysis = _analysis(WordUsage(word="ticket", status="used_correctly"))
    assert normalize_word_usage(analysis, TARGETS) == [
        {"word_id": 1, "status": "not_used"},
        {"word_id": 2, "status": "used_correctly"},
        {"word_id": 3, "status": "not_used"},
    ]
