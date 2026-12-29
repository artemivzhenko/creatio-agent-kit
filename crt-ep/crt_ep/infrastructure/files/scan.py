"""How a package lies on the disk: which files make which item. Only names, sizes and times are looked at."""

from __future__ import annotations

import os
from pathlib import Path

from crt_ep.application.ports.files import Snapshot, Stats
from crt_ep.domain.schema.identity import NodeId

from .csharp import csharp_files


def packages_of(path: Path | str) -> list[Path]:
    """The package folders a path means: a package, a clio workspace root, or a folder of packages."""
    path = Path(path)
    if (path / "descriptor.json").is_file():
        return [path]
    root = path / "packages" if (path / "packages").is_dir() else path
    packages = sorted(p for p in root.iterdir() if (p / "descriptor.json").is_file()) if root.is_dir() else []
    if not packages:
        raise FileNotFoundError(f"{path} is neither a package nor a folder with packages")
    return packages


def snapshot(package: Path) -> Snapshot:
    """Schema and binding folders with files in them, SQL scripts with a descriptor, and the C# under Files, each file an item of its own. The files
    of an item are those of its folder, then those of each `Resources/<name>.*` folder."""
    walked = _walk(package)
    found: dict[str, tuple[str, Stats]] = {}  # a script takes the place of a schema of the same name (S72-T02)
    for collection in ("Schemas", "SqlScripts"):
        for name, files in walked[collection].items():
            if collection == "Schemas" or f"{collection}/{name}/descriptor.json" in files:
                found[name] = collection, files
    resources: dict[str, list[Stats]] = {}  # a name as compared -> the files of each Resources/<name>.* folder
    for child, files in walked["Resources"].items():
        for at, letter in enumerate(child):
            if letter == ".":
                resources.setdefault(_norm(child[:at]), []).append(files)
    items = {}
    for name, (collection, files) in found.items():
        for more in resources.get(_norm(name), []):
            files = {**files, **more}
        items[NodeId(package.name, collection, name)] = files
    for path in csharp_files(package):
        name, stat = path.relative_to(package).as_posix(), path.stat()
        items[NodeId(package.name, "Files", name)] = {name: [stat.st_size, stat.st_mtime_ns]}
    return items | {NodeId(package.name, "Data", name): files for name, files in walked["Data"].items()}


def _walk(package: Path) -> dict[str, dict[str, Stats]]:
    """{top folder: {child folder: its files}}, the children sorted by name (a folder's own order differs between file systems), the files of each in
    the order `sorted(rglob)` gives them. A child without files is left out."""
    found = {}
    for top in ("Schemas", "SqlScripts", "Resources", "Data"):
        children = found[top] = {}
        try:
            tops = sorted(os.scandir(package / top), key=lambda e: e.name)
        except (FileNotFoundError, NotADirectoryError):
            continue
        for child in tops:
            if not child.is_dir():
                continue
            files, stack = [], [(child.path, f"{top}/{child.name}")]
            while stack:  # rglob does not follow a linked folder; is_file follows a linked file
                folder, rel = stack.pop()
                for e in sorted(os.scandir(folder), key=lambda e: e.name):
                    if e.is_dir(follow_symlinks=False):
                        stack.append((e.path, f"{rel}/{e.name}"))
                    elif e.is_file():
                        st = e.stat()
                        files.append((f"{rel}/{e.name}", [st.st_size, st.st_mtime_ns]))
            files.sort(key=lambda f: _path_key(f[0]))
            if files:
                children[child.name] = dict(files)
    return found


def _norm(name: str) -> str:
    """A file name as this system compares it (Windows: case-insensitive, as a glob does)."""
    return os.path.normcase(name) if os.name == "nt" else name


def _path_key(rel: str) -> list[str]:
    """The key `sorted()` of Path objects compares by: the parts, case-folded on Windows."""
    return _norm(rel.replace("/", os.sep)).split(os.sep)
