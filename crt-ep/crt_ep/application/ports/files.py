"""The packages on the disk, as the index asks for them. Who makes one binds it to a workspace: no call names a folder.

A path in a call or an answer is one the snapshot gave: from the folder of the package, with `/`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity, NodeId

OWN_FOLDER = ".creatio-index"  # below the workspace folder: what the index writes itself, so it is no part of what it looks at
MARK = ".creatio-merge-in-progress"  # in the workspace folder while an apply is under way, or when it was cut off. The name and the first two lines are those of the current tree, so that stops as well
BOX = ".creatio-merge-files"  # beside it: what an apply of this tree takes away or has not put in its place, and its journal
BASES = ".creatio-bases"  # below the workspace folder: the bases of objects fetched from a site

type Stats = dict[str, list[int]]  # path -> [size, time in ns], as an entry holds it
type Snapshot = dict[NodeId, Stats]


def is_answered(pattern: str) -> bool:
    """Can a look say what this pattern finds? Only the shapes the readers use: names, `*` in a name, and `**/` before one. A list by another is not written down."""
    parts = pattern.split("/")
    return parts[-1] != "**" and all(part == "**" or part and "**" not in part and not part.endswith((".", " ")) and not set("?[\\") & set(part) for part in parts)


@dataclass(frozen=True)
class Text:
    """What reading a file gives."""
    text: str = ""
    cp1251: bool = False
    refused: str = ""  # why the platform does not read it; there is no text then
    where: str = ""  # and where it stopped: the path, with `:<byte>` when one byte is the reason
    binary: bool = False  # a zero byte near its start


class Look(Protocol):
    """All that lies below the folder of packages, and the fetched bases, at one moment. It never changes. A path is written from the workspace folder with `/`;
    it is found, and a pattern matches, as the file system does it."""
    digest: str
    folders: list[str]  # beside the packages, those without a descriptor as well: their schemas and types have names too
    unseen: Mapping[str, OSError]  # packages with a closed folder where an item of theirs may lie: their names are missing in every package

    def path(self, package: str, inside: str = "") -> str:
        """From the workspace folder."""
        ...

    def stamp(self, path: str) -> list[int] | str | None:
        """[size, time in ns] of a file, "" for a folder, None when nothing is there."""
        ...

    def stamp_of_now(self, path: str) -> list[int] | str | None:
        """Where this one remembers a package (`remembering`), what the disk said of the path all the same."""
        ...

    def is_hidden(self, path: str) -> bool:
        """Does it lie in a closed folder? Then nothing says whether it is there."""
        ...

    def listed(self, folder: str, pattern: str) -> list[str]:
        """What `glob` finds, from the folder. In one order, which says nothing. ValueError for a pattern that `is_answered` refuses."""
        ...

    def snapshot(self, package: str) -> Snapshot:
        """Every item with the size and time of its files, the own folder first, then its resources."""
        ...

    def resource_folders(self, node: NodeId) -> list[str]:
        """Those that belong to the item, with files or without."""
        ...

    def resources(self, node: NodeId) -> list[tuple[str, str]] | None:
        """(culture, path) of an item's resource files; None when no resource folder belongs to it. A folder with the name of a file is none."""
        ...

    def rows_of(self, node: NodeId) -> tuple[list[str], list[str]]:
        """The files of a data binding that hold rows, and those with their translations, en-US first."""
        ...

    def remembering(self, known: Mapping[str, Snapshot]) -> Look:
        """With these packages as they were last seen, and nothing else of them."""
        ...


class WorkspaceFiles(Protocol):
    packages: tuple[str, ...]  # the packages asked for, in order
    is_one: bool  # the path was that of a package and not of the workspace: whatever lies beside it, no other package is a matter of this call

    def look(self) -> Look:
        """At all of it, whatever was asked for. Nothing is read."""
        ...

    def stamp(self, path: str) -> list[int] | bool | None:
        """What a look would say of a file, asked now. A path is that of a look."""
        ...

    def text(self, package: str, path: str) -> Text:
        """OSError when the file is gone or closed to us."""
        ...

    def package(self, package: str) -> Package:
        """Its name, version and dependencies are texts. OSError when its descriptor does not open, ValueError when it is none; that one begins with its path."""
        ...

    def schemas(self, look: Look) -> tuple[dict[str, Identity], frozenset[str], frozenset[str]]:
        """`<folder>/Schemas/<name>` -> what its descriptor says, over all folders, in the order of the paths. One that is no JSON, or says no
        name or no UId, is not here: nothing can refer to it, and its own item says so. The paths of those that did not open. And of those that say nobody, a folder with files and no
        descriptor among them."""
        ...

    def without_descriptor(self, name: str) -> list[str]:
        """The folders of schemas of this name that have files and no descriptor."""
        ...
