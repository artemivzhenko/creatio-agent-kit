"""The disk as one of the two sides of a comparison: `application/ports/contents.py` made real. Everything is listed once, when it is made."""

from __future__ import annotations

from collections.abc import Mapping
from functools import cached_property
from pathlib import Path

from crt_ep.application.ports.contents import Place
from crt_ep.domain.package.files import BUILT, builds_of, sort_of
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import NodeId, node_of_file

from .csproj import inputs_of
from .files import decode_text
from .formats import CAPTIONS
from .workspace import Workspace


class OnDisk:
    def __init__(self, path: Path | str):
        self.files = Workspace(path)
        self.look = self.files.look()
        self._packages = {package: self.files.package(package) for package in self.files.packages}

    def packages(self) -> Mapping[str, Package]:
        return self._packages

    def items(self) -> dict[NodeId, tuple[str, ...]]:
        return self._items

    @cached_property
    def _items(self) -> dict[NodeId, tuple[str, ...]]:
        if self.look.unseen:
            raise next(iter(self.look.unseen.values()))
        found: dict[NodeId, tuple[str, ...]] = {}
        for package in self._packages:
            owned = {node: tuple(files) for node, files in self.look.snapshot(package).items()}
            known = {path for files in owned.values() for path in files} | {"descriptor.json"}
            for path in self.look.listed(self.look.path(package), "**/*"):
                if path not in known and isinstance(self.look.stamp(self.look.path(package, path)), list):
                    node = node_of_file(package, path)
                    owned[node] = (*owned.get(node, ()), path)
            found |= owned
        return found

    def read(self, package: str, path: str) -> bytes:
        return (self.files.folder / package / path).read_bytes()

    def built(self) -> frozenset[Place]:
        return self._built

    @cached_property
    def _built(self) -> frozenset[Place]:
        paths: dict[str, list[str]] = {}
        for node, files in self.items().items():
            paths.setdefault(node.package, []).extend(files)
        builds = {package: builds_of(files, {path: self._inputs(package, path) for path in files if path.lower().endswith(".csproj")}) for package, files in paths.items()}
        return frozenset((package, path) for package, files in paths.items() for path in files if sort_of(path, builds[package]) == BUILT)

    def _inputs(self, package: str, path: str) -> tuple[str, ...] | None:
        try:
            return inputs_of(decode_text(self.read(package, path), Path(path)).text)
        except (OSError, ValueError):
            return None

    def texts(self, path: str, raw: bytes) -> tuple[str, dict[str, str]]:
        culture = CAPTIONS.parse(decode_text(raw, Path(path)).text)
        beside = {f"{key} (attributes)": str(sorted(attributes.items())) for key, attributes in culture.attributes.items()}
        return culture.name or path.rsplit("/", 1)[-1].removeprefix("resource.").removesuffix(".xml"), culture.values | beside | ({"(beside the texts)": culture.rest} if culture.rest else {})
