"""Word tokenization and normalization shared by the reader and the glossary."""

import re
from collections.abc import Iterator

WORD_PATTERN = r"[^\W\d_]+(?:['’-][^\W\d_]+)*"
_WORD_RE = re.compile(WORD_PATTERN)

FUNCTION_WORDS: frozenset[str] = frozenset(
    {
        "a", "about", "above", "after", "again", "all", "also", "am", "an", "and",
        "any", "are", "aren't", "as", "at", "be", "because", "been", "before",
        "being", "below", "between", "both", "but", "by", "can", "can't", "cannot",
        "could", "couldn't", "did", "didn't", "do", "does", "doesn't", "doing",
        "don't", "down", "during", "each", "either", "else", "every", "few", "for",
        "from", "further", "had", "hadn't", "has", "hasn't", "have", "haven't",
        "having", "he", "he'd", "he'll", "he's", "her", "here", "hers", "herself",
        "him", "himself", "his", "how", "i", "i'd", "i'll", "i'm", "i've", "if",
        "in", "into", "is", "isn't", "it", "it's", "its", "itself", "let's", "may",
        "me", "might", "more", "most", "must", "mustn't", "my", "myself", "neither",
        "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other",
        "ought", "our", "ours", "ourselves", "out", "over", "own", "same", "shall",
        "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so",
        "some", "such", "than", "that", "that's", "the", "their", "theirs", "them",
        "themselves", "then", "there", "there's", "these", "they", "they'd",
        "they'll", "they're", "they've", "this", "those", "through", "to", "too",
        "under", "until", "up", "upon", "us", "very", "was", "wasn't", "we", "we'd",
        "we'll", "we're", "we've", "were", "weren't", "what", "when", "where",
        "which", "while", "who", "whom", "whose", "why", "will", "with", "won't",
        "would", "wouldn't", "yet", "you", "you'd", "you'll", "you're", "you've",
        "your", "yours", "yourself", "yourselves",
    }
)  # fmt: skip


def normalize(word: str) -> str:
    return word.lower().replace("’", "'")


def iter_words(text: str) -> Iterator[str]:
    for match in _WORD_RE.finditer(text):
        yield normalize(match.group())


def glossable_forms(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for word in iter_words(text):
        if word not in FUNCTION_WORDS:
            seen.setdefault(word)
    return list(seen)
