"""The disk as one of the two sides of a comparison: `application/ports/contents.py` made real. Everything is listed once, when it is made."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import NodeId, node_of_file

from .csproj import inputs_of
from .files import decode_text
from .formats import CAPTIONS
from .workspace import Workspace


class OnDisk:
    def __init__(self, path: Path | str):
        self._files = Workspace(path)
        self._look = self._files.look()
        self._packages = {package: self._files.package(package) for package in self._files.packages}

    def packages(self) -> Mapping[str, Package]:
        return self._packages

    def items(self) -> dict[NodeId, tuple[str, ...]]:
        if self._look.unseen:
            raise next(iter(self._look.unseen.values()))
        found: dict[NodeId, tuple[str, ...]] = {}
        for package in self._packages:
            owned = {node: tuple(files) for node, files in self._look.snapshot(package).items()}
            known = {path for files in owned.values() for path in files} | {"descriptor.json"}
            for path in self._look.listed(self._look.path(package), "**/*"):
                if path not in known and isinstance(self._look.stamp(self._look.path(package, path)), list):
                    node = node_of_file(package, path)
                    owned[node] = (*owned.get(node, ()), path)
            found |= owned
        return found

    def read(self, package: str, path: str) -> bytes:
        return (self._files.folder / package / path).read_bytes()

    def inputs(self, raw: bytes) -> tuple[str, ...] | None:
        try:
            return inputs_of(decode_text(raw, self._files.folder).text)
        except ValueError:
            return None

    def texts(self, path: str, raw: bytes) -> tuple[str, dict[str, str]]:
        culture = CAPTIONS.parse(decode_text(raw, Path(path)).text)
        beside = {f"{key} (attributes)": str(sorted(attributes.items())) for key, attributes in culture.attributes.items()}
        return culture.name or path.rsplit("/", 1)[-1].removeprefix("resource.").removesuffix(".xml"), culture.values | beside | ({"(beside the texts)": culture.rest} if culture.rest else {})
