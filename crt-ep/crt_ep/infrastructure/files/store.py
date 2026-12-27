"""A model and the files it came from: one `save` for every kind.

A file whose part did not change is not touched. One that changed keeps the BOM, the line end and the spelling of its source. A save that
would lose what the model does not hold is refused before the first file is written.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from crt_ep.domain.schema.model import MODIFIED_ON, REQUIRED
from crt_ep.domain.schema.rules import check_uid_unchanged
from crt_ep.shared.json_text import open_brackets
from crt_ep.shared.text import CRLF, newline_of, plain_lines

from .files import TextFile, UnreadableFile, read_text, write_text
from .formats import JSON, Format

_STAMP = re.compile(rf'("{MODIFIED_ON}"\s*:\s*)"(?:(\\?)/Date\([^)"]*\)\\?/)?"')


class RefusedSave(ValueError):
    """Nothing was written."""

    def __init__(self, path: str, reason: str):
        super().__init__(f"{path}: {reason}; nothing was written")
        self.path, self.reason = path, reason


class Part(NamedTuple):
    """One file as the model has it. `bom` is for a new file; an old one keeps its own."""
    format: Format
    value: object
    bom: bool = False


@dataclass
class Stored[Model]:
    """`files` says which files the model has now, by their path in the package. `folder` is the model's own: it holds the descriptor that
    a save stamps, and a new model finds no such folder. A model without a descriptor is not stamped."""
    package: Path
    folder: str
    model: Model
    files: Callable[[Model], dict[str, Part]]
    sources: dict[str, TextFile] = field(default_factory=dict)

    @property
    def descriptor(self) -> str:
        return f"{self.folder}/descriptor.json" if self.folder else "descriptor.json"

    def changes(self, now: datetime) -> dict[str, Change]:
        """What `save` would write, the stamp in the descriptor included. Nothing changed, nothing to stamp."""
        if now.tzinfo is None:
            raise ValueError("the time of a save needs its zone: a bare one is taken for the zone of this machine")
        files = self.files(self.model)
        _check_pending(self.package, files.keys() | self.sources.keys())
        for path in self.sources:
            if path not in files:
                raise RefusedSave(path, "the model has no such file any more, and a save deletes nothing")
        if not self.sources and (self.package / self.folder).exists():
            raise FileExistsError(self.package / self.folder)
        if self.descriptor in self.sources:
            _check_uid(self.descriptor, self.sources[self.descriptor], files[self.descriptor])
        found = {}
        for path, part in files.items():
            source = self.sources.get(path)
            if source is None and (self.package / path).exists():
                raise RefusedSave(path, "the file is there and was not read")
            text = _new_text(path, part, source)
            if source is None or text != source.text:
                found[path] = Change(source, TextFile(text, source.bom if source else part.bom))
        if not found:
            return {}
        for path, source in self.sources.items():  # also one that is not written: what changed was decided from all of them
            if not _is_on_disk(self.package / path, source):
                raise RefusedSave(path, "the file is not on disk as it was read")
        path = self.descriptor
        if path in files:
            before, after = found.get(path) or Change(self.sources[path], self.sources[path])
            found[path] = Change(before, TextFile(_stamped(after.text, now), after.bom))
            if before and before.text == found[path].after.text:
                del found[path]
        return {path: found[path] for path in files if path in found}

    def save(self, now: datetime) -> list[str]:
        """The files written. What was written is the source of the next save, and the model has the new date.

        Every file is prepared next to its place before the first one is replaced, so what cannot be written changes nothing. A failure between
        two replacements says how far it came; the same `Stored` can be saved again and writes the rest. The descriptor goes first: it may differ
        by its stamp alone, and that is forgotten once the other files are written.

        A process that ends between two replacements leaves `.saving` files. The next save finds them in the folders of the model and refuses; the user
        repairs. Not found until its folder is used again: the first culture of a schema that had none. After the last replacement nothing is missing."""
        found = dict(sorted(self.changes(now).items(), key=lambda change: change[0] != self.descriptor))
        prepared: dict[str, Path] = {}
        made: list[Path] = []
        written: list[str] = []
        try:
            for path, change in found.items():
                target = self.package / path
                made += [folder for folder in target.parents if not folder.exists()]
                prepared[path] = target.with_name(target.name + ".saving")
                write_text(prepared[path], change.after)
                if target.exists():
                    target.open("r+b").close()  # a missing right or another program's lock shows here
                    shutil.copymode(target, prepared[path])
            for path, change in found.items():
                try:
                    os.replace(prepared[path], self.package / path)
                except OSError as error:
                    raise OSError(error.errno, f"{error.strerror}; written: {', '.join(written) or 'nothing'}; not written: "
                                               f"{', '.join(list(found)[len(written):])}; saved again, the rest is written") from error
                written.append(path)
                self.sources[path] = change.after
                if path == self.descriptor:
                    _take_date(self.files(self.model)[path].value, change.after.text)
        finally:
            for path in prepared.values():
                with suppress(OSError):  # one that cannot be removed must not hide the error, nor keep the others
                    path.unlink(missing_ok=True)
            for folder in sorted(made, key=lambda folder: len(folder.parts), reverse=True):
                with suppress(OSError):  # not there, or not empty: it stays as it is
                    folder.rmdir()
        return written

    def diff(self, now: datetime) -> str:
        """The changes as a unified diff: the dry run."""
        chunks: list[str] = []
        for path, (before, after) in self.changes(now).items():
            chunks += difflib.unified_diff((before.text if before else "").splitlines(True), after.text.splitlines(True), f"a/{path}", f"b/{path}")
        return "".join(chunks)


@dataclass
class FileRepository[Model]:
    package: Path
    read: Callable[[Path, str], Stored[Model]]
    store: Callable[[Path, Model], Stored[Model]]

    def open(self, name: str) -> Stored[Model]:
        return self.read(self.package, name)

    def new(self, model: Model) -> Stored[Model]:
        return self.store(self.package, model)


class Change(NamedTuple):
    before: TextFile | None
    after: TextFile


# ---------- reading ----------

def read_part(package: Path, path: str, format: Format, sources: dict[str, TextFile]):
    """The part of the model one file holds; the file joins the sources."""
    file = sources[path] = read_text(package / path)
    try:
        return format.parse(plain_lines(file.text))
    except ValueError as error:
        raise UnreadableFile(package / path, str(error)) from None


def read_root(package: Path, path: str, key: str, sources: dict[str, TextFile]) -> dict:
    """The object under `key`, the only one a file such as `descriptor.json` has."""
    tree = read_part(package, path, JSON, sources)
    if not isinstance(tree, dict) or list(tree) != [key] or not isinstance(tree[key], dict):
        raise UnreadableFile(package / path, f"expected one object {key!r}")
    return tree[key]


def read_own_descriptor(package: Path, path: str, key: str, sources: dict[str, TextFile]) -> dict:
    """A descriptor that says whose it is. One that does not is refused here, with its path, and never becomes half a model."""
    descriptor = read_root(package, path, key, sources)
    for name in REQUIRED:
        if not isinstance(descriptor.get(name), str) or not descriptor[name]:
            raise UnreadableFile(package / path, f"no {name}")
    return descriptor


# ---------- writing ----------

def _check_pending(package: Path, paths: set[str]) -> None:
    """Looks into the folders and not beside each file: a file that was new in the save that was cut off, a culture for example, is not in the model."""
    for folder in sorted({(package / path).parent for path in paths}):
        for pending in sorted(folder.glob("*.saving")):
            path = pending.relative_to(package).as_posix().removesuffix(".saving")
            raise RefusedSave(path, f"a save was cut off: {path}.saving holds what was not written yet. Put it in the place of {path} or delete it")


def _check_uid(path: str, source: TextFile, part: Part) -> None:
    for root, fields in JSON.parse(source.text).items():
        current = part.value[root]
        for problem in check_uid_unchanged(fields["UId"], str(current.get("UId", ""))):
            raise RefusedSave(path, problem.text)


def _new_text(path: str, part: Part, source: TextFile | None) -> str:
    """The text of the file: its source, when the part is still what the source says."""
    if source is None:
        return _with_line_end(part.format.render(part.value), CRLF)
    text = plain_lines(source.text)
    try:
        same, new = part.format.render(part.format.parse(text), text), part.format.render(part.value, text)
    except ValueError as error:
        raise RefusedSave(path, str(error)) from None
    if new == same:
        return source.text
    try:
        loses = part.format.content and part.format.content(same) != part.format.content(text)
    except Exception as error:  # noqa: BLE001 - what cannot be compared may be lost, whatever the reason
        raise RefusedSave(path, f"what a change would lose cannot be told: {error}") from error
    if loses:
        kept = {line.strip() for line in same.splitlines()}
        lost = next((line.strip() for line in text.splitlines() if line.strip() not in kept), "a repeated key or item")
        raise RefusedSave(path, f"the file holds what the model does not, and a change would lose it: {lost[:120]}")
    return _with_line_end(new, newline_of(source.text))


def _with_line_end(text: str, newline: str) -> str:
    return text if CRLF in text else text.replace("\n", newline)


def _is_on_disk(path: Path, source: TextFile) -> bool:
    """A file that is there and cannot be opened raises: nobody can say that it changed."""
    try:
        return read_text(path) == source
    except (FileNotFoundError, UnreadableFile):
        return False


def _stamped(text: str, now: datetime) -> str:
    """The time in whole seconds, as an export has it, and in the form the file has: `\\/Date(n)\\/`, or `/Date(n)/` from clio add-package.
    Only the descriptor's own field, two brackets deep, is meant; of a repeated one the last, which is the one that counts."""
    own = [found for found in _STAMP.finditer(text) if open_brackets(text[:found.start()]) == 2]
    if not own:
        return text
    found = own[-1]
    slash = "\\" if found[2] is None else found[2]
    return f'{text[:found.start()]}{found[1]}"{slash}/Date({int(now.timestamp()) * 1000}){slash}/"{text[found.end():]}'


def _take_date(value: dict, text: str) -> None:
    """The date a save wrote into the text of the descriptor, for the tree of the model."""
    written = JSON.parse(text)
    for root, fields in value.items():
        if MODIFIED_ON in fields:
            fields[MODIFIED_ON] = written[root][MODIFIED_ON]
