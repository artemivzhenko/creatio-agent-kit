"""The packages of a workspace on the disk: `application/ports/files.py` made real. The scan of all descriptors is kept for the process."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path

from crt_ep.application.ports.files import Snapshot, Text
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity, NodeId
from crt_ep.domain.schema.model import identity_of

from . import scan
from .csharp import csharp_files
from .files import UnreadableFile, decode_text, read_text

_CACHE: dict[Path, tuple[tuple, list[Identity]]] = {}  # resolved folder of packages -> (fingerprint, schemas); the path is in the key: a copied folder has the same times
_ITEM_NAME_RE = re.compile(r'<Item Name="')


def _fingerprint(folder: Path) -> tuple | None:
    """The times of the folder of packages and of every */Schemas folder in it. An edit inside a descriptor moves none of them: `forget`."""
    folder = folder.resolve()
    try:
        return tuple(os.stat(path).st_mtime_ns for path in (folder, *sorted(folder.glob("*/Schemas"))))
    except OSError:
        return None


class Workspace:
    """The packages a path means, and the folder they lie in."""

    def __init__(self, path: Path | str):
        found = scan.packages_of(path)
        self.packages = tuple(package.name for package in found)
        self.folder = found[0].parent
        self.root = self.folder.parent if self.folder.name == "packages" else self.folder  # where project.json and the store are

    def all_packages(self) -> set[str]:
        return {package.name for package in scan.packages_of(self.folder)}

    def snapshot(self, package: str) -> Snapshot:
        return scan.snapshot(self.folder / package)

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
        return Package({"Name": package, **json.loads(read_text(self.folder / package / "descriptor.json").text)["Descriptor"]})

    def cultures(self, package: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for path in sorted((self.folder / package / "Resources").glob("*/resource.*.xml")):
            try:
                keys = len(_ITEM_NAME_RE.findall(read_text(path).text))
            except (OSError, UnreadableFile):
                continue
            culture = _culture(path)
            counts[culture] = counts.get(culture, 0) + keys
        return counts

    def resources(self, node: NodeId) -> list[tuple[str, str]] | None:
        package = self.folder / node.package
        folders = sorted(path for path in (package / "Resources").glob(f"{node.name}.*") if path.is_dir())
        return [(_culture(path), path.relative_to(package).as_posix()) for folder in folders for path in sorted(folder.glob("resource.*.xml"))] if folders else None

    def rows_of(self, node: NodeId) -> tuple[list[str], list[str]]:
        package = self.folder / node.package
        folder = package / "Data" / node.name
        rows = [path for path in sorted(folder.rglob("data.json"))
                if "localization" not in (part.lower() for part in path.relative_to(folder).parts) and path.stat().st_size]
        translated = sorted((folder / "Localization").glob("data.*.json"), key=lambda path: (path.name != "data.en-US.json", path.name))
        return [path.relative_to(package).as_posix() for path in rows], [path.relative_to(package).as_posix() for path in translated]

    def identities(self) -> list[Identity]:
        key, fingerprint = self.folder.resolve(), _fingerprint(self.folder)
        cached = _CACHE.get(key)
        if fingerprint and cached and cached[0] == fingerprint:
            return list(cached[1])
        found = []
        for path in sorted(self.folder.glob("*/Schemas/*/descriptor.json")):
            try:
                found.append(identity_of(json.loads(read_text(path).text)["Descriptor"]))
            except (ValueError, KeyError):
                continue
        if fingerprint:
            _CACHE[key] = fingerprint, found
        return list(found)

    def forget(self) -> None:
        _CACHE.pop(self.folder.resolve(), None)

    def scripts(self) -> list[str]:
        return [path.parent.name for package in sorted(self.folder.iterdir()) for path in sorted(package.glob("SqlScripts/*/descriptor.json"))]

    def code(self) -> Iterator[tuple[str, str]]:
        for package in sorted(self.folder.iterdir()):
            for path in csharp_files(package):
                yield package.name, path.relative_to(package).as_posix()

    def without_descriptor(self, name: str) -> list[str]:
        folders = [self.folder / package / "Schemas" / name for package in self.packages]
        return [str(folder) for folder in folders if not (folder / "descriptor.json").is_file() and folder.is_dir() and any(p.is_file() for p in folder.rglob("*"))]


def _culture(path: Path) -> str:
    return path.name[len("resource."):-len(".xml")]
