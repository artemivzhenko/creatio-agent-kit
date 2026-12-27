"""Knowledge queries over a caller-owned source and its current recipe index."""

from __future__ import annotations

from dataclasses import dataclass

from crt_ep.application.knowledge.facts import FACT_ID, paragraphs, search as matching_facts
from crt_ep.application.knowledge.library import Library
from crt_ep.application.knowledge.recipes import Recipe, recipe_part
from crt_ep.application.knowledge.style import find_section, headings
from crt_ep.application.ports.knowledge import Knowledge


class KnowledgeBase:
    def __init__(self, source: Knowledge):
        self.source = source
        self._version = None
        self._library = None

    def inventory(self) -> tuple[dict[str, Recipe], list[str]]:
        base = self._index()
        return base.recipes, base.skipped

    def _index(self) -> Library:
        version = self.source.version()
        if self._library is None or version != self._version:
            self._library = Library(self.source)
            self._version = version
        return self._library


@dataclass(frozen=True)
class Overview:
    place: str
    count: int
    areas: dict[str, dict[str, int]]
    unreadable: list[str]


def overview(kb: KnowledgeBase) -> Overview:
    base = kb._index()
    return Overview(kb.source.place(), len(base.recipes), base.areas(), base.unreadable)


@dataclass(frozen=True)
class Selection:
    name: str
    recipe: Recipe | None
    twins: list[Recipe]
    whole: bool = False
    content: str = ""
    error: str = ""
    traps: str = ""
    size: int | None = None
    part: str = "summary"


def get(kb: KnowledgeBase, name: str, part: str = "", detail: bool = False) -> Selection | Fact:
    if FACT_ID.fullmatch(name):
        return _fact(kb, name)
    return _select(kb._index(), name, part, detail)


def _select(base: Library, name: str, part: str = "", detail: bool = False) -> Selection:
    recipe = base.get(name)
    if recipe is None:
        return Selection(name, None, base.same_name(name))
    whole = detail or part == "all"
    if part or whole:
        try:
            return Selection(name, recipe, [], whole, recipe_part(recipe, part or "all"), part=part or "all")
        except ValueError as error:
            return Selection(name, recipe, [], error=str(error))
    code = recipe_part(recipe, "code")
    size = len(code.splitlines())
    return Selection(name, recipe, [], content=recipe_part(recipe, "summary"), traps=recipe_part(recipe, "traps"), size=size)


PAGE_SIZE = 8


@dataclass(frozen=True)
class Page:
    query: str
    area: str
    limit: int
    offset: int
    total: int
    recipes: list[Recipe]
    single: Selection | None


def search(kb: KnowledgeBase, query: str, area: str = "", limit: int = PAGE_SIZE, offset: int = 0) -> Page:
    base = kb._index()
    limit, offset = max(1, min(limit, 25)), max(offset, 0)
    results = [(r, 0.0) for r in base.list(area=area)] if area and not query.strip() else base.search(query, area=area or None, limit=25)
    single = _select(base, results[0][0].id) if len(results) == 1 else None
    return Page(query, area, limit, offset, len(results), [r for r, _ in results[offset:offset + limit]], single)


def api(kb: KnowledgeBase, symbol: str, limit: int = 10) -> list[tuple[Recipe, int]]:
    return kb._index().find_api(symbol, limit=max(1, min(limit, 25)))


@dataclass(frozen=True)
class Fact:
    name: str
    record: dict | None
    path: str | None = None
    paragraphs: tuple[str, ...] = ()


def _fact(kb: KnowledgeBase, name: str) -> Fact:
    record = next((r for r in kb.source.records() if r["id"] == name.upper()), None)
    path = kb.source.evidence_path(record["card"]) if record and record["card"] else None
    return Fact(name, record, path)


def evidence(kb: KnowledgeBase, name: str) -> Fact:
    fact = _fact(kb, name)
    if fact.path is None:
        return fact
    text = kb.source.evidence_text(fact.path)
    return Fact(name, fact.record, fact.path, paragraphs(fact.record, text))


@dataclass(frozen=True)
class Facts:
    records: list[dict]
    by_id: bool


def facts(kb: KnowledgeBase, query: str, object: str = "", kind: str = "", version: str = "") -> Facts:
    records = matching_facts(kb.source.records(), query, object, kind, version)
    return Facts(records[:10], bool(FACT_ID.fullmatch(query.strip())))


@dataclass(frozen=True)
class Guide:
    name: str
    section: str
    text: str | None
    found: bool
    cut: bool


def style(kb: KnowledgeBase, section: str = "", guide: str = "csharp", detail: bool = False) -> Guide:
    text = kb.source.guide(guide)
    if text and section.strip():
        text = find_section(text, section)
    found = bool(text)
    if text and not section.strip() and not detail:
        text = headings(text)
    return Guide(guide, section, text, found, bool(section.strip()) and not detail)
