"""The packages of a workspace on the disk: `application/ports/files.py` made real."""

from __future__ import annotations

import json
from pathlib import Path

from crt_ep.application.ports.files import Text
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity
from crt_ep.domain.schema.model import identity_of
from crt_ep.shared.errors import UnreadableFile
from crt_ep.shared.text import is_text

from . import scan
from .files import decode_text, read_text
from .look import Look, look


class Workspace:
    """The packages a path means, and the folder they lie in."""

    def __init__(self, path: Path | str):
        found = scan.packages_of(path)
        self.packages = tuple(package.name for package in found)
        self.folder = self.root = found[0].parent  # `root`: where project.json and the store are
        if scan.norm(self.folder.name) == scan.norm("packages"):
            self.root = self.folder.parent
            self.folder = self.root / "packages"  # in the one spelling every reader compares with

    def all_packages(self) -> set[str]:
        return {package.name for package in scan.packages_in(self.folder)}

    def look(self, only: tuple[str, ...] | None = None) -> Look:
        return look(self.folder, self.root, None if only is None else frozenset(map(scan.norm, only)))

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
        """A descriptor without a name has that of the folder."""
        file = self.folder / package / "descriptor.json"
        try:
            said = Package({"Name": package, **json.loads(read_text(file).text)["Descriptor"]})
            said.check()
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError(f"{file.relative_to(self.root).as_posix()}: {type(error).__name__}: {error}") from error
        return said

    def schemas(self, look: Look) -> tuple[dict[str, Identity], frozenset[str]]:
        found, unread = {}, set()
        for folder in look.folders:
            for name in sorted(look.listed(look.path(folder, "Schemas"), "*"), key=lambda name: (scan.order(name), name)):
                place = f"{folder}/Schemas/{name}"
                path = look.path(place, "descriptor.json")
                if look.stamp(path):
                    try:
                        said = identity_of(json.loads(read_text(self.root / path).text)["Descriptor"])
                        if is_text(f"{said.uid}{said.name}{said.manager}"):
                            found[place] = said
                    except (ValueError, KeyError, TypeError, AttributeError):  # no JSON, or not the shape of a descriptor
                        continue
                    except OSError:  # gone since the look, or closed to us
                        unread.add(path)
        return found, frozenset(unread)

    def without_descriptor(self, name: str) -> list[str]:
        folders = [self.folder / package / "Schemas" / name for package in self.packages]
        return [str(folder) for folder in folders if not (folder / "descriptor.json").is_file() and folder.is_dir() and any(p.is_file() for p in folder.rglob("*"))]
