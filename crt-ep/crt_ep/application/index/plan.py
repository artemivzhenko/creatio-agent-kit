"""What a refresh has to do in one package. Pure: the disk and the store are values here."""

from __future__ import annotations

from dataclasses import dataclass, replace

from crt_ep.application.ports.files import Snapshot, Stats
from crt_ep.application.ports.store import Entry, Head
from crt_ep.domain.schema.identity import Identity, NodeId, with_descendants
from crt_ep.domain.schema.names import folded

INDEX_FORMAT = 9  # the entries are those of the current tree under this number; what each number brought is written there


@dataclass(frozen=True)
class Changes:
    """`changed`: other files, or every item when none of the old entries is good any more. In the order of the disk."""
    added: tuple[NodeId, ...] = ()
    changed: tuple[NodeId, ...] = ()
    removed: tuple[NodeId, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.added or self.changed or self.removed)


@dataclass(frozen=True)
class FirstLook:
    """What sizes and times say, before anything of the package is read or loaded."""
    changes: Changes
    told: frozenset[str]  # what other packages changed
    rebuild: bool  # no old entry is good any more
    has_new_format: bool  # then the head is written even without an item

    @property
    def is_empty(self) -> bool:
        """Nothing to do."""
        return not (self.changes or self.told or self.has_new_format)


@dataclass(frozen=True)
class Plan:
    changes: Changes
    match: tuple[NodeId, ...]  # kept, but the names are looked for in their texts again
    names: frozenset[str]  # who mentions one of these is read again as well: `read_again`
    touched: frozenset[str]  # what the other packages have to hear of


# ---------- why everything is read again ----------

def must_rebuild(head: Head, registry: str, platform: str | None) -> bool:
    """`platform`: None when the call names no version. The culture is another reason: `complete`."""
    return head.get("format") != INDEX_FORMAT or head.get("registry") != registry or (platform is not None and platform != head.get("platform", ""))


def primary_culture(counts: dict[str, int], of_project: str | None) -> str:
    """The culture with the most keys; a tie goes to that of the project, then en-US, then the first by name."""
    top = max(counts.values(), default=0)
    tied = sorted(culture for culture, keys in counts.items() if keys == top) or [of_project or "en-US"]
    return next((culture for culture in (of_project, "en-US") if culture in tied), tied[0])


# ---------- what changed, and what follows ----------

def detect(disk: Snapshot, stored: dict[NodeId, Stats], rebuild: bool) -> Changes:
    return Changes(tuple(node for node in disk if node not in stored),
                   tuple(node for node, files in disk.items() if node in stored and (rebuild or stored[node] != files)),
                   tuple(sorted((node for node in stored if node not in disk), key=by_place)))


def first_look(disk: Snapshot, stored: dict[NodeId, Stats], head: Head, told: frozenset[str], registry: str, platform: str | None, rebuild: bool) -> FirstLook:
    """`rebuild`: asked for by the caller; the head has reasons of its own."""
    rebuild = rebuild or must_rebuild(head, registry, platform)
    return FirstLook(detect(disk, stored, rebuild), told, rebuild, has_new_format=head.get("format") != INDEX_FORMAT)


def complete(look: FirstLook, disk: Snapshot, entries: dict[NodeId, Entry], head: Head, culture: str, schemas: list[Identity], types: dict[NodeId, list[str]]) -> Plan:
    """For a look that is not empty: only then the entries are loaded, `entries` as they were, and the culture is known. A changed object stands for its
    descendants too: a query that names only a child reads the columns of the base. A C# type that arrived in or left a file joins `touched` and triggers
    `match`; a reference holds a path, never a type, so moved types do not join `names`."""
    changes, own = look.changes, frozenset()
    if look.rebuild or culture != head.get("culture"):  # every caption was read in another culture
        known = {*changes.added, *changes.changed}
        changes = replace(changes, changed=(*changes.changed, *(node for node in disk if node not in known)))
    else:
        own = frozenset(folded(node.name) for node in changes.added + changes.removed if node.collection != "Data") | frozenset(
            folded(node.name) for node in changes.changed if entries.get(node, {}).get("kind") == "object")
    moved = frozenset().union(*(set(entries.get(node, {}).get("types", ())) ^ set(types.get(node, ()))
                                for node in changes.added + changes.changed + changes.removed if node.collection == "Files")) if entries else frozenset()
    # The set of names changed: every item may now refer to a new name, or to one that is gone.
    read = {*changes.added, *changes.changed}
    match = tuple(node for node in entries if node in disk and node not in read) if changes.added or changes.removed or moved or look.told else ()
    return Plan(changes, match, with_descendants(own | look.told, schemas), frozenset(head.get("touched", ())) | own | moved)


def read_again(todo: Plan, before: dict[NodeId, Entry], after: dict[NodeId, Entry]) -> set[NodeId]:
    """The kept items that mention one of the plan's names: they did when they were read last, or they do now that they were matched again."""
    return {node for node, entry in after.items() if todo.names & {folded(name) for name in before[node].get("refs", []) + entry.get("refs", [])}}


def by_place(node: NodeId) -> tuple[bool, str, str]:
    """Bindings after everything else, a schema before the script of its name, as the store has them."""
    return node.collection == "Data", node.name, node.collection
