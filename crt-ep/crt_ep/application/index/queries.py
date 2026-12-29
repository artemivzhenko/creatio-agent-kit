"""The questions, answered with data. Each takes the facts of a refreshed store."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from crt_ep.application.ports.files import WorkspaceFiles
from crt_ep.application.ports.kinds import Kinds
from crt_ep.application.ports.store import Binding, Dependent, Entry, Facts, Head, ObjectFact, Referrer, SiteHit
from crt_ep.domain.schema.identity import NodeId


class QueryError(ValueError):
    """A question that cannot be answered as it is asked."""


# ---------- one schema ----------

@dataclass(frozen=True)
class Found:
    node: NodeId
    entry: Entry
    bindings: list[Binding]
    dependents: list[Dependent]
    referrers: list[Referrer]


@dataclass(frozen=True)
class Whereabouts:
    found: list[Found]
    without_descriptor: list[str]  # folders
    on_sites: list[SiteHit]
    skipped: dict[NodeId, str]


def find_schema(facts: Facts, files: WorkspaceFiles, name: str) -> Whereabouts:
    """Where a schema lives and what touches it. A plain C# file answers to its path, its file name or its stem."""
    key, found = name.lower(), []
    for node, entry in facts.named(name):
        file = node.name.lower().rpartition("/")[2]
        if key not in (node.name.lower(), file, file.rpartition(".")[0]):
            continue
        broken = "error" in entry
        found.append(Found(node, entry, *(([], [], []) if broken else (facts.bindings(node), facts.dependents(node), facts.referrers(node)))))
    return Whereabouts(found, files.without_descriptor(name), facts.on_sites(name), facts.unreadable())


# ---------- the lookups ----------

@dataclass(frozen=True)
class Lookup:
    fact: ObjectFact
    replacing: bool
    chain: list[str]  # its parents up to BaseLookup
    own_columns: str  # "" when nothing says it
    bindings: list[Binding]
    users: int


@dataclass(frozen=True)
class Lookups:
    found: list[Lookup]
    undecided: list[tuple[ObjectFact, str | None]]  # and its parent, which is outside the workspace and the stock list
    skipped: dict[NodeId, str]


def lookups(facts: Facts, kinds: Kinds, heads: Iterable[Head]) -> Lookups:
    """Every object whose parent chain reaches BaseLookup, through the objects of the workspace or the stock ones: the list a de-duplication or a
    check of bindings starts from. The stock ones are those of the first package that names a platform version, else of the newest."""
    stock = kinds.stock_lookups(next((head["platform"] for head in heads if head.get("platform")), ""))
    objects = facts.objects()
    parents = {fact.node.name: fact.parent for fact in objects}
    users = facts.referrer_counts()
    bindings: dict[tuple[str, str], list[Binding]] = {}
    for binding in facts.bindings():
        bindings.setdefault((binding.node.package, binding.schema), []).append(binding)

    def is_lookup(name: str, seen: frozenset = frozenset()) -> bool | None:
        """None when the chain leaves the workspace into an object the stock list does not know."""
        if name == "BaseLookup" or name in stock:
            return True
        if name == "BaseEntity" or name in seen:
            return False
        parent = parents.get(name)
        return None if parent is None else is_lookup(parent, seen | {name})

    found, undecided = [], []
    for fact in objects:
        verdict = is_lookup(fact.node.name)
        if verdict is None:
            undecided.append((fact, parents[fact.node.name]))
        if not verdict:
            continue
        chain, parent = [], parents[fact.node.name]  # with several layers the last one says it
        while parent and parent not in chain and parent != "BaseLookup":
            chain.append(parent)
            parent = parents.get(parent)
        own = re.search(r"\((\d+) own\)", fact.summary)  # two facts read back out of words, until the object says them itself (stage 2)
        found.append(Lookup(fact, "replacing" in fact.summary, chain, own.group(1) if own else "",
                            bindings.get((fact.node.package, fact.node.name), []), users.get(fact.node.name, 0)))
    return Lookups(found, undecided, facts.unreadable())


# ---------- a text in the files ----------

@dataclass(frozen=True)
class Line:
    node: NodeId
    kind: str
    number: int
    is_hit: bool
    text: str


@dataclass(frozen=True)
class Hits:
    lines: list[Line]
    unreadable: dict[NodeId, str]  # for the index
    skipped: dict[NodeId, str]  # those and the files the search could not read


def searched(pattern: str, context: int) -> tuple[re.Pattern, re.Pattern]:
    """The pattern for one line and for a whole file; asked before the refresh, so that a wrong question costs nothing."""
    if context < 0:
        raise QueryError("context must be a non-negative integer")
    try:
        return re.compile(pattern), re.compile(pattern, re.MULTILINE)  # `^`/`$` still mean a line's ends
    except re.error as error:
        raise QueryError(f"not a regex: {pattern} ({error})") from error


def find_text(facts: Facts, files: WorkspaceFiles, pattern: tuple[re.Pattern, re.Pattern], kind: str = "", context: int = 0) -> Hits:
    """The lines of every indexed file that match, with `context` lines around each. `kind="resource"` searches resource XML only, which is left out
    otherwise; another one keeps the items of that kind. shortcut: every file is read, fine for 500 schemas; an FTS table when it is too slow."""
    in_line, in_file = pattern
    lines, unreadable = [], facts.unreadable()
    skipped = dict(unreadable)
    for node, item_kind, paths in facts.files_of("" if kind == "resource" else kind):
        for path in paths:
            if path.startswith("Resources/") != (kind == "resource"):
                continue
            try:
                file = files.text(node.package, path)
            except OSError:
                skipped[node] = item_kind
                continue
            if file.binary:
                continue
            if file.refused:
                skipped[node] = item_kind
            elif in_file.search(file.text):  # shortcut: `\A` and `\Z` are judged against the file, not each line; split the lines when a pattern needs them
                lines += _around(node, item_kind, file.text.splitlines(), in_line, context)
    return Hits(lines, unreadable, skipped)


def _around(node: NodeId, kind: str, lines: list[str], pattern: re.Pattern, context: int) -> list[Line]:
    hits = {at for at, line in enumerate(lines) if pattern.search(line)}
    shown = sorted({at for hit in hits for at in range(max(hit - context, 0), min(hit + context, len(lines) - 1) + 1)})
    return [Line(node, kind, at + 1, at in hits, lines[at]) for at in shown]
