"""What a refresh has to do in one package. Pure: the disk and the store are values here."""

from __future__ import annotations

from dataclasses import dataclass, field

from crt_ep.application.ports.files import Snapshot, Stats
from crt_ep.application.ports.store import Head, MadeFrom
from crt_ep.domain.schema.identity import NodeId

from .inputs import Now, behind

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
class Known:
    """What the store has of a package."""
    head: Head = field(default_factory=dict)
    files: dict[NodeId, Stats] = field(default_factory=dict)
    made_from: dict[NodeId, MadeFrom] = field(default_factory=dict)


@dataclass(frozen=True)
class Plan:
    changes: Changes
    build: frozenset[NodeId]
    match: frozenset[NodeId]  # kept, but the names are looked for in their texts again

    def __bool__(self) -> bool:
        return bool(self.changes or self.build or self.match)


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


def complete(changes: Changes, was: Known, now: Now, names: str, culture: str) -> Plan:
    """An item is built when its own files changed, or when it was made from something that is another now; the others are matched again when the names changed.
    An item is made from the disk and never from another entry, so nothing follows from what is built: one round is all."""
    stay = was.files.keys() - set(changes.removed)
    if culture != was.head.get("culture"):  # every caption was read in another culture
        changes = Changes(changes.added, tuple(node for node in was.files if node in stay), changes.removed)
    own = {*changes.added, *changes.changed}
    build = own | {node for node in stay - own if any(behind(node, was.made_from[node], now))}
    return Plan(changes, frozenset(build), frozenset(stay - build) if names != was.head.get("names") else frozenset())


def by_place(node: NodeId) -> tuple[bool, str, str]:
    """Bindings after everything else, a schema before the script of its name, as the store has them."""
    return node.collection == "Data", node.name, node.collection
