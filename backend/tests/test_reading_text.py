import json
from pathlib import Path

import pytest

from parlo.reading.gutenberg import GutenbergFormatError, header_title, strip_boilerplate
from parlo.reading.paging import clean_paragraphs, paginate, paragraphs, split_sections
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


def test_header_title_with_crlf() -> None:
    assert header_title(_raw().replace("\n", "\r\n")) == "A Small Tale"
    assert header_title("Title: Old Mac\rAuthor: X\r") == "Old Mac"


def test_crlf_pipeline_matches_lf() -> None:
    crlf = _raw().replace("\n", "\r\n")
    body_lf = strip_boilerplate(_raw())
    body_crlf = strip_boilerplate(crlf)
    lf = split_sections(body_lf, CHAPTER_PATTERN, max_sections=10)
    got = split_sections(body_crlf, CHAPTER_PATTERN, max_sections=10)
    assert got == lf
    assert len(got) == 3


def test_split_sections_skips_empty_table_of_contents_entries() -> None:
    body = (
        "CONTENTS\n\nCHAPTER I.\nCHAPTER II.\nCHAPTER III.\n\n"
        "CHAPTER I.\n\nReal text one.\n\nCHAPTER II.\n\nReal text two.\n\n"
        "CHAPTER III.\n\nReal text three.\n"
    )
    sections = split_sections(body, CHAPTER_PATTERN, max_sections=2)
    assert [(s.title, s.paragraphs) for s in sections] == [
        ("CHAPTER I.", ["Real text one."]),
        ("CHAPTER II.", ["Real text two."]),
    ]


def test_split_sections_all_empty_raises() -> None:
    with pytest.raises(GutenbergFormatError):
        split_sections("CHAPTER I.\nCHAPTER II.\n", CHAPTER_PATTERN, max_sections=2)


def test_clean_paragraphs_drops_one_line_illustration() -> None:
    assert clean_paragraphs(["[Illustration]", "The wolf ran."]) == ["The wolf ran."]
    assert clean_paragraphs(["Before. [Illustration: A FOX] After."]) == ["Before. After."]


def test_clean_paragraphs_drops_multi_paragraph_illustration_with_copyright() -> None:
    paras = [
        "It was late.",
        "[Illustration:",
        "“He came down to see the place”",
        "[_Copyright 1894 by George Allen._]]",
        "This was invitation enough.",
    ]
    assert clean_paragraphs(paras) == ["It was late.", "This was invitation enough."]


def test_clean_paragraphs_drops_copyright_block() -> None:
    assert clean_paragraphs(["[_Copyright 1894 by George Allen._]", "Text."]) == ["Text."]


def test_clean_paragraphs_drops_stray_bracket_and_markers() -> None:
    paras = ["]", "It is a truth.", "II.", "* * *", "I.", "Mr. Bennet replied."]
    assert clean_paragraphs(paras) == ["It is a truth.", "Mr. Bennet replied."]


def test_clean_paragraphs_keeps_brackets_inside_normal_text() -> None:
    assert clean_paragraphs(["He said [quietly] no."]) == ["He said [quietly] no."]


def test_split_sections_skips_section_left_empty_by_cleaning() -> None:
    body = "CHAPTER I.\n\n[Illustration]\n\nCHAPTER II.\n\nReal text here.\n"
    sections = split_sections(body, CHAPTER_PATTERN, 3)
    assert [(s.title, s.paragraphs) for s in sections] == [("CHAPTER II.", ["Real text here."])]
