"""Cleaning of raw Project Gutenberg plain-text files."""

import re


class GutenbergFormatError(ValueError):
    """The text does not look like the expected Gutenberg layout."""


_START_RE = re.compile(r"^\*\*\* ?START OF[^\n]*$", re.MULTILINE)
_END_RE = re.compile(r"^\*\*\* ?END OF[^\n]*$", re.MULTILINE)
_TITLE_RE = re.compile(r"^Title:[ \t]*(.+?)[ \t]*$", re.MULTILINE)


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def header_title(raw: str) -> str:
    match = _TITLE_RE.search(normalize_newlines(raw))
    if match is None:
        raise GutenbergFormatError("Title line not found")
    return match.group(1)


def strip_boilerplate(raw: str) -> str:
    text = normalize_newlines(raw)
    start = _START_RE.search(text)
    if start is None:
        raise GutenbergFormatError("START marker not found")
    end = _END_RE.search(text, start.end())
    if end is None:
        raise GutenbergFormatError("END marker not found")
    return text[start.end() : end.start()].strip("\n")
