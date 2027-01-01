"""What an item was made from, as the store keeps it, and whether that is still so. No other module knows this form.

    {"files":   {path: [size, time in ns] | "" for a folder | null for nothing | "?" for a file that could not be read or changed since the look, that the look does not have, or that is hidden in a closed folder;
                       and for a path that got two answers},
     "lists":   {folder: {pattern: [names]}},
     "schemas": {manager or "": {name or UId: [[place, name, UId, base UId, manager], ...]}},      an empty list is a miss
     "owned":   [the folders of Resources that belong to the item],
     "look":    the digest of the look, for an item that asked something which cannot be written down: any change counts}

A path is held against the look, which is older than every reading: a later edit is a change next time. Lists are what the reader got. So an item that is behind
right after it was made says that the disk moved meanwhile, or that the look does not answer as the disk does.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field

from crt_ep.application.ports.files import Look, Stats, Text, WorkspaceFiles
from crt_ep.application.ports.kinds import Inputs
from crt_ep.application.ports.store import MadeFrom
from crt_ep.domain.schema.identity import Identity, NodeId, by_key, logical_uid

UNREAD = "?"  # equal to nothing: it is tried again


@dataclass(frozen=True)
class Now:
    """The answers of today."""
    look: Look
    schemas: Mapping[str, Identity]
    found_by: Mapping[str, list[str]] = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "found_by", by_key(self.schemas))

    def copies(self, name: str, manager: str) -> list[list]:
        found = ((place, self.schemas[place]) for place in self.found_by.get(name, ()))
        return [[place, schema.name, schema.uid.lower(), logical_uid(schema), schema.manager] for place, schema in found if manager in ("", schema.manager)]


@dataclass
class Reading:
    """The files the index itself opens for one item, held against the look: one that is in it and does not open has to be tried again."""
    files: WorkspaceFiles
    look: Look
    unread: set[str] = field(default_factory=set)

    def text(self, package: str, path: str) -> Text:
        where = self.look.path(package, path)
        if not self.look.stamp(where):
            raise FileNotFoundError(where)
        try:
            return self.files.text(package, path)
        except OSError:
            self.unread.add(where)
            raise

    def hold(self, package: str, own: Iterable[str], given: list[Inputs] = ()) -> None:
        """After an item is made. Its own files are read twice, here and by the reader, and those of others at another moment than the look: one that is another now
        may have given two answers, or one that is not the look's."""
        for where in {self.look.path(package, path) for path in own}.union(*(inputs.files for inputs in given)):
            try:
                is_same = (self.files.stamp(where) or None) == (self.look.stamp_of_now(where) or self.look.stamp(where))  # None: a file that came since
            except OSError:
                is_same = False
            if not is_same:
                self.unread.add(where)


def made_from(node: NodeId, own: Stats, given: list[Inputs], reading: Reading) -> MadeFrom:
    """The files of the item itself are in its entry; here only when the reader got another answer about one."""
    look, files, lists, schemas = reading.look, {}, {}, {}
    mine = {look.path(node.package, path): stamp for path, stamp in own.items()}

    def note(path: str, answer: list[int] | str | None) -> None:
        """Two answers about one path are none."""
        files[path] = answer if files.get(path, answer) == answer else UNREAD

    for inputs in given:
        for path in inputs.files:
            note(path, look.stamp_of_now(path) or look.stamp(path) or UNREAD)  # of a closed package that of now first, for the reader got the file of now, and else the remembered one
        for path in inputs.folders:
            note(path, "")
        for path in inputs.absent:
            note(path, UNREAD if look.is_hidden(path) else None)
        for path in inputs.failed:
            note(path, UNREAD)
        for (folder, pattern), names in inputs.listed.items():
            if lists.setdefault(folder, {}).setdefault(pattern, sorted(names)) != sorted(names):
                note(folder, UNREAD)
        for (name, manager), hits in inputs.lookups.items():
            schemas.setdefault(manager or "", {})[name] = [[hit.path, hit.name, hit.uid, hit.base, hit.manager] for hit in hits]
    said = {"files": {path: answer for path, answer in files.items() if path not in mine or answer != mine[path]} | dict.fromkeys(reading.unread, UNREAD), "lists": lists, "schemas": schemas, "owned": look.resource_folders(node),
            "look": "" if all(inputs.complete for inputs in given) else look.digest}
    return {what: answers for what, answers in said.items() if answers}


def with_unread(said: MadeFrom, reading: Reading) -> MadeFrom:
    """Of an item whose texts alone were read again."""
    return {**said, "files": said.get("files", {}) | dict.fromkeys(reading.unread, UNREAD)} if reading.unread else said


def not_read(given: list[Inputs], reading: Reading) -> list[str]:
    """What did not open for an item, or changed or came while it was made, so that it may refer to more than it says."""
    return sorted(reading.unread.union(*(inputs.failed for inputs in given), *(filter(reading.look.is_hidden, inputs.absent) for inputs in given)))


def behind(node: NodeId, said: MadeFrom, now: Now) -> Iterator[str]:
    """What is another now, in words; the first one is enough to know."""
    for path, answer in said.get("files", {}).items():
        if answer == UNREAD or answer != now.look.stamp(path):
            yield f"{path} did not open or is another one now" if answer == UNREAD else path
    for folder, asked in said.get("lists", {}).items():
        for pattern, names in asked.items():
            if names != now.look.listed(folder, pattern):
                yield f"{pattern} in {folder}"
    for manager, asked in said.get("schemas", {}).items():
        for name, copies in asked.items():
            if copies != now.copies(name, manager):
                yield f"the schema {name}"
    if said.get("owned", []) != now.look.resource_folders(node):
        yield "its folders of Resources"
    if said.get("look", now.look.digest) != now.look.digest:
        yield "anything"
