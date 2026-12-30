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

    def check(self) -> None:
        """ValueError when the name, the version or a dependency is not of its kind. Of what is said and not of the properties: they fill in what is missing."""
        needed = self.descriptor.get("DependsOn")
        if needed is not None and not (isinstance(needed, list) and all(isinstance(item, dict) for item in needed)):
            raise ValueError("DependsOn is no list of objects")
        texts = [self.name, "" if self.version is None else self.version, *(item.get(key, "") for item in needed or [] for key in ("UId", "Name"))]
        if not all(isinstance(text, str) for text in texts):
            raise ValueError("a name, a version or a dependency is no text")
        "".join(texts).encode()  # JSON can say half a character, and nobody can write that down
