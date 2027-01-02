"""The file of the map, `architecture.json`: its levels and its lines as `Levels`, or every reason why it is none. The only module that knows its keys; what the check of the layers
reads of it beside them is left alone."""

from __future__ import annotations

import re
from collections.abc import Mapping, Set

from crt_ep.domain.schema.identity import NodeId, node_at

from .levels import OUTSIDE, WORDS, Levels, Said

_NAME = re.compile(r'[^\\/:*?"<>|\x00-\x1f]*[^\\/:*?"<>|\x00-\x1f. ]')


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
