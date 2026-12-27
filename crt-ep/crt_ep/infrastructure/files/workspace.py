"""Every schema of the packages beside one another, from their descriptors alone. The scan is kept for the process."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .files import read_text

_CACHE: dict[Path, tuple[tuple, list[dict]]] = {}  # resolved packages folder -> (fingerprint, schemas); the path is in the key: a copied folder has the same times


def _fingerprint(root: Path) -> tuple | None:
    """The times of the packages folder and of every */Schemas folder in it. An edit inside a descriptor moves none of them: `Workspace.forget`."""
    root = root.resolve()
    try:
        return tuple(os.stat(folder).st_mtime_ns for folder in (root, *sorted(root.glob("*/Schemas"))))
    except OSError:
        return None


class Workspace:
    """Every schema descriptor in the folder of packages that holds a package."""

    def __init__(self, package: Path):
        self.root = Path(package).parent
        key, fp = self.root.resolve(), _fingerprint(self.root)
        cached = _CACHE.get(key)
        if fp and cached and cached[0] == fp:
            self.schemas = list(cached[1])
            return
        self.schemas: list[dict] = []
        for desc in sorted(self.root.glob("*/Schemas/*/descriptor.json")):
            try:
                d = json.loads(read_text(desc).text)["Descriptor"]
            except (ValueError, KeyError):
                continue
            uid, parent = d["UId"].lower(), d.get("Parent") or {}
            self.schemas.append({"name": d["Name"], "uid": uid, "manager": d.get("ManagerName"), "dir": desc.parent,
                                 "base": parent.get("UId", uid).lower() if d.get("ExtendParent") else uid,
                                 "parent": ((parent.get("UId") or "").lower(), (parent.get("Name") or "").lower())})
        if fp:
            _CACHE[key] = (fp, self.schemas)

    @staticmethod
    def forget(root: Path) -> None:
        """The next `Workspace` over this folder of packages reads the descriptors again."""
        _CACHE.pop(Path(root).resolve(), None)

    def with_descendants(self, names: frozenset[str]) -> frozenset[str]:
        """`names` (lower case) plus every object that inherits from one of them, at any depth. A parent is matched by UId
        (it may be renamed) or by name (it may be gone)."""
        objects = [s for s in self.schemas if s["manager"] == "EntitySchemaManager"]
        out, size = set(names), -1
        while size != len(out):
            size = len(out)
            uids = {u for s in objects if s["name"].lower() in out for u in (s["uid"], s["base"])}
            out |= {s["name"].lower() for s in objects if s["parent"][0] in uids or s["parent"][1] in out}
        return frozenset(out)
