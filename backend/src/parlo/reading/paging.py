"""Splitting a book body into sections, paragraphs and pages."""

import re
from dataclasses import dataclass

from parlo.reading.gutenberg import GutenbergFormatError, normalize_newlines
from parlo.reading.words import iter_words


@dataclass(frozen=True)
class Section:
    title: str
    paragraphs: list[str]


def paragraphs(text: str) -> list[str]:
    blocks = re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n"))
    result = (" ".join(block.split()) for block in blocks)
    return [p for p in result if p]


def split_sections(body: str, pattern: str, max_sections: int) -> list[Section]:
    body = normalize_newlines(body)
    matches = list(re.finditer(pattern, body, re.MULTILINE))
    if not matches:
        raise GutenbergFormatError("No section title matches the pattern")
    sections: list[Section] = []
    for index, match in enumerate(matches):
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        paras = paragraphs(body[match.end() : stop])
        if paras:  # empty entries come from the table of contents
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
