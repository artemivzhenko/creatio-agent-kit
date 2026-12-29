"""A package and what it depends on. The only module that knows the keys of a package's descriptor."""

from __future__ import annotations

from dataclasses import dataclass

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
    def version(self) -> str | None:
        return self.descriptor.get("PackageVersion")

    @property
    def depends_on(self) -> tuple[Reference, ...]:
        return tuple(Reference(item.get("UId") or "", item.get("Name") or "") for item in self.descriptor.get("DependsOn") or [])
