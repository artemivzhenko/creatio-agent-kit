"""A package and what it depends on. The only module that knows the keys of a package's descriptor."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from crt_ep.domain.schema.identity import Reference


@dataclass
class Package:
    descriptor: dict

    @property
    def uid(self) -> str:
        return self.descriptor["UId"]

    @property
    def name(self) -> str:
        return self.descriptor["Name"]

    @property
    def depends_on(self) -> tuple[Reference, ...]:
        return tuple(Reference(item.get("UId") or "", item.get("Name") or "") for item in self.descriptor.get("DependsOn") or [])


def find_cycle(packages: Iterable[Package]) -> list[str]:
    """The UIds of one cycle, each package before one that depends on it and the first again at the end; [] when there is none.
    Installed packages have none, so a cycle is a broken local state."""
    try:
        TopologicalSorter({package.uid.lower(): [needed.uid.lower() for needed in package.depends_on] for package in packages}).prepare()
    except CycleError as error:
        return error.args[1]
    return []
