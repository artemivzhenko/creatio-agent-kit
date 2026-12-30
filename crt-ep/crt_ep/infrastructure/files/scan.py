"""How a package lies on the disk: which files make which item. `look.py` walks it."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path


def _is(kind: Callable[[int], bool], path: Path) -> bool:
    """`kind`: a file or a folder. Only "not found" is a no; any other error says nothing, and goes to the caller."""
    try:
        return kind(os.stat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def is_package(folder: Path) -> bool:
    """For a folder inside a folder of packages: one that may not be asked about can be a package, and is then named as one that cannot be looked at."""
    try:
        return _is(stat.S_ISREG, folder / "descriptor.json")
    except OSError:
        return True


def packages_in(folder: Path) -> list[Path]:
    return sorted(path for path in folder.iterdir() if is_package(path))


def packages_of(path: Path | str) -> list[Path]:
    """The package folders a path means: a package, a clio workspace root, or a folder of packages. Which one it is has to be known, or it would be another workspace
    over the same store: a refusal is raised."""
    path = Path(path)
    if _is(stat.S_ISREG, path / "descriptor.json"):  # by the name its folder has on the disk, whatever was typed: the store knows it by that one
        return [next((child for child in path.parent.iterdir() if norm(child.name) == norm(path.name)), path)]
    root = path / "packages" if _is(stat.S_ISDIR, path / "packages") else path
    packages = packages_in(root) if _is(stat.S_ISDIR, root) else []
    if not packages:
        raise FileNotFoundError(f"{path} is neither a package nor a folder with packages")
    return packages


def owner_of(folder: str, is_item: Callable[[str, str], bool]) -> tuple[str, str] | None:
    """(collection, name as `norm` has it) of the item a folder of Resources belongs to. A file has one owner: of the names that claim the folder, each of its
    beginnings up to a dot, the longest; of a schema and a script the schema."""
    names = [folder[:at] for at, letter in enumerate(folder) if letter == "."][::-1]
    return next(((collection, norm(name)) for name in names for collection in ("Schemas", "SqlScripts") if is_item(collection, name)), None)


def order(path: str) -> list[str]:
    """What the paths of this system are sorted by, as `pathlib` does it. It says which of two comes first and never that two are one: for that there is `norm`,
    and the two rules are not the same for every letter."""
    return (path.lower() if os.name == "nt" else path).split("/")


def norm(name: str) -> str:
    """Two names are one when this is equal; which comes first is another question: `order`. A file name as this system compares it (Windows: whatever its case).
    The owner of a resource folder is found by it, not by the rule of names (`folded`): a system that tells `UsrOrder` from `usrorder` has a folder for each."""
    return os.path.normcase(name) if os.name == "nt" else name

