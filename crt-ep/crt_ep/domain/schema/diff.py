"""The line diff a package stores for a schema that has a parent (entities, replacing addons, replacing pages).

    = MetaData.Schema.<path> <json>    the key exists in the parent, the value differs
    + MetaData.Schema.<path> <json>    the key is new; on a list path the value is a new item
    - MetaData.Schema.<path>           the key (or list item) of the parent is removed
    ~ MetaData.Schema.<path> [uids]    the order of a list, by item UId

A path is dotted keys; `["uid"]` selects the list item with that UId. Values are JSON and may
span lines. `apply` turns parent + diff into the effective schema; `set` / `delete` change one
path and pick the operation by comparing with the parent, the way the platform writes them.
Untouched lines keep their bytes.
"""

from __future__ import annotations

import copy
import json
import re
from typing import NamedTuple

from crt_ep.shared.json_text import render_json, repeated_keys

DIFF_LINE_RE = re.compile(r"^([=+\-~]) (MetaData\.Schema\S*)(?: (.*))?$")


def _depth(text: str) -> int:
    """Brackets a JSON fragment leaves open (strings ignored)."""
    bare = re.sub(r'"(?:[^"\\]|\\.)*"', "", text)
    return sum(bare.count(c) for c in "{[") - sum(bare.count(c) for c in "}]")


def parse_diff(text: str) -> list[tuple[str, str, str]]:
    """Lines of a replacing schema's metadata.json (`op path value`, values may span lines) as (op, path, value), the lines
    of a value joined by LF. Two forms of the platform's own files are read as meant: an operation line met inside a value
    that has not closed (`~ MetaData.Schema.D2 [order]` before a column's last `}`) comes after that value, and blank lines
    after a value are not part of it. Either line end reads the same."""
    ops, deferred, depth = [], [], 0
    for line in text.replace("\r\n", "\n").split("\n"):
        m = DIFF_LINE_RE.match(line)
        if m and depth > 0:
            deferred.append(m)
            continue
        if m:
            ops.append([m.group(1), m.group(2), [m.group(3) or ""]])
            depth = _depth(m.group(3) or "")
        elif ops:
            ops[-1][2].append(line)
            depth += _depth(line)
            if depth <= 0 and deferred:
                ops += [[d.group(1), d.group(2), [d.group(3) or ""]] for d in deferred]
                deferred = []
    ops += [[d.group(1), d.group(2), [d.group(3) or ""]] for d in deferred]  # a value that never closed: keep them anyway
    for op in ops:
        while len(op[2]) > 1 and not op[2][-1].strip():
            op[2].pop()
    return [(op, path, "\n".join(v)) for op, path, v in ops]


ROOT = "MetaData.Schema"
_TOKEN_RE = re.compile(r'\["([^"]+)"\]|([^.\[]+)')
_MISSING = object()


def tokens(path: str) -> list:
    """'MetaData.Schema.D2.["u"].E16' -> ['D2', ('u',), 'E16'] (a tuple is a UId selector); the root is dropped."""
    if path == ROOT:
        return []
    if not path.startswith(ROOT + "."):
        raise ValueError(f"not a schema path: {path}")
    return [(m.group(1),) if m.group(1) else m.group(2) for m in _TOKEN_RE.finditer(path[len(ROOT) + 1:])]


def path_of(*parts) -> str:
    """path_of("D2", ("uid",), "E16") -> 'MetaData.Schema.D2.["uid"].E16'."""
    return ".".join([ROOT] + [f'["{p[0]}"]' if isinstance(p, tuple) else p for p in parts])


def _child(node, token):
    if isinstance(token, tuple):
        if not isinstance(node, list):
            return _MISSING
        return next((i for i in node if isinstance(i, dict) and str(i.get("UId", "")).lower() == token[0].lower()), _MISSING)
    return node.get(token, _MISSING) if isinstance(node, dict) else _MISSING


def get(schema: dict, path: str, default=None):
    node = schema
    for t in tokens(path):
        node = _child(node, t)
        if node is _MISSING:
            return default
    return node


def has(schema: dict, path: str) -> bool:
    return get(schema, path, _MISSING) is not _MISSING


def _place(schema: dict, op: str, path: str) -> tuple:
    """The container a line changes, and the key or the UId selector in it. What is missing on the way is made, unless the line removes."""
    toks = tokens(path)
    if not toks or op == "~" and isinstance(toks[-1], tuple):
        raise KeyError(f"{path}: names no key")
    node = schema
    for t, following in zip(toks, toks[1:]):
        nxt = _child(node, t)
        if nxt is _MISSING:
            if isinstance(t, tuple) or op == "-" or not isinstance(node, dict):
                raise KeyError(f"{path}: {t} not found")
            # `D2.["<uid>"]...` names an item: the missing container is a list, never a dict a later `~` cannot sort (S20-T04)
            nxt = node.setdefault(t, [] if isinstance(following, tuple) else {})
        node = nxt
    if not isinstance(node, list if isinstance(toks[-1], tuple) else dict):
        raise KeyError(f"{path}: {toks[-1]} of {type(node).__name__}")
    return node, toks[-1]


def apply_op(schema: dict, op: str, path: str, value) -> None:
    """Apply one line to an effective schema (in place). Raises KeyError when the line finds no place: the path does not resolve, or leads to
    a dict where the line means a list, or the other way round."""
    node, last = _place(schema, op, path)
    if op == "-":
        if isinstance(last, tuple):
            item = _child(node, last)
            if item is _MISSING:
                raise KeyError(f"{path}: item not found")
            node.remove(item)
        else:
            node.pop(last, None)
        return
    if op == "~":
        items = node.get(last, [])
        if not isinstance(items, list) or not isinstance(value, list):
            raise KeyError(f"{path}: an order line over {type(items).__name__} with {type(value).__name__}, not two lists")
        rank = {str(u).lower(): i for i, u in enumerate(value)}
        items.sort(key=lambda i: rank.get(str(i.get("UId", "")).lower() if isinstance(i, dict) else "", len(rank)))
        return
    if isinstance(last, tuple):
        item = _child(node, last)
        if not isinstance(value, dict):
            raise KeyError(f"{path}: an item is an object, not {type(value).__name__}")
        if item is _MISSING:
            node.append(value)
        else:
            item.clear()
            item.update(value)
        return
    current = node.get(last, _MISSING)
    if op == "+" and isinstance(current, list) and isinstance(value, dict):
        current.append(value)  # a new item of a parent list
    elif op == "+" and current is _MISSING and isinstance(value, dict) and "UId" in value and last not in ("D36", "D35", "D20", "EG1"):
        node[last] = [value]  # the first item of a list the parent does not have
    else:
        node[last] = value


class Applied(NamedTuple):
    """An effective schema, and the paths of the lines that found no place in the parent (the parent known here is not the whole
    hierarchy the platform merges)."""
    schema: dict
    unresolved: list[str]


class SchemaDiff:
    """The lines of a diff metadata.json: [op, path, raw value text, parsed value]."""

    def __init__(self, text: str):
        self.lines: list[list] = [[op, path, raw, json.loads(raw) if raw else None] for op, path, raw in parse_diff(text)]

    def __eq__(self, other) -> bool:
        return isinstance(other, SchemaDiff) and self.render() == other.render()

    # -- read ---------------------------------------------------------------- #

    def apply(self, parent: dict) -> Applied:
        """parent schema + these lines -> effective schema, a new dict. Neither the parent nor this diff changes."""
        schema = copy.deepcopy(parent)
        unresolved = []
        for op, path, _, value in self.lines:
            try:
                apply_op(schema, op, path, copy.deepcopy(value))
            except KeyError:
                unresolved.append(path)
        return Applied(schema, unresolved)

    def find(self, path: str, op: str | None = None) -> list | None:
        return next((ln for ln in self.lines if ln[1] == path and (op is None or ln[0] == op)), None)

    def value(self, path: str, default=None):
        ln = self.find(path)
        return ln[3] if ln and ln[0] != "-" else default

    def added_items(self, list_path: str) -> list[dict]:
        """Items this diff adds to a list (`+ <list_path> {item}`), as live dicts: editing them edits the line."""
        return [ln[3] for ln in self.lines if ln[0] == "+" and ln[1] == list_path and isinstance(ln[3], dict)]

    # -- change -------------------------------------------------------------- #

    def _drop(self, path: str, prefix: bool = False) -> None:
        self.lines = [ln for ln in self.lines if not (ln[1] == path or prefix and ln[1].startswith(path + "."))]

    def put(self, op: str, path: str, value, before: str | None = None) -> None:
        """Insert a line as given (before the `~` line of `before` when there is one)."""
        line = [op, path, None, value]
        at = next((i for i, ln in enumerate(self.lines) if before and ln[1] == before and ln[0] == "~"), None)
        self.lines.insert(len(self.lines) if at is None else at, line)

    def set(self, parent: dict, path: str, value) -> None:
        """Make the effective value at `path` equal `value`: no line when the parent already has it, `=` when the
        parent has another value, `+` when the parent lacks the key."""
        self._drop(path)
        if has(parent, path):
            if get(parent, path) != value:
                self.put("=", path, value)
        else:
            self.put("+", path, value)

    def delete(self, parent: dict, path: str) -> None:
        """Make the key absent in the effective schema."""
        self._drop(path)
        if has(parent, path):
            self.put("-", path, None)

    def add_item(self, list_path: str, item: dict) -> None:
        """A new list item; when the diff orders the list, the item goes last in the order too."""
        order = self.find(list_path, "~")
        self.put("+", list_path, item, before=list_path if order else None)
        if order:
            order[3] = order[3] + [item["UId"]]
            order[2] = None

    def remove_item(self, list_path: str, uid: str) -> None:
        """Remove an item this diff added, every line about it and its place in the order."""
        self.lines = [ln for ln in self.lines if not (ln[0] == "+" and ln[1] == list_path and isinstance(ln[3], dict) and ln[3].get("UId") == uid)]
        self._drop(f'{list_path}.["{uid}"]', prefix=True)
        order = self.find(list_path, "~")
        if order:
            order[3] = [u for u in order[3] if u != uid]
            order[2] = None

    # -- write --------------------------------------------------------------- #

    def render(self) -> str:
        """The lines as text. One nobody touched keeps its text; an item edited in place keeps the spelling of its other keys."""
        return "\n".join(f"{op} {path}" + (f" {text}" if text else "") for op, path, text in
                         ((op, path, self._text(op, path, raw, value)) for op, path, raw, value in self.lines))

    @staticmethod
    def _text(op: str, path: str, raw: str | None, value) -> str:
        if op == "-" or raw is not None and json.dumps(json.loads(raw) if raw else None) == json.dumps(value):
            return raw or ""
        if raw and (lost := repeated_keys(raw)):
            raise ValueError(f"{path}: the key {lost[0]!r} stands twice in the item, and a change would lose one of them")
        return render_json(value, raw or "", compact=not isinstance(value, dict))
