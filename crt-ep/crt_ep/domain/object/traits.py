"""What the schema of an object says, one word for each group of keys, so that what belongs to which package is no matter of the index. What says nothing has no word: who made it
and when, what the designer writes into every object, and a flag that is off and was never on.

There is no word for a filter: no key of a column or an object holds one. It stands in a rule or on a page.
"""

from __future__ import annotations

import json
import re
from typing import NamedTuple

from crt_ep.domain.schema.diff import DIFF_LINE_RE, parse_diff, tokens
from crt_ep.domain.schema.identity import is_uid

COLUMNS, EVENTS, UNCLEAR = "columns", "events", "unclear"  # the last one: something stands there that is not read here, so nothing is known of the rest
# "": it says nothing that is a matter here. A key that stands nowhere is a word itself, `key <name>`.
_OF_OBJECT = {"D1": "virtual", "D10": "view", "D3": "primary", "D4": "display", "D6": "index", "D29": "tables", "D30": "tables", "D31": "tables", "D15": "rights", "D16": "rights", "D17": "rights", "D26": "rights",
              "D24": "change-log", "D32": "deactivation", "D33": "portal", "D38": "live-editing", "D37": "colour", "D21": "owner",
              **dict.fromkeys(("ManagerName", "UId", "A2", "A3", "A4", "A5", "B1", "B2", "B3", "B6", "B7", "B8", "D8"), "")}
_OF_COLUMN = {"E6": "index", "E8": "link", "E9": "link", "E21": "localizable", "E2": "required", "E12": "default", "E22": "mask", "E25": "mask", "E5": "copy", "E20": "list",
              "E16": "change-log", "E15": "usage", "E19": "multiline", "E23": "sensitive", **dict.fromkeys(("UId", "A2", "A3", "A4", "A5", "S2", "S4", "E17", "E18"), "")}
# What is structure in a new column is a saying of its own when it is changed in one that is there: its type and its name, and what it looks up.
_CHANGED = {"S2": COLUMNS, "A2": COLUMNS, "S4": "link", "E17": "link", "E18": "link"}
# The designer writes these for every object and takes them from the parent when they are off; it says something only when they are on.
_ROUTINE = frozenset({"E16", "D1"})
_INSIDE = {"D20": re.compile(r"A2|A5|FA\d+"), "D36": re.compile(r"A3|BS1"),  # which events are raised, and the advanced mode of the designer
           "EG1": re.compile(r"UId|ManagerName|A\d+|B\d+|BK\d+|FJ1|IJ\d+|JC1|Labels")}  # the process of the events: only its code is of interest
_CODE = frozenset({"CH1", "C4", "BK32", "FK1"})  # of a script task, a method, the methods of a process, an event
_COMMENT = re.compile(r"/\*.*?\*/|//[^\r\n]*|\s+", re.S)


def is_known(key: str, *, of_column: bool = False) -> bool:
    return key in _OF_COLUMN if of_column else key == "D2" or key in _OF_OBJECT or key in _INSIDE


class Said(NamedTuple):
    words: list[str]
    lookups: list[tuple[str, str]]  # (a column, by its name or, where only the parent knows that, by its UId; the UId of the object it looks up)
    defaults: list[tuple[str, str]]  # (the object a column looks up, or "" where it is not said here; the record it has as a default), UIds


def traits_of(metadata: str) -> Said:
    """Of a whole tree or of the lines of a diff: what is added to the parent, and what is changed of it. What takes the place of a whole column, or of all of them, is not read."""
    reading, text = _Reading(), metadata.lstrip("\ufeff \t\r\n")
    if text.startswith("{"):
        schema = json.loads(text)
        for part in ("MetaData", "Schema"):
            schema = schema.get(part) if isinstance(schema, dict) else None
        if not isinstance(schema, dict):
            reading.words.add(UNCLEAR)
        for key, value in schema.items() if isinstance(schema, dict) else ():
            reading.read([key], value, "+")
    else:
        if text and not DIFF_LINE_RE.match(text.split("\n", 1)[0].rstrip("\r")):
            reading.words.add(UNCLEAR)
        for operation, path, value in parse_diff(text):
            keys = tokens(path)
            if keys and operation != "~" and not (keys[0] == "EG1" and len(keys) > 1 and keys[1] not in ("BK4", "B1", "BK32") and _INSIDE["EG1"].fullmatch(str(keys[1]))):  # most of the text
                reading.read(keys, None if operation == "-" else json.loads(value), operation)
    return reading.said()


class _Reading:
    def __init__(self):
        self.words: set[str] = set()
        self.added: dict[str, dict] = {}  # the columns that are new here, by UId, as they stand after the last line
        self.changed: dict[str, dict] = {}  # and of those that were there, what is said of them

    def said(self) -> Said:
        for column in self.added.values():
            self.words |= {COLUMNS, *(_OF_COLUMN.get(key, f"key {key}") for key, value in column.items() if _says(key, value, "+"))}
        lookups, defaults = set(), set()
        for uid, column in (*self.added.items(), *self.changed.items()):
            looks_up, default = column.get("S4"), column.get("E12")
            if is_uid(looks_up):
                lookups.add((column["A2"] if isinstance(column.get("A2"), str) else uid, looks_up.lower()))
            if isinstance(default, dict) and default.get("FB1", 1) == 1 and is_uid(default.get("FB2")):  # 1: a constant; of an inherited default only what is changed is said
                defaults.add((looks_up.lower() if is_uid(looks_up) else "", default["FB2"].lower()))
        return Said(sorted(self.words - {""}), sorted(lookups), sorted(defaults))

    def read(self, path: list, value: object, operation: str) -> None:
        key = path[0]
        if key == "D2":
            self._columns(path[1:], value, operation)
        elif key in _INSIDE:
            self._inside(key, path[1:], value, operation)
        elif _says(key, value, operation):
            self.words.add(_OF_OBJECT.get(key, f"key {key}"))

    def _columns(self, path: list, value: object, operation: str) -> None:
        if len(path) < 2 and operation == "+":  # one column, or several
            for column in value if isinstance(value, list) else [value]:
                if isinstance(column, dict):
                    self.added[str(column.get("UId") or f"#{len(self.added)}").lower()] = column
                elif column is not None:
                    self.words.add(UNCLEAR)
        elif not path or not isinstance(path[0], tuple) or len(path) == 1 and operation != "-":
            self.words.add(UNCLEAR)
        elif len(path) == 1:
            if self.added.pop(path[0][0].lower(), None) is None:
                self.words.add(COLUMNS)
        else:
            self._property(path[0][0].lower(), path[1:], value, operation)

    def _property(self, uid: str, path: list, value: object, operation: str) -> None:
        key = path[0]
        if uid not in self.added and _says(key, value, operation):
            self.words.add(_CHANGED.get(key) or _OF_COLUMN.get(key, f"key {key}"))
        into = self.added[uid] if uid in self.added else self.changed.setdefault(uid, {})
        for step in path[:-1]:
            if not isinstance(into.get(step), dict):
                into[step] = {}
            into = into[step]
        if operation == "-":
            into.pop(path[-1], None)
        else:
            into[path[-1]] = value

    def _inside(self, key: str, path: list, value: object, operation: str) -> None:
        if not path:
            for name, one in value.items() if isinstance(value, dict) else ():
                self._inside(key, [name], one, "+")
            if value is not None and not isinstance(value, dict):
                self.words.add(UNCLEAR)
        elif not _INSIDE[key].fullmatch(str(path[0])):
            if _says(path[0], value, operation):
                self.words.add(f"key {key}.{path[0]}")
        elif key == "EG1" and _has_code(value, path[-1]):
            self.words.add(EVENTS)
        elif key == "D20" and value is True:
            self.words.add("raised")


def _says(key: str, value: object, operation: str) -> bool:
    """A key that is new says something when it is on; one that is changed or taken away says it of what the parent has. `E5` is on where nobody writes it."""
    is_on = value not in ("null", "", None, False, [], {}) or key == "E5" and value is False
    return is_on if operation == "+" or key in _ROUTINE else True


def _has_code(said: object, key) -> bool:
    """The designer gives an object a process, and some of them a script that is all comment and returns true: neither does anything."""
    if isinstance(said, dict):
        return any(_has_code(one, name) for name, one in said.items())
    if isinstance(said, list):
        return any(_has_code(one, key) for one in said)
    return key in _CODE and isinstance(said, str) and _COMMENT.sub("", said) not in ("", "returntrue;")
