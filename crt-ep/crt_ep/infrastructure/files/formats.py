"""What the files of a schema are made of: how each kind of text becomes a part of the model, and text again.

`render(value, source)` gets the text the part came from and takes its layout and its spelling from it. `content` is there for the formats
whose model does not hold all a file can say: all the text says, without its layout; for JSON the keys that stand
twice, the one thing its tree loses. A part whose own text comes back with another content would lose something when it is written.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import NamedTuple
from xml.sax.saxutils import escape

from crt_ep.domain.schema.captions import Culture
from crt_ep.domain.schema.diff import SchemaDiff
from crt_ep.shared.json_text import render_json, repeated_keys


class Format(NamedTuple):
    parse: Callable[[str], object]
    render: Callable[..., str]
    content: Callable[[str], object] | None = None


# ---------- the diff of a replacing layer ----------

def _parse_diff(text: str) -> SchemaDiff:
    diff = SchemaDiff(text)
    if text.strip() and not diff.lines:
        raise ValueError("neither JSON nor the lines of a diff")
    return diff


def _render_diff(diff: SchemaDiff, source: str = "") -> str:
    return diff.render() + source[len(source.rstrip()):].replace("\r\n", "\n")


def _diff_content(text: str) -> list[str]:
    """Its lines in any order: an order line inside an open value moves behind it, and nothing is lost by that."""
    return sorted(line for line in text.splitlines() if line.strip())


# ---------- resource.<culture>.xml ----------

_DECLARATION = '<?xml version="1.0" encoding="utf-8"?>'
_DECLARATION_RE = re.compile(r"\s*(<\?xml\s[^>]*\?>)")
_INSIDE_RE = re.compile(r"<Resources\b[^>]*>(.*)</Resources\s*>", re.S)
_STRINGS_RE = re.compile(r"""<Group\s+Type\s*=\s*["']String["']\s*(?:/>|>.*?</Group\s*>)""", re.S)
# the platform's XmlWriter: quotes as &quot;, line breaks and tabs inside a value as character references
_ESCAPES = {'"': "&quot;", "\n": "&#xA;", "\r": "&#xD;", "\t": "&#x9;"}


def _parse_captions(text: str) -> Culture:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"not XML: {error}") from None
    culture = Culture(root.get("Culture", ""))
    for item in root.iterfind("Group[@Type='String']/Items/Item"):
        attributes = dict(item.attrib)
        key, value = attributes.pop("Name", None), attributes.pop("Value", None)
        if key is not None and value is not None:
            culture.values[key] = value
            if attributes:
                culture.attributes[key] = attributes
    inside = _INSIDE_RE.search(text)
    culture.rest = _STRINGS_RE.sub("", inside[1], count=1).strip().replace("\r\n", "\n") if inside else ""
    return culture


def _render_captions(culture: Culture, source: str = "") -> str:
    """The keys in the file's own order (the platform sorts with .NET rules, not ordinal ones); a new key goes before the first one that
    sorts after it."""
    keys = [key for key in _parse_captions(source).values if key in culture.values] if source else []
    known = set(keys)
    for key in sorted(key for key in culture.values if key not in known):
        keys.insert(next((i for i, other in enumerate(keys) if other > key), len(keys)), key)
    declared = _DECLARATION_RE.match(source)
    lines = [declared[1]] if declared else [] if source else [_DECLARATION]
    lines += [f"<Resources{_attribute('Culture', culture.name)}>", '\t<Group Type="String">', "\t\t<Items>"]
    for key in keys:
        attributes = "".join(_attribute(name, value) for name, value in culture.attributes.get(key, {}).items())
        lines.append(f"\t\t\t<Item{_attribute('Name', key)}{attributes}{_attribute('Value', culture.values[key])} />")
    lines += ["\t\t</Items>", "\t</Group>", *(["\t" + culture.rest] if culture.rest else []), "</Resources>"]
    return "\n".join(lines) + source[len(source.rstrip()):].replace("\r\n", "\n")


def _attribute(name: str, value: str) -> str:
    return f' {name}="{escape(value, _ESCAPES)}"'


class _Events:
    """All an XML text says, comments included, without its spacing, the order of attributes and the containers of strings while they are empty."""

    EMPTY = (("start", "Items", []), ("start", "Group", [("Type", "String")]))

    def __init__(self):
        self.found: list[tuple] = []

    def start(self, tag, attributes):
        self.found.append(("start", tag, sorted(attributes.items())))

    def end(self, tag):
        if self.found[-1] in self.EMPTY:
            self.found.pop()
        else:
            self.found.append(("end", tag))

    def data(self, text):
        if text.strip():
            self.found.append(("text", text.strip()))

    def comment(self, text):
        self.found.append(("comment", text))

    def pi(self, target, text=None):
        self.found.append(("instruction", target, text))

    def doctype(self, *parts):
        self.found.append(("doctype", *parts))

    def close(self):
        return self.found


def _captions_content(text: str) -> list[tuple]:
    try:
        return ET.fromstring(text, ET.XMLParser(target=_Events()))
    except ET.ParseError as error:
        raise ValueError(f"not XML: {error}") from None


JSON = Format(json.loads, render_json, repeated_keys)
DIFF = Format(_parse_diff, _render_diff, _diff_content)
CAPTIONS = Format(_parse_captions, _render_captions, _captions_content)
TEXT = Format(lambda text: text, lambda text, source="": text)
