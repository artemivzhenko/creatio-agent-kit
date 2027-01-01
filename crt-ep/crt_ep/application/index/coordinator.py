"""One refresh of a workspace: one look at the disk, then each package against it.

The steps of a package are detect and plan (`plan.py`), build (`build.py`) and commit (the store). Nobody is told anything: a package keeps what its items were
made from (`inputs.py`), the digest of the names its texts were matched with, and that of the look all of it is in line with. So it sees by itself that it is
behind, also when it was refreshed alone, saved late, or not at all.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import datetime

from crt_ep.application.ports.files import Look, WorkspaceFiles
from crt_ep.application.ports.kinds import Kinds
from crt_ep.application.ports.store import Entry, Head, Store, WholeStore
from crt_ep.domain.schema.identity import NodeId, key_of
from crt_ep.shared.text import digest

from .build import Around, build, cultures, digest_of_strings, matched_again
from .inputs import Now, Reading, behind
from .plan import Changes, Known, by_place, complete, detect, must_rebuild, primary_culture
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
    unsettled: tuple[str, ...] = ()  # what is not as the look has it, though this call made it: the next one tries again


@dataclass(frozen=True)
class Refreshed:
    states: list[State]
    store: WholeStore  # where the rows are: the store, or the spare one
    stale: str = ""  # why the store could not take them
    unseen: dict[str, str] = field(default_factory=dict)  # package -> why it is as it was last seen
    unread: tuple[str, ...] = ()  # files that did not open for the schemas or the names: what they declare is missing in every package
    looked: str = ""  # the digest of the look this call began with
    open: frozenset[str] = frozenset()  # packages this call could not bring in line
    held: str = ""  # and of the one the packages were held against: another one when some of them are remembered

    @property
    def is_incomplete(self) -> bool:
        """This call did not see all there is."""
        return bool(self.unseen or self.unread)

    def is_of(self, now: str) -> bool:
        """Whether a look taken after the rows were read shows the workspace they were made from: its digest, and that of every head the rows were read with, for another process may have saved meanwhile.
        A head without a digest is one of those only where this call left it so itself (`open`): some file did not open for it, and the answer says so."""
        return now == self.looked and all(state.package in self.unseen or state.head.get("seen") in (self.held, "" if state.package in self.open else self.held) for state in self.states)


class _Closed(Exception):
    """The descriptor of a package did not open, or is none. The store has refusals of its own, and they can be of the same type."""


def refresh(parts: Parts, *, rebuild: bool = False, platform: str | None = None, whole: bool = False, spare: Callable[[], WholeStore] | None = None) -> Refreshed:
    """`platform`: another version than the stored one makes every entry anew; None keeps it. `whole`: the entries of an unchanged package are
    loaded as well. `spare` makes a store for this call when one of its packages cannot be seen or nothing can be written in the workspace; without it the error goes to
    the caller, that of a package after the others were made."""
    files, store, stale, unseen = parts.files, parts.store, "", {}  # unseen: package -> its error
    states = [State(package, store.head(package)) for package in files.packages]
    registry = "|".join(parts.kinds.names())

    def is_good(head: Head) -> bool:
        return not rebuild and bool(head.get("seen")) and not must_rebuild(head, registry, platform) and head["culture"] == primary_culture(head["cultures"], parts.culture)

    first, look, closed = _work(parts, states, is_good)
    unread, other = (), None
    if closed is not None:
        unseen = dict(closed)
        around, stand = _around(parts, look, closed), {}
        unread = tuple(sorted(path for path in around.unread if not any(f"{path}/".startswith(f"{look.path(package)}/") for package in unseen)))
        for at, state in enumerate(states):
            if state.package in unseen:
                continue
            try:
                try:
                    states[at] = made = _update(parts, state, around, registry, platform, rebuild)
                    if made.entries is not None:
                        store.save(state.package, made.head, made.entries)
                    elif made.head["seen"] != state.head.get("seen"):
                        stand[state.package] = made.head
                except store.refusals as error:
                    if spare is None:
                        raise
                    stale = _said(error)
                    if states[at] is state:  # its rows could not be asked for: this answer is made from the disk, for the version that is known
                        other = other or spare()
                        states[at] = _update(replace(parts, store=other), state, around, registry, state.head.get("platform") if platform is None else platform, True)
            except _Closed as error:  # from the second one as well: then both are said, and the package stays as it was last seen
                unseen[state.package] = error.__cause__
        if stand:
            store.confirm(stand)
    looked = first.digest, _open(states), look.digest
    _forget_gone(files, store)
    own_errors = [error for package, error in unseen.items() if package in files.packages]  # another package is only said: no row of it is asked for
    if own_errors and spare is None:
        raise own_errors[0]
    if whole or stale or own_errors:
        states = _with_rows(store, states)
    said = {package: _said(error) for package, error in unseen.items()}
    if not stale and not own_errors:
        return Refreshed(states, store, "", said, unread, *looked)
    other = other or spare()
    try:
        for state in filter(_is_known, states):
            other.save(state.package, state.head | {"unseen": said.get(state.package, "")}, state.entries)
    finally:
        store.close()
    return Refreshed(states, other, stale, said, unread, *looked)


def _open(states: Iterable[State]) -> frozenset[str]:
    return frozenset(state.package for state in states if not state.head.get("seen"))


def _is_known(state: State) -> bool:
    """Not without a head: the store of this call says then, as any does, that it does not have the package."""
    return bool(state.head)


def _said(error: Exception) -> str:
    return str(error) or type(error).__name__


def _work(parts: Parts, states: list[State], is_good: Callable[[Head], bool]) -> tuple[Look, Look, Mapping[str, OSError] | None]:
    """The look, what the packages are held against, and those that cannot be looked at: they are in the second one as they were last seen, or their names would be gone. None: all is in line."""
    store, look = parts.store, parts.files.look()  # at the whole workspace, also for one package: what its items were made from can lie in any other
    if look.unseen:
        return look, look.remembering({package: store.files(package) if store.head(package) else {} for package in look.unseen}), look.unseen
    return look, look, None if all(is_good(state.head) and state.head["seen"] == look.digest for state in states) else {}


def _forget_gone(files: WorkspaceFiles, store: Store) -> None:
    """The rows of the packages that are no longer there, when the workspace was asked for. The disk is asked after the store: a package that arrived and was saved
    by another call meanwhile is there."""
    gone = set() if files.is_one else store.packages() - set(files.packages)
    if gone:  # shortcut: one that comes back after this look and is saved before the delete loses its rows, and the next call builds it again; the save it was seen with would have to go into the delete
        look = files.look()
        store.forget(gone - {folder for folder in look.folders if look.stamp(look.path(folder, "descriptor.json"))})


def _with_rows(store: Store, states: list[State]) -> list[State]:
    """With the rows of the packages this call did not make, and the head that belongs to them: another process may have saved since, and then this is its head."""
    lacking = [state.package for state in states if state.entries is None]  # whether there are rows is for the head to say that is read with them
    with store.reading() if lacking else nullcontext():
        heads = {package: store.head(package) for package in lacking}
        rows = {package: store.entries(package) if head else {} for package, head in heads.items()}
    return [replace(state, head=heads.get(state.package, state.head), entries=rows.get(state.package, state.entries)) for state in states]


def _around(parts: Parts, look: Look, unseen: Iterable[str]) -> Around:
    schemas, unread, _ = parts.files.schemas(look)
    reading = Reading(parts.files, look)
    found = symbols(reading, schemas)
    return Around(Now(look, schemas), parts.kinds.over(schemas), found,
                  digest([sorted(found.names.items()), sorted(found.spellings.items()), sorted(found.types.items())]),
                  unread.union(reading.unread, map(look.path, unseen)))


def _update(parts: Parts, state: State, around: Around, registry: str, platform: str | None, rebuild: bool) -> State:
    """The package as it is now, not saved; without entries when its rows stand as they are."""
    began, files, store, look, package = parts.now(), parts.files, parts.store, around.now.look, state.package
    disk, reading, before = look.snapshot(package), Reading(files, look), {}
    descriptor, strings = look.stamp(look.path(package, "descriptor.json")), digest_of_strings(look, package)
    counts = state.head["cultures"] if strings == state.head.get("strings") else cultures(reading, package)
    culture = primary_culture(counts, parts.culture)
    with store.reading():
        head = store.head(package)  # once more: what is decided here is about these rows, whoever saved since
        rebuild = rebuild or must_rebuild(head, registry, platform)
        was = Known(head, store.files(package), store.made_from(package)) if head else Known()
        todo = complete(detect(disk, was.files, rebuild), was, around.now, around.names_digest, culture)
        is_new = bool(todo) or rebuild or (descriptor, culture, strings) != (head.get("descriptor"), head.get("culture"), head.get("strings"))
        if is_new and head:
            before = store.entries(package)
    entries = {}
    if is_new:
        try:
            described = files.package(package)  # before the work: it may not open
        except (OSError, ValueError) as error:
            raise _Closed from error
        platform = head.get("platform", "") if platform is None else platform
        for node in sorted(disk, key=by_place):
            entries[node] = (build(files, around, node, culture, platform) if node in todo.build else
                             matched_again(files, around, node, before[node]) if node in todo.match else before[node])
        now = parts.now()
        head = {"registry": registry, "package": described.name, "version": described.version, "platform": platform,
                "depends_on": [needed.name for needed in described.depends_on], "uid": described.uid, "depends_on_uids": [needed.uid for needed in described.depends_on], "descriptor": descriptor, "culture": culture, "cultures": dict(sorted(counts.items())), "strings": "" if reading.unread else strings,
                "built": now.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round((now - began).total_seconds(), 2)}
    unsettled = {f"{path} could not be read": "" for path in reading.unread}
    unsettled |= {what: f" ({key_of(node)})" for node in entries for what in behind(node, entries[node]["made_from"], around.now)}
    seen = "" if unsettled or around.unread else look.digest
    return State(package, head | {"names": around.names_digest, "seen": seen}, entries if is_new else None, todo.changes, tuple(what + item for what, item in unsettled.items()))
