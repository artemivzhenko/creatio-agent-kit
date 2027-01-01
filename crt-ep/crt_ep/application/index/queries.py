"""The questions, answered with data. Each takes the facts of a refreshed store."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from crt_ep.application.ports.files import WorkspaceFiles
from crt_ep.application.ports.kinds import Kinds
from crt_ep.application.ports.store import Binding, Dependent, Entry, Facts, Head, ObjectFact, Referrer, SiteHit
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.names import folded
from crt_ep.shared.errors import QueryError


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
    skipped: dict[NodeId, str]  # those of which something could not be read
    half_read: dict[NodeId, str] = field(default_factory=dict)  # those of them that are shown all the same


def find_schema(facts: Facts, files: WorkspaceFiles, name: str) -> Whereabouts:
    """Where a schema lives and what touches it. A plain C# file answers to its path, its file name or its stem."""
    key, found = folded(name), []
    for node, entry in facts.named(name):
        file = folded(node.name).rpartition("/")[2]
        if key not in (folded(node.name), file, file.rpartition(".")[0]):
            continue
        broken = "error" in entry
        found.append(Found(node, entry, *(([], [], []) if broken else (facts.bindings(node), facts.dependents(node), facts.referrers(node)))))
    half, is_here = facts.half_read(), any(one.node.collection == "Schemas" for one in found)  # a site knew it before the workspace did
    return Whereabouts(found, files.without_descriptor(name), [] if is_here else facts.on_sites(name), facts.unreadable() | half, half)


# ---------- the lookups ----------

@dataclass(frozen=True)
class Lookup:
    fact: ObjectFact
    replacing: bool
    chain: list[str]  # its parents up to BaseLookup
    own_columns: str  # "" when nothing says it
    bindings: list[Binding]
    users: int
    mentioned: int


@dataclass(frozen=True)
class Lookups:
    found: list[Lookup]
    undecided: list[tuple[ObjectFact, str | None]]  # and its parent, which is outside the workspace and the stock list
    skipped: dict[NodeId, str]  # as above
    half_read: dict[NodeId, str] = field(default_factory=dict)


def lookups(facts: Facts, kinds: Kinds, heads: Iterable[Head]) -> Lookups:
    """Every object whose parent chain reaches BaseLookup, through the objects of the workspace or the stock ones: the list a de-duplication or a
    check of bindings starts from. The stock ones are those of the first package that names a platform version, else of the newest."""
    stock = {folded(name) for name in ("BaseLookup", *kinds.stock_lookups(next((head["platform"] for head in heads if head.get("platform")), "")))}
    objects = facts.objects()
    parents = {folded(fact.node.name): fact.parent for fact in objects}
    users = facts.referrer_counts()
    bindings: dict[str, list[Binding]] = {}
    for binding in facts.bindings():
        bindings.setdefault(folded(binding.schema or ""), []).append(binding)  # one can name no object

    def is_lookup(name: str, seen: frozenset = frozenset()) -> bool | None:
        """None when the chain leaves the workspace into an object the stock list does not know."""
        key = folded(name)
        if key in stock:
            return True
        if key == folded("BaseEntity") or key in seen:
            return False
        parent = parents.get(key)
        return None if parent is None else is_lookup(parent, seen | {key})

    found, undecided = [], []
    for fact in objects:
        key, verdict = folded(fact.node.name), is_lookup(fact.node.name)
        if verdict is None:
            undecided.append((fact, parents[key]))
        if not verdict:
            continue
        chain, parent = {}, parents[key]  # with several layers the last one says it
        while parent and folded(parent) not in (*chain, folded("BaseLookup")):
            chain[folded(parent)] = parent
            parent = parents.get(folded(parent))
        own = re.search(r"\((\d+) own\)", fact.summary)  # two facts read back out of words, until the object says them itself (stage 2)
        confirmed, uncertain = users.get(key, (0, 0))
        found.append(Lookup(fact, "replacing" in fact.summary, list(chain.values()), own.group(1) if own else "",
                            bindings.get(key, []), confirmed, uncertain))
    half = facts.half_read()
    return Lookups(found, undecided, facts.unreadable() | half, half)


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
