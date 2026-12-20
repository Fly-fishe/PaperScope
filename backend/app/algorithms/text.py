"""Text normalisation, tokenisation and sentence splitting shared by all modules.

`normalize` and the stop-word list come from the CLI prototype so that page offsets
produced by the application match the prototype's citation checker.
"""

from __future__ import annotations

import re
import unicodedata

STOP_WORDS = set(
    "a an and are as at be been by can did do does for from had has have how in into is it its may of on or "
    "paper papers study studies than that the their them then there these they this those to use used using was "
    "were what when where which who why will with would we our us also such both each other more most not no "
    "only own same so too very just but if about above after again against all am any because before being "
    "below between during further here i me my once out over under until up you your he she him her his hers".split()
)
WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-\.]*[A-Za-z0-9]|[A-Za-z0-9]")
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", text)
    return " ".join(text.split())


def stem(word: str) -> str:
    """A small suffix stripper; enough to align plural and verb forms for latent vectors."""
    for suffix, keep in (("ational", "ate"), ("ization", "ize"), ("iveness", "ive"), ("fulness", "ful"),
                         ("ousness", "ous"), ("ments", "ment"), ("ings", ""), ("ing", ""), ("edly", ""),
                         ("ies", "y"), ("ied", "y"), ("sses", "ss"), ("ed", ""), ("es", "e"), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            if suffix == "s" and word.endswith(("ss", "us", "is")):
                return word
            return word[: len(word) - len(suffix)] + keep
    return word


def words(text: str) -> list[str]:
    """Content words in order, lower-cased, stop words removed, hyphenated forms split."""
    out = []
    for token in WORD.findall(text.lower()):
        for part in token.split("-"):
            if part not in STOP_WORDS and len(part) >= 2:
                out.append(part)
    return out


def terms(text: str) -> set[str]:
    return set(words(text))


def stems(text: str) -> list[str]:
    return [stem(word) for word in words(text)]


def sentences(text: str) -> list[tuple[int, int, str]]:
    """Split normalised text into (start, end, sentence) spans that slice back into `text`."""
    spans = []
    start = 0
    for match in SENTENCE_BREAK.finditer(text):
        end = match.start()
        if text[start:end].strip():
            spans.append((start, end, text[start:end]))
        start = match.end()
    if text[start:].strip():
        spans.append((start, len(text), text[start:]))
    return spans


def is_technical(token: str) -> bool:
    """Acronyms, model names, formulas, gene-like identifiers and standard numbers."""
    return bool(
        re.search(r"\d", token)
        or (len(token) >= 2 and token.isupper())
        or re.search(r"[a-z][A-Z]", token)
        or ("-" in token and any(c.isupper() for c in token))
    )


def raw_tokens(text: str) -> list[str]:
    return TOKEN.findall(text)
