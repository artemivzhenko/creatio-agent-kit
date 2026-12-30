"""One refresh of a workspace: every package against the disk, then what one changed is told to the others.

The steps of a package are detect and plan (`plan.py`), build (`build.py`) and commit (the store). A `State` is a value: the one after the first pass stays
as it was.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

from crt_ep.application.ports.files import Look, WorkspaceFiles
from crt_ep.application.ports.kinds import Kinds
from crt_ep.application.ports.store import Entry, Head, Store, WholeStore
from crt_ep.domain.schema.identity import NodeId

from .build import Around, build, cultures, matched_again
from .inputs import Reading
from .plan import INDEX_FORMAT, Changes, FirstLook, by_place, complete, first_look, primary_culture, read_again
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
    files, store, stale = parts.files, parts.store, ""
    states = [State(package, store.head(package)) for package in files.packages]
    registry = "|".join(parts.kinds.names())

    def refused(error: Exception) -> None:
        nonlocal stale
        if spare is None:
            raise error
        stale = str(error) or type(error).__name__

    def first(state: State, look: Look, told: frozenset[str], rebuild: bool) -> FirstLook:
        stored = {node: entry["files"] for node, entry in state.entries.items()} if state.entries is not None else store.files(state.package) if state.head else {}
        return first_look(look.snapshot(state.package), stored, state.head, told, registry, platform, rebuild)

    # One look, older than everything that is read: a later edit is always a change next time. For a package alone the others are looked at when it has work.
    is_whole = files.all_packages() <= set(files.packages)
    look = files.look(None if is_whole else files.packages)
    if not is_whole and any(not first(state, look, frozenset(), rebuild).is_empty for state in states):
        look = files.look()
    for error in look.unseen.values():
        refused(error)
    unseen = frozenset(look.unseen)
    if unseen:  # as they were last seen, or their names would be gone
        look = look.remembering({package: store.files(package) if store.head(package) else {} for package in unseen})
    workspace: Around | None = None

    def around() -> Around:
        nonlocal workspace
        if workspace is None:
            schemas = files.schemas(look)
            reading = Reading(files, look)
            workspace = Around(look, schemas, parts.kinds.over(schemas), *symbols(reading, schemas), frozenset(reading.unread))
        return workspace

    def step(at: int, told: frozenset[str] = frozenset(), rebuild: bool = False) -> None:
        if states[at].package in unseen:
            return
        try:
            found = first(states[at], look, told, rebuild)
            if not found.is_empty:
                states[at] = _update(parts, states[at], found, around(), registry, platform)
                store.save(states[at].package, states[at].head, states[at].entries)
        except store.refusals as error:
            refused(error)

    for at, state in enumerate(states):
        step(at, rebuild=rebuild)
        if whole:
            states[at] = replace(states[at], entries=_entries(store, states[at]))
    alone = list(states)
    for at, state in enumerate(alone):
        told = frozenset().union(*(other.touched for other in alone if other is not state))
        if told:
            step(at, told)
    owed = [state for state in alone if state.touched]
    if owed and not stale and is_whole:
        for state in owed:
            store.acknowledge(state.package, state.touched)
    if not stale:
        return Refreshed(alone, states, store)
    other = spare()
    try:
        for state in states:
            other.save(state.package, state.head, _entries(store, state))
    finally:
        store.close()
    return Refreshed(alone, states, other, stale)


def _entries(store: Store, state: State) -> dict[NodeId, Entry]:
    return state.entries if state.entries is not None else store.entries(state.package) if state.head else {}


def _update(parts: Parts, was: State, found: FirstLook, around: Around, registry: str, platform: str | None) -> State:
    """The package as it is now, not saved."""
    began, files, head, look = parts.now(), parts.files, was.head, around.look
    disk, entries = look.snapshot(was.package), _entries(parts.store, was)
    reading = Reading(files, look)
    counts = cultures(reading, was.package)
    around = replace(around, unread=around.unread | reading.unread)
    culture = primary_culture(counts, parts.culture)
    todo = complete(found, disk, entries, head, culture, list(around.schemas.values()), around.types)

    platform = head.get("platform", "") if platform is None else platform
    kept = {node: entry for node, entry in entries.items() if node in disk}
    after = kept | {node: matched_again(files, around, node, kept[node]) for node in todo.match}
    changed = {*todo.changes.added, *todo.changes.changed}
    read = changed | read_again(todo, kept, after)
    after |= {node: build(files, around, node, culture, platform, around.types.get(node) if node in changed else kept[node].get("types"))
              for node in disk if node in read}

    package, now = files.package(was.package), parts.now()
    head = {"format": INDEX_FORMAT, "registry": registry, "package": package.name, "version": package.version, "platform": platform,
            "depends_on": [needed.name for needed in package.depends_on], "culture": culture, "cultures": dict(sorted(counts.items())),
            "built": now.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round((now - began).total_seconds(), 2),
            **({"touched": sorted(todo.touched)} if todo.touched else {})}
    return State(was.package, head, {node: after[node] for node in sorted(after, key=by_place)}, todo.changes)
