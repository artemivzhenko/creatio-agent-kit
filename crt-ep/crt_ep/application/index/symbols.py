"""Which name means which item, over all packages of the workspace."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from crt_ep.domain.schema.identity import Identity, NodeId, logical_uid
from crt_ep.domain.schema.names import folded

from .inputs import Reading

TYPE_NAME_RE = re.compile(r"\b(?:class|interface|struct|enum|record)\s+(\w+)")
# UIds and Latin names, as the current tree finds them, so an object with a Cyrillic name has no users by text.
TOKEN_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Za-z_][A-Za-z0-9_]{2,}")  # GUID first: one may start with a letter


def declared_types(text: str) -> list[str]:
    """The C# types declared in `text`, sorted, as names are compared."""
    return sorted({folded(name) for name in TYPE_NAME_RE.findall(text)})


def symbols(reading: Reading, schemas: Mapping[str, Identity]) -> tuple[dict[str, str], dict[NodeId, list[str]]]:
    """({name as names are compared, or UId in lower case: item}, {plain C# file: its declared types}). Only what the look has is there.
    Of two the later one wins, but a C# type never takes a name that is there; a file that cannot be read has no types."""
    names, types = {}, {}
    for schema in schemas.values():
        names[folded(schema.name)] = schema.name
        names[schema.uid.lower()] = schema.name
        names[logical_uid(schema)] = schema.name  # a lookup points at the base UId of a replacing schema
    nodes = [node for folder in reading.look.folders for node in reading.look.snapshot(folder)]
    names |= {folded(node.name): node.name for node in nodes if node.collection == "SqlScripts"}
    for node in nodes:
        if node.collection == "Files":  # a plain C# file is referred to by the types it declares
            try:
                file = reading.text(node.package, node.name)
            except OSError:
                types[node] = []
            else:
                types[node] = [] if file.refused else declared_types(file.text)
            for type_name in types[node]:
                names.setdefault(type_name, node.name)
    return names, types


def mentioned(texts: Iterable[str], names: dict[str, str], own: str) -> list[str]:
    """The items these texts name, itself excluded, also when another item spells its name otherwise."""
    own = folded(own)
    return sorted({name for text in texts for token in set(TOKEN_RE.findall(text)) if (name := names.get(folded(token))) and folded(name) != own})
