"""What the project file of a package refers to."""

from __future__ import annotations

from urllib.parse import unquote
from xml.etree import ElementTree

REFERENCES = frozenset({"PackageReference", "ProjectReference", "Reference"})


def inputs_of(text: str) -> tuple[str, ...] | None:
    """The files it names, `%20` read as a build reads it: what a build takes, and so nothing a build makes. None: it is no XML, so nobody knows."""
    try:
        root = ElementTree.fromstring(text.lstrip("\ufeff"))
    except ElementTree.ParseError:
        return None
    named = [said for element in root.iter() for said in (element.get("Include"), element.get("Update"), element.get("HintPath"), element.text if element.tag.rpartition("}")[2] == "HintPath" else None) if said]
    return tuple(unquote(name.strip()) for said in named for name in said.split(";") if name.strip())


def references_of(text: str) -> list[tuple[str, str]] | None:
    """[(what it names, where it is found or "")]. None: it is no XML, so nobody knows."""
    try:
        root = ElementTree.fromstring(text.lstrip("\ufeff"))
    except ElementTree.ParseError:
        return None
    found = []
    for element in root.iter():
        if element.tag.rpartition("}")[2] in REFERENCES:  # an older project has a namespace
            named = element.get("Include") or element.get("Update") or ""
            where = next((one.text or "" for one in element if one.tag.rpartition("}")[2] == "HintPath"), element.get("HintPath", ""))
            found += [(name.strip(), where) for name in named.split(";") if name.strip()]
    return found
