import json
from pathlib import Path

import pytest

from parlo.reading.gutenberg import GutenbergFormatError, header_title, strip_boilerplate
from parlo.reading.paging import paginate, paragraphs, split_sections
from parlo.reading.words import glossable_forms, iter_words

DATA = Path(__file__).parent / "data"
CHAPTER_PATTERN = r"^CHAPTER [IVXL]+\.$"


def _raw() -> str:
    return (DATA / "readings" / "pg90001.txt").read_text(encoding="utf-8")


def test_normalization_cases() -> None:
    cases = json.loads((DATA / "word-normalization-cases.json").read_text(encoding="utf-8"))
    assert len(cases) >= 7
    for case in cases:
        assert list(iter_words(case["text"])) == case["words"], case["text"]


def test_glossable_forms_skip_function_words_and_repeats() -> None:
    assert glossable_forms("The cat and the cat sat") == ["cat", "sat"]


def test_strip_boilerplate_keeps_only_body() -> None:
    body = strip_boilerplate(_raw())
    assert "CHAPTER I." in body
    assert "tired but happy" in body
    assert "START OF" not in body
    assert "END OF" not in body
    assert "Updated editions" not in body
    assert "Jane Tester" not in body


def test_strip_boilerplate_without_markers_raises() -> None:
    with pytest.raises(GutenbergFormatError):
        strip_boilerplate("just some text without markers")


def test_header_title() -> None:
    assert header_title(_raw()) == "A Small Tale"


def test_split_sections_uses_pattern_and_limit() -> None:
    body = strip_boilerplate(_raw())
    sections = split_sections(body, CHAPTER_PATTERN, max_sections=2)
    assert [s.title for s in sections] == ["CHAPTER I.", "CHAPTER II."]
    assert sections[0].paragraphs[0].startswith("The morning was cold")
    assert len(sections[0].paragraphs) == 2
    all_sections = split_sections(body, CHAPTER_PATTERN, max_sections=10)
    assert [s.title for s in all_sections] == ["CHAPTER I.", "CHAPTER II.", "CHAPTER III."]


def test_split_sections_without_match_raises() -> None:
    with pytest.raises(GutenbergFormatError):
        split_sections("no titles here\n\nat all", CHAPTER_PATTERN, max_sections=2)


def test_paragraphs_join_hard_wrapped_lines() -> None:
    text = "first line\nsecond line\n\n\nnext para\nends here\n"
    assert paragraphs(text) == ["first line second line", "next para ends here"]


def _para(n_words: int) -> str:
    return " ".join(["word"] * n_words)


def test_paginate_respects_target_and_paragraph_boundaries() -> None:
    paras = [_para(150) for _ in range(7)]
    pages = paginate(paras, target_words=400)
    assert [len(p) for p in pages] == [3, 3, 1]
    assert [para for page in pages for para in page] == paras


def test_paginate_long_paragraph_alone() -> None:
    long = _para(900)
    pages = paginate([long], target_words=400)
    assert pages == [[long]]
