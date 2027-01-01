"""Which package an item goes to: the levels and the map of `architecture.json`. It knows the keys of that file, and no other module does.

The line for an item goes before the one for its package, and that before the rule of its kind. The levels are those of the skill `creatio-architecture`.

An object is two things: what the database holds, which belongs to level 1, and what the application makes of it, which belongs above. So a copy of one has one or two parts, each with its
package (`parts_of`). **Level 1 has no exception: a line of the map places a copy, and not its parts.** What may not stand there goes up, whether the copy is moved there or was there.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Set
from dataclasses import dataclass
from typing import NamedTuple

from crt_ep.domain.schema.identity import NodeId

LAYER, PAGE_BINDING = "layer", "page-binding"  # traits of an item beside those of its entry: it replaces another one; its rows register a page or a section
TOGETHER, GAINS, OUTSIDE, NO_SITE = WORDS = ("installed-together", "gains-allowed", "outside-needs-none-of-ours", "without-a-site")
PAGE_OBJECTS = frozenset({"SysModule", "SysModuleEdit", "SysModuleEntity", "SysModuleInWorkplace", "SysWorkplace", "SysDetail", "SysDcmSettings", "SysDcmSchemaInSettings", "Desktop",
                          "VwProcessLibInFolder", "ProcessInModules", "SysSchemaAdminUnitRight", "SysProcessSchemaOperationRight"})  # their rows are such a binding
# What an object may say in the package of the objects: what the database holds of it, and nothing else. So objects that refer to each other, as they do, never make two packages refer to each other. All
# other words of `domain/object/traits.py`, one nobody knows as well, are the application's and belong to the copy above. `raised`: the designer sets it for a script that does nothing; real code is `events`.
STAYS = frozenset({"columns", "primary", "display", "index", "virtual", "view", "tables", "link", "localizable", "raised"})
COLUMNS, RAISED = "columns", "raised"  # the second one: it says nothing, so nothing has to go down for it
ITEM_FOLDERS = ("Schemas", "SqlScripts", "Data", "Resources")
_NAME = re.compile(r'[^\\/:*?"<>|\x00-\x1f]*[^\\/:*?"<>|\x00-\x1f. ]')
WHOLE, LOWER, UPPER = "", "lower", "upper"
_LEVEL_OF = {"object": 1, "data": 2, "sql": 2, "user-task": 3, "source": 3, "csharp": 3, "client": 3, "file": 3,
             "page": 4, "classic": 4, "mobile": 4, "related-page": 4, "rules": 4, "process": 4, "dcm": 4, "service": 4, "connections": 4, "resources": 4}


class Thing(NamedTuple):
    """An item, and all that is asked to place it."""
    node: NodeId
    kind: str
    name: str  # as it says it itself, for the patterns of a level
    traits: frozenset[str]


class Part(NamedTuple):
    """What of an item goes to one package."""
    node: NodeId
    package: str  # "": it has to go somewhere else than the rest, and no rule says where
    role: str  # WHOLE, or which of the two it is
    words: tuple[str, ...]  # of an object: what it says


class Said(NamedTuple):
    by: str
    on: str
    packages: tuple[str, ...]  # what the word was given for, when it is about packages


@dataclass(frozen=True)
class Levels:
    number: Mapping[str, int]  # of every package a level names
    rules: Mapping[int, tuple[tuple[str, str], ...]]  # level -> (pattern of a name, package), the first one that fits
    needs: Mapping[str, tuple[str, ...]]
    packages: Mapping[str, str]  # the lines for a package
    items: Mapping[NodeId, str]  # and for an item
    said: Mapping[str, Said]

    @property
    def ground(self) -> str:
        """The package of level 1."""
        return next(package for package, level in self.number.items() if level == 1)


def path_of(node: NodeId) -> str:
    """As on the disk, from the folder of packages. A file is one below its package, whatever its folder."""
    return f"{node.package}/{node.name}" if node.collection == "Files" else f"{node.package}/{node.collection}/{node.name}"


def node_at(path: str) -> NodeId | None:
    package, _, inside = path.partition("/")
    folder, _, name = inside.partition("/")
    if not (package and inside):
        return None
    return NodeId(package, folder, name) if folder in ITEM_FOLDERS and name and "/" not in name else NodeId(package, "Files", inside)


def place(levels: Levels, thing: Thing) -> str | None:
    """None: no line names it and no rule fits. What replaces an object goes above it, so that the data stays when the logic is taken back; its columns are another matter."""
    target = levels.items.get(thing.node) or levels.packages.get(thing.node.package)
    if target:
        return target
    level = 4 if thing.kind.startswith("addon") or thing.traits & {LAYER, PAGE_BINDING} and thing.kind in ("object", "data") else _LEVEL_OF.get(thing.kind)
    if thing.kind == "process" and "script" in thing.traits:
        level = 3
    return next((package for pattern, package in levels.rules.get(level or 0, ()) if _fits(thing.name, pattern)), None)


def parts_of(levels: Levels, thing: Thing) -> tuple[Part, ...]:
    """Empty when it has no place; the first one is where the item itself goes. An object of its own that goes elsewhere than to level 1 stays whole, and so does all in a package that is kept. A copy over
    another one that says anything of the table keeps its upper part, whatever is in it: nobody here can say that it is empty."""
    package = place(levels, thing)
    if package is None:
        return ()
    if thing.kind != "object":
        return (Part(thing.node, package, WHOLE, ()),)
    words, is_kept = sorted(thing.traits - {LAYER}), package == thing.node.package and package not in levels.number
    if package == levels.ground:
        lower, upper = tuple(word for word in words if word in STAYS), tuple(word for word in words if word not in STAYS)
        if upper:
            above = place(levels, Thing(NodeId("", thing.node.collection, thing.node.name), "object", thing.name, frozenset({LAYER})))
            return Part(thing.node, package, LOWER, lower), Part(thing.node, above or "", UPPER, upper)
    elif LAYER in thing.traits and not is_kept and (lower := tuple(word for word in words if word in STAYS - {RAISED})):
        return Part(thing.node, package, UPPER, tuple(word for word in words if word not in lower)), Part(thing.node, levels.ground, LOWER, lower)
    return (Part(thing.node, package, WHOLE, tuple(words)),)


def _fits(name: str, pattern: str) -> bool:
    return bool(re.fullmatch(re.escape(pattern).replace(r"\*", ".*").replace(r"\?", "."), name, re.S))


def levels_of(data: object, things: Set[NodeId], folders: Mapping[str, str]) -> Levels:
    """`folders`: {the folder of each package here: the name it says}. ValueError with every reason, one a line."""
    wrong: list[str] = []
    data = data if isinstance(data, dict) else {}
    number, rules, needs = _levels(data.get("levels"), wrong)
    wrong += [f"{name}: its folder has another name, {folder}" for folder, name in folders.items() if name in number and folder != name]
    wrong += [f"{name}: the package in the folder of this name says another one, {folders[name]}" for name in number if folders.get(name, name) != name]
    wrong += [f"{package}: needs itself" for package, needed in needs.items() if package in needed]
    lines = data.get("map", {})
    if not isinstance(lines, dict) or set(lines) - {"packages", "items", "said"}:
        wrong.append("map: takes packages, items and said, and nothing else")
        lines = {}
    packages = _lines(lines.get("packages", []), "package", wrong)
    named = _lines(lines.get("items", []), "item", wrong)
    wrong += [f"{package}: no package of this name is here" for package in packages if package not in folders]
    wrong += [f"{path}: no item or file of this path is here" for path in named if node_at(path) not in things]
    for what, own, to in [(what, what.partition("/")[0], to) for what, to in (*packages.items(), *named.items())]:
        if to not in number and to != own:
            wrong.append(f"{what}: {to} is no package of a level, and not its own")
    said = _said(lines.get("said", []), wrong)
    if wrong:
        raise ValueError("\n".join(wrong))
    return Levels(number, rules, needs, packages, {node_at(path): to for path, to in named.items()}, said)


def _texts(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(one, str) and one for one in value)


def _levels(given: object, wrong: list[str]) -> tuple[dict[str, int], dict[int, tuple[tuple[str, str], ...]], dict[str, tuple[str, ...]]]:
    number: dict[str, int] = {}
    rules, needs = {}, {}
    for level in given if isinstance(given, list) else []:
        at = level.get("level") if isinstance(level, dict) else None
        if not isinstance(at, int) or isinstance(at, bool) or at in rules:
            wrong.append(f"levels: {at!r} is no number of a level, or stands twice")
            continue
        if "package" in level and "packages" in level:
            wrong.append(f"level {at}: has `package` and `packages`; one of the two")
        named = [level["package"]] if "package" in level else level.get("packages", [])
        patterns = named if isinstance(named, dict) else {package: ["*"] for package in named} if _texts(named) and len(named) == 1 else {}
        names = [package for package in named if package != "*"] + [named[package] for package in named if package == "*"] if isinstance(named, dict) else named
        if not _texts(names) or not names or not all(_texts(globs) and "[" not in "".join(globs) for package, globs in patterns.items() if package != "*") or not _texts(level.get("dependsOn", [])):
            wrong.append(f"level {at}: needs `package`, or `packages` with the patterns of each, in which * and ? stand for anything")
            names, patterns = [], {}
        wrong += [f"{package}: is no name of a folder" for package in names if not _NAME.fullmatch(package) or not package.strip(".")]
        wrong += [f"{package}: stands in two levels" for package in names if number.get(package, at) != at]
        number |= dict.fromkeys(names, at)
        rules[at] = (*((glob, package) for package, globs in patterns.items() if package != "*" for glob in globs), *([("*", patterns["*"])] if "*" in patterns else ()))
        if level.get("dependsOn"):
            needs |= dict.fromkeys(names, tuple(sorted(set(level["dependsOn"]))))
    if 1 not in rules or list(number.values()).count(1) != 1:
        wrong.append('levels: needs an entry {"level": 1, "package": "<name>"}')
    return number, rules, needs


def _lines(given: object, key: str, wrong: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for line in given if isinstance(given, list) else [None]:
        if not isinstance(line, dict) or set(line) - {key, "to", "why"} or not _texts([line.get(key), line.get("to")]) or not isinstance(line.get("why", ""), str):
            wrong.append(f"map, {key}s: a line is {{\"{key}\": ..., \"to\": ..., \"why\": ...}}, not {line!r:.80}")
        elif line[key] in found:
            wrong.append(f"{line[key]}: has two lines")
        else:
            found[line[key]] = line["to"]
    return found


def _said(given: object, wrong: list[str]) -> dict[str, Said]:
    found: dict[str, Said] = {}
    for line in given if isinstance(given, list) else [None]:
        word = line.get("line") if isinstance(line, dict) else None
        packages = line.get("packages", []) if isinstance(line, dict) else []
        if word not in WORDS or not _texts([line.get("by"), line.get("on")]) or not _texts(packages) or bool(packages) != (word == OUTSIDE) or set(line) - {"line", "by", "on", "packages"}:
            wrong.append(f"map, said: a line is one of {', '.join(WORDS)} with by and on, the packages with {OUTSIDE} alone, not {line!r:.80}")
        elif word in found:
            wrong.append(f"{word}: is said twice")
        else:
            found[word] = Said(line["by"], line["on"], tuple(sorted(packages)))
    return found
