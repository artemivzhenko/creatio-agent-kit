"""The packages of a workspace on the disk: `application/ports/files.py` made real."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from crt_ep.application.ports.files import Text
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity
from crt_ep.domain.schema.model import identity_of
from crt_ep.shared.errors import UnreadableFile
from crt_ep.shared.text import is_text

from . import scan
from .files import decode_text, read_text
from .look import Look, look, stamp_of


def package_of(folder: str, text: Callable[[], str], path: str) -> Package:
    """`text`: of its descriptor. One without a name has that of the folder. `path`: for the ValueError when it is none."""
    try:
        said = Package({"Name": folder, **json.loads(text())["Descriptor"]})
        said.check()
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise ValueError(f"{path}: {type(error).__name__}: {error}") from error
    return said


class Workspace:
    """The packages a path means, and the folder they lie in."""

    def __init__(self, path: Path | str):
        found, self.is_one = scan.packages_of(path)
        self.packages = tuple(package.name for package in found)
        self.folder = self.root = found[0].parent  # `root`: where project.json and the store are
        if scan.norm(self.folder.name) == scan.norm("packages"):
            self.root = self.folder.parent
            self.folder = self.root / "packages"  # in the one spelling every reader compares with

    def all_packages(self) -> set[str]:
        return {package.name for package in scan.packages_in(self.folder)}

    def look(self) -> Look:
        return look(self.folder, self.root)

    def stamp(self, path: str) -> list[int] | bool | None:
        return stamp_of(self.root / path)

    def text(self, package: str, path: str) -> Text:
        raw = (self.folder / package / path).read_bytes()
        binary = b"\0" in raw[:8000]
        try:
            file = decode_text(raw, self.folder / package / path)
        except UnreadableFile as error:
            at = f":{error.__context__.start}" if isinstance(error.__context__, UnicodeDecodeError) else ""
            return Text(refused=error.reason, where=path + at, binary=binary)
        return Text(file.text, file.encoding == "cp1251", binary=binary)

    def package(self, package: str) -> Package:
        file = self.folder / package / "descriptor.json"
        return package_of(package, lambda: read_text(file).text, file.relative_to(self.root).as_posix())

    def schemas(self, look: Look) -> tuple[dict[str, Identity], frozenset[str], frozenset[str]]:
        found, unread, nobody = {}, set(), set()
        for folder in look.folders:
            for name in sorted(look.listed(look.path(folder, "Schemas"), "*"), key=lambda name: (scan.order(name), name)):
                place = f"{folder}/Schemas/{name}"
                path = look.path(place, "descriptor.json")
                if look.stamp(path):
                    try:
                        said = identity_of(json.loads(read_text(self.root / path).text)["Descriptor"])
                        if is_text(f"{said.uid}{said.name}{said.manager}"):
                            found[place] = said
                    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):  # no JSON, or not the shape of a descriptor
                        pass
                    except OSError:  # gone since the look, or closed to us
                        unread.add(path)
                        continue
                if place not in found and any(isinstance(look.stamp(f"{look.path(place)}/{file}"), list) for file in look.listed(look.path(place), "**/*")):
                    nobody.add(path)
        return found, frozenset(unread), frozenset(nobody)

    def without_descriptor(self, name: str) -> list[str]:
        folders = [self.folder / package / "Schemas" / name for package in self.packages]
        return [str(folder) for folder in folders if not (folder / "descriptor.json").is_file() and folder.is_dir() and any(p.is_file() for p in folder.rglob("*"))]
