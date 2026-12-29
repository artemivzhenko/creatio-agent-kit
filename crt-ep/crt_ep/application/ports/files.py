"""The packages on the disk, as the index asks for them. Who makes one binds it to a workspace: no call names a folder.

A path in a call or an answer is one the snapshot gave: from the folder of the package, with `/`.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity, NodeId

type Stats = dict[str, list[int]]  # path -> [size, time in ns], as an entry holds it
type Snapshot = dict[NodeId, Stats]


@dataclass(frozen=True)
class Text:
    """What reading a file gives."""
    text: str = ""
    cp1251: bool = False
    refused: str = ""  # why the platform does not read it; there is no text then
    where: str = ""  # and where it stopped: the path, with `:<byte>` when one byte is the reason
    binary: bool = False  # a zero byte near its start


class WorkspaceFiles(Protocol):
    packages: tuple[str, ...]  # the packages asked for, in order

    def all_packages(self) -> set[str]:
        """Those that lie beside them as well."""
        ...

    def snapshot(self, package: str) -> Snapshot:
        """Every item with the size and time of its files, the own folder first, then its resources. Nothing is read."""
        ...

    def text(self, package: str, path: str) -> Text:
        """OSError when the file is gone or closed to us."""
        ...

    def package(self, package: str) -> Package: ...

    def cultures(self, package: str) -> dict[str, int]:
        """The number of resource strings by culture."""
        ...

    def resources(self, node: NodeId) -> list[tuple[str, str]] | None:
        """(culture, path) of an item's resource files; None when no resource folder belongs to it."""
        ...

    def rows_of(self, node: NodeId) -> tuple[list[str], list[str]]:
        """The files of a data binding that hold rows, and those with their translations, en-US first."""
        ...

    def identities(self) -> list[Identity]:
        """Every schema of all packages, from the descriptors. Remembered until `forget`."""
        ...

    def scripts(self) -> list[str]:
        """The SQL scripts of all packages."""
        ...

    def code(self) -> Iterator[tuple[str, str]]:
        """(package, path) of the C# files of all packages."""
        ...

    def without_descriptor(self, name: str) -> list[str]:
        """The folders of schemas of this name that have files and no descriptor."""
        ...

    def forget(self) -> None: ...
