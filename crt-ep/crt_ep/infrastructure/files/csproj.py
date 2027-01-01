"""What the project file of a package refers to."""

from __future__ import annotations

from xml.etree import ElementTree

REFERENCES = frozenset({"PackageReference", "ProjectReference", "Reference"})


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
