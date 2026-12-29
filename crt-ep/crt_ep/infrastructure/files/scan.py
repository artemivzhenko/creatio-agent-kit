"""How a package lies on the disk: which files make which item. Only names, sizes and times are looked at."""

from __future__ import annotations

import os
from collections.abc import Callable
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
    of an item are those of its folder, then those of each folder of Resources that belongs to it."""
    walked = _walk(package)
    items = {NodeId(package.name, "Schemas", name): files for name, files in walked["Schemas"].items()}
    items |= {NodeId(package.name, "SqlScripts", name): files for name, files in walked["SqlScripts"].items() if _is_item("SqlScripts", name, files)}
    named = {(node.collection, _norm(node.name)): files for node, files in items.items()}
    for folder, files in walked["Resources"].items():
        owner = owner_of(folder, lambda collection, name: (collection, _norm(name)) in named)
        if owner:
            named[owner].update(files)
    for path in csharp_files(package):
        name, stat = path.relative_to(package).as_posix(), path.stat()
        items[NodeId(package.name, "Files", name)] = {name: [stat.st_size, stat.st_mtime_ns]}
    return items | {NodeId(package.name, "Data", name): files for name, files in walked["Data"].items()}


def owner_of(folder: str, is_item: Callable[[str, str], bool]) -> tuple[str, str] | None:
    """(collection, name as `_norm` has it) of the item a folder of Resources belongs to. A file has one owner: of the names that claim the folder, each of its
    beginnings up to a dot, the longest; of a schema and a script the schema."""
    names = [folder[:at] for at, letter in enumerate(folder) if letter == "."][::-1]
    return next(((collection, _norm(name)) for name in names for collection in ("Schemas", "SqlScripts") if is_item(collection, name)), None)


def resource_folders(package: Path, node: NodeId) -> list[Path]:
    """Those that belong to the item, with files or without, sorted."""
    own = node.collection, _norm(node.name)

    def is_item(collection: str, name: str) -> bool:
        """By the names that are there, as the snapshot: a system may find a file under a name it does not have. The item itself needs no look."""
        return (collection, _norm(name)) == own or any(_is_item(collection, child.name, _files(child.path, f"{collection}/{child.name}"))
                                                       for child in _children(package / collection) if _norm(child.name) == _norm(name))

    return sorted(folder for folder in (package / "Resources").glob(f"{node.name}.*") if folder.is_dir() and owner_of(folder.name, is_item) == own)


def _is_item(collection: str, name: str, files: Stats) -> bool:
    """A schema needs a file, a script its descriptor."""
    return bool(files) if collection == "Schemas" else f"{collection}/{name}/descriptor.json" in files


def _walk(package: Path) -> dict[str, dict[str, Stats]]:
    """{top folder: {child folder: its files}}, the children sorted by name (a folder's own order differs between file systems). A child without files is
    left out."""
    return {top: {child.name: files for child in sorted(_children(package / top), key=lambda e: e.name) if (files := _files(child.path, f"{top}/{child.name}"))}
            for top in ("Schemas", "SqlScripts", "Resources", "Data")}


def _children(folder: Path) -> list[os.DirEntry]:
    try:
        return [child for child in os.scandir(folder) if child.is_dir()]
    except (FileNotFoundError, NotADirectoryError):
        return []


def _files(folder: str, rel: str) -> Stats:
    """The files below, in the order `sorted(rglob)` gives them."""
    files, stack = [], [(folder, rel)]
    while stack:  # rglob does not follow a linked folder; is_file follows a linked file
        folder, rel = stack.pop()
        for e in sorted(os.scandir(folder), key=lambda e: e.name):
            if e.is_dir(follow_symlinks=False):
                stack.append((e.path, f"{rel}/{e.name}"))
            elif e.is_file():
                st = e.stat()
                files.append((f"{rel}/{e.name}", [st.st_size, st.st_mtime_ns]))
    return dict(sorted(files, key=lambda f: _path_key(f[0])))


def _norm(name: str) -> str:
    """A file name as this system compares it (Windows: case-insensitive, as a glob does). The owner of a resource folder is found by it, not by the rule
    of names (`folded`): a system that tells `UsrOrder` from `usrorder` has a folder for each."""
    return os.path.normcase(name) if os.name == "nt" else name


def _path_key(rel: str) -> list[str]:
    """The key `sorted()` of Path objects compares by: the parts, case-folded on Windows."""
    return _norm(rel.replace("/", os.sep)).split(os.sep)
