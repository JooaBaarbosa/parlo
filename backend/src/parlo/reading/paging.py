"""Splitting a book body into sections, paragraphs and pages."""

import re
from dataclasses import dataclass

from parlo.reading.gutenberg import GutenbergFormatError, normalize_newlines
from parlo.reading.words import WORD_PATTERN, iter_words


@dataclass(frozen=True)
class Section:
    title: str
    paragraphs: list[str]


def paragraphs(text: str) -> list[str]:
    blocks = re.split(r"\n[ \t]*\n", normalize_newlines(text))
    result = (" ".join(block.split()) for block in blocks)
    return [p for p in result if p]


_MARKUP_START_RE = re.compile(r"\[(?:Illustration|_)")
_WORD_RE = re.compile(WORD_PATTERN)
_ROMAN_RE = re.compile(r"[IVXLC]+")


def _strip_markup(text: str) -> str:
    """Remove `[Illustration...]` and `[_..._]` blocks, which may nest and span paragraphs."""
    kept: list[str] = []
    position = 0
    while (start := _MARKUP_START_RE.search(text, position)) is not None:
        kept.append(text[position : start.start()])
        depth = 0
        end = None
        for index in range(start.start(), len(text)):
            if text[index] == "[":
                depth += 1
            elif text[index] == "]":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end is None:  # never closed: drop only the rest of its paragraph
            paragraph_end = text.find("\n\n", start.start())
            end = len(text) if paragraph_end < 0 else paragraph_end
        position = end
    kept.append(text[position:])
    return "".join(kept)


def _has_words(paragraph: str) -> bool:
    """True when some word is not a roman numeral marker ("II.", "]" and "* * *" have none)."""
    return any(not _ROMAN_RE.fullmatch(m.group()) for m in _WORD_RE.finditer(paragraph))


def clean_paragraphs(paras: list[str]) -> list[str]:
    """Drop Gutenberg illustration and copyright markup and paragraphs left without words."""
    text = _strip_markup("\n\n".join(paras))
    result = (" ".join(block.split()) for block in text.split("\n\n"))
    return [p for p in result if _has_words(p)]


def split_sections(body: str, pattern: str, max_sections: int) -> list[Section]:
    """Sections with cleaned paragraphs; sections left without text are skipped."""
    body = normalize_newlines(body)
    matches = list(re.finditer(pattern, body, re.MULTILINE))
    if not matches:
        raise GutenbergFormatError("No section title matches the pattern")
    sections: list[Section] = []
    for index, match in enumerate(matches):
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        paras = clean_paragraphs(paragraphs(body[match.end() : stop]))
        if paras:  # empty entries come from the table of contents or bare illustrations
            sections.append(Section(match.group().strip(), paras))
            if len(sections) == max_sections:
                break
    if not sections:
        raise GutenbergFormatError("No section has any text")
    return sections


def paginate(paragraphs: list[str], target_words: int = 400) -> list[list[str]]:
    pages: list[list[str]] = []
    current: list[str] = []
    count = 0
    for paragraph in paragraphs:
        current.append(paragraph)
        count += sum(1 for _ in iter_words(paragraph))
        if count >= target_words:
            pages.append(current)
            current, count = [], 0
    if current:
        pages.append(current)
    return pages
