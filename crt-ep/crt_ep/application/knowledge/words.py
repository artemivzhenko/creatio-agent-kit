"""Lexical tokens and API symbols."""

import re
from collections import Counter

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "how",
    "in", "into", "is", "it", "its", "not", "of", "on", "or", "so", "that", "the",
    "then", "there", "these", "this", "to", "use", "used", "using", "when", "which",
    "with", "you", "your", "we", "do", "does", "can", "will", "would", "should",
    "make", "want", "need", "way", "via",
    # Area words: the UI generation is a filter (area=...), not a search term.
    "creatio", "freedom", "classic", "ui",
}

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_CAMEL_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")


def _split_camel(word: str) -> list[str]:
    return [p.lower() for p in _CAMEL_RE.findall(word) if p]


_SUFFIXES = (("ies", "y"), ("ation", "ate"), ("ing", ""), ("ed", ""), ("s", ""))


def _stem(word: str) -> str:
    """
    Tiny suffix stripper so "pagination" meets "paginate" and "files" meets "file".
    Both the index and the query go through it, so only consistency matters,
    not linguistic accuracy ("page" and "pages" both become "page").
    """
    for suffix, repl in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            word = word[: -len(suffix)] + repl
            break
    if word.endswith("e") and len(word) > 4:
        word = word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    """
    Lexical tokens tuned for API names.

    "crt.OpenLookupPageRequest" yields the whole dotted name, each dotted part,
    and the camelCase pieces, so both "OpenLookupPageRequest" and "lookup page"
    find it. Plain words are stemmed; dotted names are kept verbatim.
    """
    out: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        parts = raw.split(".")
        if len(parts) > 1:
            out.append(raw.lower())
            out.extend(_stem(p.lower()) for p in parts)
        else:
            out.append(_stem(raw.lower()))
        for p in parts:
            sub = _split_camel(p)
            if len(sub) > 1:
                out.extend(_stem(s) for s in sub)
    return [t for t in out if len(t) > 1 and t not in STOPWORDS]


def extract_symbols(text: str) -> Counter:
    """
    API-looking identifiers, original case preserved, for the reverse lookup:
    dotted names (crt.X, sdk.X, Terrasoft.X) and multi-word CamelCase names.
    """
    found: Counter = Counter()
    for raw in _TOKEN_RE.findall(text):
        if "." in raw:
            found[raw] += 1
            continue
        if len(raw) > 3 and len(_split_camel(raw)) > 1 and raw[0].isupper():
            found[raw] += 1
    return found
