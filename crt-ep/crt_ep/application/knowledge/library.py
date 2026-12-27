"""The recipe index."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from crt_ep.application.knowledge.recipes import Recipe, parse
from crt_ep.application.knowledge.words import tokenize
from crt_ep.application.ports.knowledge import Knowledge

# Ranking weights. BM25 runs over the code body; a query term appearing in the
# title or in the header comment earns a flat bonus on top. Folding all three
# fields into one term-frequency pool ranked badly: BM25 saturates quickly, so a
# passing mention in a long file could outrank an exact title match.
W_TITLE_HIT = 4.5
W_DESC_HIT = 0.9
# In a recipe collection the title states the topic and the body is only
# supporting evidence, so the body score is scaled down rather than left to
# dominate through sheer repetition of common words like "event" or "listener".
W_BODY_SCALE = 0.5
# Documents matching only one term of a multi-word query are damped by coverage.
COVERAGE_FLOOR = 0.35
# Without an area filter, a platform question ("upload a file") must not be
# answered by a clio command page ("upload-file"); the CLI pages are long and
# word-dense, so they are scaled down unless the query names clio or a command.
W_CLIO_UNFILTERED = 0.6


class Library:
    def __init__(self, source: Knowledge):
        self.recipes: dict[str, Recipe] = {}
        self._df: Counter = Counter()
        self._symbol_index: dict[str, dict[str, int]] = defaultdict(dict)
        self._avg_len = 1.0
        self.unreadable: list[str] = []
        self.skipped: list[str] = []  # the unreadable ones, and those that have no header
        for file in source.files():
            if file.text is None:
                self.unreadable.append(f"{file.path}: {file.error}")
                self.skipped.append(self.unreadable[-1])
                continue
            recipe, missing = parse(file)
            if missing:
                self.skipped.append(f"{file.path}: no header block, title derived from filename")
            self.recipes[recipe.id] = recipe
        self._finalize()

    def _finalize(self) -> None:
        for r in self.recipes.values():
            for tok in r.tf:
                self._df[tok] += 1
            for sym, count in r.symbols.items():
                self._symbol_index[sym.lower()][r.id] = count
        total = sum(r.length for r in self.recipes.values())
        self._avg_len = (total / len(self.recipes)) if self.recipes else 1.0

    # -- querying ----------------------------------------------------------- #

    def search(self, query: str, area: str | None = None, limit: int = 8) -> list[tuple[Recipe, float]]:
        """BM25 over the weighted fields."""
        terms = tokenize(query)
        if not terms:
            return []
        unique = list(dict.fromkeys(terms))
        n = len(self.recipes) or 1
        k1, b = 1.2, 0.75
        damp_clio = not area and "clio" not in unique and "-" not in query

        scored: list[tuple[Recipe, float]] = []
        for r in self.recipes.values():
            if area and r.area.lower() != area.lower():
                continue

            body = 0.0
            matched = 0
            for term in unique:
                f = r.tf.get(term, 0)
                if not f:
                    continue
                matched += 1
                df = self._df.get(term, 0)
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                denom = f + k1 * (1 - b + b * (r.length / self._avg_len))
                body += idf * (f * (k1 + 1)) / denom

            if not matched:
                continue

            title_hits = sum(1 for t in unique if t in r.title_terms)
            desc_hits = sum(1 for t in unique if t in r.desc_terms)

            # A document matching one term out of four is rarely the answer.
            coverage = matched / len(unique)
            damp = COVERAGE_FLOOR + (1 - COVERAGE_FLOOR) * coverage

            score = (
                W_BODY_SCALE * body
                + W_TITLE_HIT * title_hits
                + W_DESC_HIT * desc_hits
            ) * damp
            if damp_clio and r.area == "Clio":
                score *= W_CLIO_UNFILTERED
            scored.append((r, score))

        scored.sort(key=lambda pair: (-pair[1], pair[0].id))
        return scored[:limit]

    def find_api(self, symbol: str, limit: int = 12) -> list[tuple[Recipe, int]]:
        """Which recipes mention this API symbol, most-mentions first."""
        key = symbol.strip().lower()
        hits = dict(self._symbol_index.get(key, {}))

        if not hits:
            # Fall back to a suffix / substring match: "OpenLookupPageRequest"
            # should still find "crt.OpenLookupPageRequest".
            for indexed, refs in self._symbol_index.items():
                if key and (indexed.endswith("." + key) or key in indexed):
                    for rid, count in refs.items():
                        hits[rid] = hits.get(rid, 0) + count

        out = [(self.recipes[rid], c) for rid, c in hits.items() if rid in self.recipes]
        out.sort(key=lambda pair: (-pair[1], pair[0].id))
        return out[:limit]

    def get(self, recipe_id: str) -> Recipe | None:
        rid = recipe_id.strip().strip("/")
        if rid in self.recipes:
            return self.recipes[rid]
        # Tolerate an extension, a leading slash, or just the file name.
        rid_noext = rid.rsplit(".", 1)[0]
        if rid_noext in self.recipes:
            return self.recipes[rid_noext]
        matches = self.same_name(rid_noext)
        if len(matches) == 1:
            return matches[0]
        return None

    def same_name(self, name: str) -> list[Recipe]:
        """Recipes whose file name is `name`, e.g. the Classic and Freedom twins."""
        name = name.strip().strip("/").rsplit(".", 1)[0]
        return [r for r in self.recipes.values() if r.id.endswith("/" + name)]

    def list(self, area: str | None = None, topic: str | None = None) -> list[Recipe]:
        out = [
            r
            for r in self.recipes.values()
            if (not area or r.area.lower() == area.lower())
            and (not topic or r.topic.lower() == topic.lower())
        ]
        out.sort(key=lambda r: r.id)
        return out

    def areas(self) -> dict[str, dict[str, int]]:
        """area -> topic -> recipe count."""
        tree: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for r in self.recipes.values():
            tree[r.area][r.topic or "(root)"] += 1
        return {a: dict(sorted(t.items())) for a, t in sorted(tree.items())}
