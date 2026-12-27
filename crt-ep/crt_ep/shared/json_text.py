"""JSON written back in the spelling of the text it came from.

One value has many spellings (`0.00` and `0.0`, `"A\\/B"` and `"A/B"`), and Python's `json` keeps none of them. `render_json` gives every
key, string and number the literal that stands at the same place of `source`, as long as the literal still means the value. The members of
a list are matched by what they hold, so a removed or a moved one does not take the spelling of the others with it.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from difflib import SequenceMatcher

_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
_SCALAR = re.compile(r'"(?:[^"\\]|\\.)*"|-?(?:\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|Infinity)|NaN|true|false|null')
_DATE = re.compile(r'"/(Date\([^)"]*\))/"')
_INDENT = re.compile(r"\n([ \t]+)\S")


class _Members(tuple):
    """An object of the source: (key literal, child) pairs."""


def render_json(value, source: str = "", *, compact: bool = False) -> str:
    """`value` as JSON with the indentation, the last line break and the spelling of `source`; without a source two spaces and none."""
    shape = _shape(source) if any(_usual(json.loads(literal)) != literal for literal in _SCALAR.findall(source)) else None
    indent = _INDENT.search(source)
    text = _write(value, shape, None if compact else indent[1] if indent else "  ", "\n")
    return text + source[len(source.rstrip()):].replace("\r\n", "\n")


def repeated_keys(text: str) -> list[str]:
    """The keys that stand twice in one object: `json.loads` keeps the last one and says nothing."""
    found: list[str] = []
    json.loads(text, object_pairs_hook=lambda pairs: found.extend(key for key, times in Counter(key for key, _ in pairs).items() if times > 1))
    return found


def open_brackets(text: str) -> int:
    """How many brackets are open at the end of a piece of JSON; those inside its strings do not count."""
    bare = _STRING.sub("", text)
    return sum(bare.count(bracket) for bracket in "{[") - sum(bare.count(bracket) for bracket in "}]")


def _usual(value) -> str:
    """The literal .NET writes for a value: non-ASCII kept, and a date as `\\/Date(1)\\/`, the only slashes it escapes."""
    return _DATE.sub(r'"\\/\1\\/"', json.dumps(value, ensure_ascii=False))


def _literal(value, before) -> str:
    usual = _usual(value)
    return before if isinstance(before, str) and _usual(json.loads(before)) == usual else usual


def _shape(source: str):
    """The source with each scalar as the text of its literal: str, list or `_Members`."""
    return json.loads(_SCALAR.sub(lambda m: json.dumps(m[0]), source), object_pairs_hook=_Members)


def _write(value, shape, indent: str | None, end: str) -> str:
    """`end` is the line end with the indentation of the line `value` starts on; no `indent` puts everything on one line."""
    inner = "" if indent is None else end + indent
    if isinstance(value, dict):
        before = {json.loads(key): (key, child) for key, child in shape} if isinstance(shape, _Members) else {}
        parts = []
        for key, child in value.items():
            literal, its_shape = before.get(key, (None, None))
            parts.append(f"{_literal(key, literal)}{':' if indent is None else ': '}{_write(child, its_shape, indent, inner)}")
        brackets = "{}"
    elif isinstance(value, list):
        parts = [_write(child, its_shape, indent, inner) for child, its_shape in zip(value, _matched(value, shape))]
        brackets = "[]"
    else:
        return _literal(value, shape)
    if not parts:
        return brackets
    return brackets[0] + inner + ("," + inner).join(parts) + ("" if indent is None else end) + brackets[1]


def _matched(items: list, shape) -> list:
    """For each item the member of the source it came from, or None: equal ones in order, then the changed ones by what they still share."""
    if not isinstance(shape, list):
        return [None] * len(items)
    old, new = [_plain(member) for member in shape], [json.dumps(item) for item in items]
    source_of: dict[int, int] = {}
    for how, i, i_end, j, _ in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if how == "equal":
            source_of |= {j + step: i + step for step in range(i_end - i)}
    left, changed = set(range(len(old))) - set(source_of.values()), set(range(len(new))) - set(source_of)
    for shared, i, j in sorted((-len(_scalars(old[i]) & _scalars(new[j])), i, j) for i in left for j in changed):
        if shared and i in left and j not in source_of:
            source_of[j] = i
            left.remove(i)
    return [shape[source_of[j]] if j in source_of else None for j in range(len(new))]


def _plain(shape) -> str:
    return json.dumps(_value(shape))


def _value(shape):
    if isinstance(shape, _Members):
        return {json.loads(key): _value(child) for key, child in shape}
    return [_value(child) for child in shape] if isinstance(shape, list) else json.loads(shape)


def _scalars(text: str) -> set[str]:
    return set(_SCALAR.findall(text))
