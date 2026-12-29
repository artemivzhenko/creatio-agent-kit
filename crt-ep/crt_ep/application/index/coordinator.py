"""One refresh of a workspace: every package against the disk, then what one changed is told to the others.

The steps of a package are detect and plan (`plan.py`), build (`build.py`) and commit (the store). A `State` is a value: the one after the first pass stays
as it was.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

from crt_ep.application.ports.files import Snapshot, WorkspaceFiles
from crt_ep.application.ports.kinds import Kinds
from crt_ep.application.ports.store import Entry, Head, Store, WholeStore
from crt_ep.domain.schema.identity import NodeId

from .build import build, matched_again
from .plan import INDEX_FORMAT, Changes, by_place, complete, first_look, primary_culture, read_again
from .symbols import symbols


@dataclass(frozen=True)
class Parts:
    """What a refresh needs from outside, bound to one workspace."""
    files: WorkspaceFiles
    kinds: Kinds
    store: WholeStore
    now: Callable[[], datetime]
    culture: str | None = None  # of the project


@dataclass(frozen=True)
class State:
    """What is known of one package."""
    package: str
    head: Head = field(default_factory=dict)
    entries: dict[NodeId, Entry] | None = None  # None: still in the store
    changes: Changes = Changes()

    @property
    def touched(self) -> frozenset[str]:
        """What the other packages have not heard of yet."""
        return frozenset(self.head.get("touched", ()))


@dataclass(frozen=True)
class Refreshed:
    first: list[State]  # after the first pass: what each package changed by itself
    states: list[State]
    store: WholeStore  # where the rows are: the store, or the spare one
    stale: str = ""  # why the store could not take them


def refresh(parts: Parts, *, rebuild: bool = False, platform: str | None = None, whole: bool = False, spare: Callable[[], WholeStore] | None = None) -> Refreshed:
    """`platform`: another version than the stored one makes every entry anew; None keeps it. `whole`: the entries of an unchanged package are
    loaded as well. `spare` makes a store for this call when nothing can be written in the workspace; without it the error goes to the caller."""
    parts.files.forget()  # an edit inside a descriptor moves no folder time, so neither scan would see it; once a call, not once a package
    parts.kinds.forget()
    states, stale = [State(package, parts.store.head(package)) for package in parts.files.packages], ""
    disks: dict[str, Snapshot] = {}  # all snapshots before any name read: a later edit is always a change next time
    for package in parts.files.packages:
        try:
            disks[package] = parts.files.snapshot(package)
        except parts.store.refusals as error:
            if spare is None:
                raise
            stale = str(error)
    table: tuple[dict[str, str], dict[NodeId, list[str]]] | None = None

    def names_and_types() -> tuple[dict[str, str], dict[NodeId, list[str]]]:
        nonlocal table
        if table is None:
            table = symbols(parts.files, disks)
        return table

    def step(at: int, told: frozenset[str] = frozenset(), rebuild: bool = False) -> None:
        nonlocal stale
        if states[at].package not in disks:
            return
        try:
            after = _update(parts, states[at], disks[states[at].package], names_and_types, rebuild, platform, told)
            if after:
                states[at] = after
                parts.store.save(after.package, after.head, after.entries)
        except parts.store.refusals as error:
            if spare is None:
                raise
            stale = str(error)

    for at, state in enumerate(states):
        step(at, rebuild=rebuild)
        if whole:
            states[at] = replace(states[at], entries=_entries(parts.store, states[at]))
    first = list(states)
    for at, state in enumerate(first):
        told = frozenset().union(*(other.touched for other in first if other is not state))
        if told:
            step(at, told)
    owed = [state for state in first if state.touched]
    if owed and not stale and {state.package for state in first} >= parts.files.all_packages():
        for state in owed:
            parts.store.acknowledge(state.package, state.touched)
    if not stale:
        return Refreshed(first, states, parts.store)
    store = spare()
    try:
        for state in states:
            store.save(state.package, state.head, _entries(parts.store, state))
    finally:
        parts.store.close()
    return Refreshed(first, states, store, stale)


def _entries(store: Store, state: State) -> dict[NodeId, Entry]:
    return state.entries if state.entries is not None else store.entries(state.package) if state.head else {}


def _update(parts: Parts, was: State, disk: Snapshot, names_and_types: Callable[[], tuple[dict[str, str], dict[NodeId, list[str]]]],
            rebuild: bool, platform: str | None, told: frozenset[str]) -> State | None:
    """The package as it is now, not saved; None when nothing has to be done."""
    began, files, head = parts.now(), parts.files, was.head
    registry = "|".join(parts.kinds.names())
    stored = {node: entry["files"] for node, entry in was.entries.items()} if was.entries is not None else parts.store.files(was.package) if head else {}
    look = first_look(disk, stored, head, told, registry, platform, rebuild)
    if look.is_empty:
        return None
    entries = _entries(parts.store, was)
    counts = files.cultures(was.package)
    culture = primary_culture(counts, parts.culture)
    names, types = names_and_types()
    todo = complete(look, disk, entries, head, culture, files.identities(), types)

    platform = head.get("platform", "") if platform is None else platform
    kept = {node: entry for node, entry in entries.items() if node in disk}
    after = kept | {node: matched_again(files, node, kept[node], names) for node in todo.match}
    changed = {*todo.changes.added, *todo.changes.changed}
    read = changed | read_again(todo, kept, after)
    after |= {node: build(files, parts.kinds, node, stats, names, culture, platform,
                          types.get(node) if node in changed else kept[node].get("types"))
              for node, stats in disk.items() if node in read}

    package, now = files.package(was.package), parts.now()
    head = {"format": INDEX_FORMAT, "registry": registry, "package": package.name, "version": package.version, "platform": platform,
            "depends_on": [needed.name for needed in package.depends_on], "culture": culture, "cultures": dict(sorted(counts.items())),
            "built": now.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round((now - began).total_seconds(), 2),
            **({"touched": sorted(todo.touched)} if todo.touched else {})}
    return State(was.package, head, {node: after[node] for node in sorted(after, key=by_place)}, todo.changes)
