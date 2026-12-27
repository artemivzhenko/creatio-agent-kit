"""Platform fact lookup, evidence and ranking."""

import math
import re
from collections import Counter

from crt_ep.application.knowledge.words import tokenize

FACT_ID = re.compile(r"(?:P-(?:[A-Z]?\d+)(?:\.\d+)?|N-\d+)", re.IGNORECASE)


def paragraphs(record: dict, text: str) -> tuple[str, ...]:
    mention = re.compile(rf"(?<![\w-]){re.escape(record['id'])}(?!\w|\.\d)")
    paragraphs = [paragraph for paragraph in re.split(r"\n\s*\n", text) if mention.search(paragraph)]
    return tuple(paragraphs)


def search(records: list[dict], query: str, object: str = "", kind: str = "", version: str = "") -> list[dict]:
    fact_id = query.strip().upper()
    terms = set() if FACT_ID.fullmatch(fact_id) else set(tokenize(query))
    candidates = []
    for record in records:
        if object and object.casefold() not in {name.casefold() for name in record["objects"]}:
            continue
        if kind and kind.casefold() not in {name.casefold() for name in record["kinds"]}:
            continue
        if version and version not in record["scope"]["platform"]:
            continue
        candidates.append(record)
    if FACT_ID.fullmatch(fact_id):
        candidates = [record for record in candidates if record["id"] == fact_id]
    elif query.strip():
        candidates = _rank_facts(candidates, terms)
    return candidates


def _rank_facts(records: list[dict], terms: set[str]) -> list[dict]:
    """Rank matching statements and details by BM25."""
    if not records:
        return []
    documents = [Counter(tokenize(f'{record["statement"]} {record["detail"]}')) for record in records]
    lengths = [sum(document.values()) for document in documents]
    average = sum(lengths) / len(lengths) or 1
    frequencies = Counter(term for document in documents for term in terms & document.keys())
    weights = {term: math.log(1 + (len(records) - count + 0.5) / (count + 0.5))
               for term, count in sorted(frequencies.items())}
    scores = []
    for document, length in zip(documents, lengths):
        norm = 1.2 * (0.25 + 0.75 * length / average)
        scores.append(sum(weight * 2.2 * document[term] / (document[term] + norm)
                          for term, weight in weights.items()))
    order = sorted(range(len(records)), key=scores.__getitem__, reverse=True)
    return [records[index] for index in order if scores[index]]
