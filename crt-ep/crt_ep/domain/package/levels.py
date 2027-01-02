"""Which package an item goes to: the levels and the map of `architecture.json`. The file itself is read in `architecture.py`.

The line for an item goes before the one for its package, and that before the rule of its kind. The levels are those of the skill `creatio-architecture`.

An object is two things: what the database holds, which belongs to level 1, and what the application makes of it, which belongs above. So a copy of one has one or two parts, each with its
package (`parts_of`). **Level 1 has no exception: a line of the map places a copy, and not its parts.** What may not stand there goes up, whether the copy is moved there or was there.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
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
