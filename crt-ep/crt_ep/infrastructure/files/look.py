"""One walk over everything a reader of the workspace can ask about: `application/ports/files.Look` made real.

It answers as the file system does here. Every step down a path is compared as `scan.norm` compares names, and an answer keeps the spelling of the question;
a pattern matches as `glob` matches it, and `**` enters no symbolic link. Everything below the folder of packages is in it, and the fetched bases; only the
folder the index writes itself is not. A closed folder is one without names, as for `glob`: what a reader opens in it fails, and that is written down.
"""

from __future__ import annotations

import fnmatch
import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from crt_ep.application.ports.files import BASES, BOX, MARK, OWN_FOLDER, Snapshot, is_answered
from crt_ep.domain.schema.identity import NodeId
from crt_ep.shared.text import digest

from . import scan
from .scan import norm, order

type Tree = dict[str, dict[str, list[int] | None | bool]]  # folder -> its names: size and time of a file, None for a folder, False for a link to nothing
_BUILT = ("bin", "obj")


@dataclass(frozen=True)
class Look:
    base: str  # the folder of packages, from the workspace folder: `packages`, or ""
    tree: Tree
    links: frozenset[str] = frozenset()  # folders that are symbolic links
    refused: Mapping[str, OSError] = field(default_factory=dict)  # closed folder -> why
    before: Look | None = None  # of one that remembers: the look it was made from

    @cached_property
    def digest(self) -> str:
        return digest([self.tree, sorted(self.links)])

    def path(self, package: str, inside: str = "") -> str:
        return "/".join(part for part in (self.base, package, inside) if part)

    def stamp(self, path: str) -> list[int] | str | None:
        real = self._real(path)
        if real is None:
            return None
        folder, _, name = real.rpartition("/")
        found = None if real in self.tree else self.tree[folder][name]
        return "" if found is None else found or None

    def stamp_of_now(self, path: str) -> list[int] | str | None:
        return (self.before or self).stamp(path)

    def is_hidden(self, path: str) -> bool:
        return any(norm(path).startswith(norm(folder + "/")) for folder in self.refused)

    def listed(self, folder: str, pattern: str) -> list[str]:
        if not is_answered(pattern):
            raise ValueError(f"nobody asks for {pattern!r}: `is_answered`")
        found = [""]
        for part in pattern.split("/"):
            if part == "**":
                found = [_joined(start, below) for start in found for below in ("", *self._folders(_joined(folder, start)))]
            elif "*" in part:
                matches = _matcher(part)
                found = [_joined(start, name) for start in found for name in self._names(_joined(folder, start)) if matches(name)]
            else:  # `glob` asks for it and keeps the spelling of the question
                found = [path for start in found if self._real(_joined(folder, path := _joined(start, part))) is not None]
        return sorted(set(found))

    @cached_property
    def folders(self) -> list[str]:
        return [name for name, stamp in self._names(self.base).items() if stamp is None]

    @cached_property
    def unseen(self) -> dict[str, OSError]:
        found = {}
        for path, error in self.refused.items():
            package, _, inside = path.removeprefix(f"{self.base}/" if self.base else "").partition("/")
            top, *below = inside.split("/")
            is_built = norm(top) == norm("Files") and any(part.lower() in _BUILT for part in below)
            if self.stamp(self.path(package, "descriptor.json")) and (not inside or norm(top) in map(norm, scan.OF_ITEMS)) and not is_built:
                found[package] = error
        return found

    def snapshot(self, package: str) -> Snapshot:
        if package not in self._snapshots:
            self._snapshots[package] = self._items(package)
        return self._snapshots[package]

    def resource_folders(self, node: NodeId) -> list[str]:
        return self._owned(node.package).get((node.collection, norm(node.name)), [])

    def resources(self, node: NodeId) -> list[tuple[str, str]] | None:
        folders = self.resource_folders(node)
        return [(name[len("resource."):-len(".xml")], f"Resources/{folder}/{name}") for folder in folders
                for name in sorted(self._files_named(self.path(node.package, f"Resources/{folder}"), "resource.*.xml"), key=order)] if folders else None

    def rows_of(self, node: NodeId) -> tuple[list[str], list[str]]:
        folder = f"Data/{node.name}"
        inside = self.path(node.package, folder)
        rows = [path for path in sorted(self._files_named(inside, "**/data.json"), key=order)
                if "localization" not in path.lower().split("/")[:-1] and self.stamp(f"{inside}/{path}")[0]]
        # The first translation wins, so their order is a rule: en-US, then by name with its case.
        translated = sorted(self._files_named(f"{inside}/Localization", "data.*.json"), key=lambda name: (name != "data.en-US.json", name))
        return [f"{folder}/{path}" for path in rows], [f"{folder}/Localization/{name}" for name in translated]

    def remembering(self, known: Mapping[str, Snapshot]) -> Look:
        roots = tuple(f"{self.path(package)}/" for package in known)
        tree = {folder: {} if f"{folder}/" in roots else dict(names) for folder, names in self.tree.items() if f"{folder}/" in roots or not folder.startswith(roots)}

        def put(path: str, stamp: list[int] | None) -> None:
            folder, _, name = path.rpartition("/")
            if folder not in tree:
                tree[folder] = {}
                put(folder, None)
            tree[folder][name] = stamp

        for package, snapshot in known.items():
            for stats in snapshot.values():
                for path, stamp in stats.items():
                    put(self.path(package, path), stamp)
        return Look(self.base, tree, frozenset(link for link in self.links if not link.startswith(roots)), self.refused, self)

    def changed(self, gone: Iterable[str], new: Mapping[str, list[int]]) -> Look:
        """As if these files had gone and come, by their paths as the disk spells them. A folder that only they were in goes with them, and one that is there keeps its name."""
        tree = {folder: dict(names) for folder, names in self.tree.items()}
        for path in gone:
            folder, _, name = path.rpartition("/")
            del tree[folder][name]
            while not tree[folder] and folder != self.base:
                del tree[folder]
                folder, _, name = folder.rpartition("/")
                del tree[folder][name]
        spelled = {norm(folder): folder for folder in tree}

        def place(folder: str) -> str:
            if norm(folder) not in spelled:
                above, _, name = folder.rpartition("/")
                above = place(above)
                tree[above][name] = None
                spelled[norm(folder)] = _joined(above, name)
                tree[spelled[norm(folder)]] = {}
            return spelled[norm(folder)]

        for path, stamp in new.items():
            folder, _, name = path.rpartition("/")
            tree[place(folder)][name] = stamp
        return Look(self.base, tree, self.links, self.refused)

    def other_than(self, other: Look) -> set[str]:
        """Every path that is another one in one of the two, or not there."""
        return {_joined(folder, name) for one, two in ((self, other), (other, self)) for folder, names in one.tree.items()
                for name, stamp in names.items() if two.tree.get(folder, {}).get(name, False) != stamp}

    def as_on_disk(self, path: str) -> str | None:
        return self._real(path)

    # ---------- the tree ----------

    @cached_property
    def _spelled(self) -> dict[str, str]:
        return {norm(path): path for folder, names in self.tree.items() for path in (folder, *(_joined(folder, name) for name in names))}

    def _real(self, path: str) -> str | None:
        """The path as the disk spells it; None when nothing is there."""
        folder, _, name = path.rpartition("/")
        return path if path in self.tree or path and name in self.tree.get(folder, ()) else self._spelled.get(norm(path))

    def _files_named(self, folder: str, pattern: str) -> list[str]:
        return [path for path in self.listed(folder, pattern) if isinstance(self.stamp(f"{folder}/{path}"), list)]

    def _names(self, folder: str) -> dict[str, list[int] | None | bool]:
        real = self._real(folder)
        return {} if real is None else self.tree.get(real, {})

    def _folders(self, folder: str) -> Iterator[str]:
        """Those below, from it: what `**` stands for. A symbolic link is none of them."""
        for name, stamp in self._names(folder).items():
            if stamp is None and self._real(_joined(folder, name)) not in self.links:
                yield name
                yield from (f"{name}/{below}" for below in self._folders(_joined(folder, name)))

    # ---------- the items of a package ----------

    @cached_property
    def _snapshots(self) -> dict[str, Snapshot]:
        return {}

    @cached_property
    def _owners(self) -> dict[str, dict[tuple[str, str], list[str]]]:
        return {}

    def _files(self, folder: str, rel: str) -> dict[str, list[int]]:
        """The files below in the order of their paths; a linked folder is not entered."""
        found = {}
        for name, stamp in self.tree.get(folder, {}).items():
            if stamp is None:
                if f"{folder}/{name}" not in self.links:
                    found |= self._files(f"{folder}/{name}", f"{rel}/{name}")
            elif stamp:
                found[f"{rel}/{name}"] = stamp
        return found

    def _top(self, package: str, top: str) -> dict[str, dict[str, list[int]]]:
        """{folder: its files}, by name, those without a file as well."""
        inside = self._real(self.path(package, top))
        names = self.tree.get(inside, {}) if inside else {}
        return {name: self._files(f"{inside}/{name}", f"{top}/{name}") for name in sorted(names) if names[name] is None}

    def _with_a_schema(self, package: str) -> dict[tuple[str, str], tuple[str, dict[str, list[int]]]]:
        """A schema needs a file, a script its descriptor. (collection, name as `norm` has it) -> (name, files)."""
        found = {("Schemas", norm(name)): (name, files) for name, files in self._top(package, "Schemas").items() if files}
        return found | {("SqlScripts", norm(name)): (name, files) for name, files in self._top(package, "SqlScripts").items() if f"SqlScripts/{name}/descriptor.json" in files}

    def _owned(self, package: str) -> dict[tuple[str, str], list[str]]:
        """Item -> its folders of Resources."""
        if package not in self._owners:
            items, owned = self._with_a_schema(package), {}
            for folder in sorted(self._top(package, "Resources"), key=order):
                owner = scan.owner_of(folder, lambda collection, name: (collection, norm(name)) in items)
                if owner:
                    owned.setdefault(owner, []).append(folder)
            self._owners[package] = owned
        return self._owners[package]

    def _items(self, package: str) -> Snapshot:
        items, resources, owned = {}, self._top(package, "Resources"), self._owned(package)
        for key, (name, files) in self._with_a_schema(package).items():
            for folder in sorted(owned.get(key, ())):
                files.update(resources[folder])
            items[NodeId(package, key[0], name)] = files
        inside, is_code = self._real(self.path(package, "Files")), _matcher("*.cs")
        code = {path: stamp for path, stamp in self._files(inside, "Files").items() if is_code(path.rpartition("/")[2])} if inside else {}
        items |= {NodeId(package, "Files", path): {path: stamp} for path, stamp in code.items() if not any(part.lower() in _BUILT for part in path.split("/")[1:])}
        return items | {NodeId(package, "Data", name): files for name, files in self._top(package, "Data").items() if files}


def _joined(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder and name else folder or name


def _matcher(part: str) -> Callable[[str], object]:
    """As `pathlib` matches a name here: it leaves the case to the expression, and that is not the comparison of `norm`."""
    return re.compile(fnmatch.translate(part), re.IGNORECASE if os.name == "nt" else 0).match


def look(folder: Path, root: Path) -> Look:
    tree, links, refused = {}, set(), {}
    base = "packages" if root != folder else ""

    def walk(path: str, name: str, above: tuple[str, ...]) -> None:
        try:
            found = sorted(os.scandir(path), key=lambda entry: (order(entry.name), entry.name))
            stamps = {entry.name: None if entry.is_dir() else stamp_of(entry) for entry in found}
        except (FileNotFoundError, NotADirectoryError):  # gone since its parent was read
            return
        except OSError as error:
            if name == base:
                raise  # then nothing is seen
            tree[name], refused[name] = {}, error
            if name.rpartition("/")[0] == base and scan.is_package(Path(path)):  # a closed package is one; it counts as last seen, so its stamp is no matter
                tree[name]["descriptor.json"] = [0, 0]
            return
        names = tree[name] = {}
        for entry in found:
            inside, beyond = _joined(name, entry.name), above
            if not name and norm(entry.name) in map(norm, (OWN_FOLDER, BOX, MARK)):
                continue
            names[entry.name] = stamps[entry.name]
            if stamps[entry.name] is not None:
                continue
            if entry.is_symlink() or entry.is_junction():
                target, beyond = os.path.realpath(entry.path), (*above, os.path.realpath(path))
                if entry.is_symlink():
                    links.add(inside)
                if any((place + os.sep).startswith(target + os.sep) for place in beyond):  # it leads back to where we are
                    tree[inside] = {}
                    continue
            walk(entry.path, inside, beyond)

    walk(str(folder), base, ())
    if base and (root / BASES).is_dir():
        walk(str(root / BASES), BASES, ())
    return Look(base, tree, frozenset(links), refused)


def stamp_of(entry: os.DirEntry | Path) -> list[int] | bool:
    try:
        stat = entry.stat()
    except FileNotFoundError:
        return False
    return [stat.st_size, stat.st_mtime_ns]
