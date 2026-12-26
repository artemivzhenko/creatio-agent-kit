"""The file of a package itself: <Package>/descriptor.json."""

from __future__ import annotations

from pathlib import Path

from crt_ep.domain.package.model import Package

from .formats import JSON
from .store import Part, Stored, read_own_descriptor


def package_files(package: Package) -> dict[str, Part]:
    return {"descriptor.json": Part(JSON, {"Descriptor": package.descriptor}, bom=True)}


def read_package(folder: Path) -> Stored:
    sources = {}
    package = Package(read_own_descriptor(Path(folder), "descriptor.json", "Descriptor", sources))
    return Stored(Path(folder), "", package, package_files, sources)
