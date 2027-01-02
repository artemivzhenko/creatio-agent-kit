"""What a workspace holds, for who compares two of them: one is the disk, the other one the disk with what lies ready on top. Nobody who asks sees a folder."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Protocol

from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import NodeId


type Place = tuple[str, str]  # a package, and a path from its folder


class Contents(Protocol):
    def packages(self) -> Mapping[str, Package]:
        """By the name of the folder. ValueError or OSError when one cannot be read: then nobody can say who sees what."""
        ...

    def items(self) -> Mapping[NodeId, tuple[str, ...]]:
        """Every item with its files, as paths from the folder of its package; those of its texts as well. A file that belongs to none is one for itself; the descriptor of a package is none."""
        ...

    def read(self, package: str, path: str) -> bytes:
        ...

    def built(self) -> Collection[Place]:
        """The files that a build left: who compares leaves them out, and they may go without having been read."""
        ...

    def texts(self, path: str, raw: bytes) -> tuple[str, Mapping[str, str]]:
        """Of a file of resources that was read: its culture, and every text by its key. What else the file holds is a text too. ValueError when it is none."""
        ...
