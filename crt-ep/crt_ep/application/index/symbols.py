"""Which name means which item, over all packages of the workspace."""

from __future__ import annotations

import re
from collections.abc import Iterable

from crt_ep.application.ports.files import Snapshot, WorkspaceFiles
from crt_ep.domain.schema.identity import NodeId, logical_uid
from crt_ep.domain.schema.names import folded

TYPE_NAME_RE = re.compile(r"\b(?:class|interface|struct|enum|record)\s+(\w+)")
# UIds and Latin names, as the current tree finds them, so an object with a Cyrillic name has no users by text.
TOKEN_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Za-z_][A-Za-z0-9_]{2,}")  # GUID first: one may start with a letter


def declared_types(text: str) -> list[str]:
    """The C# types declared in `text`, sorted, as names are compared."""
    return sorted({folded(name) for name in TYPE_NAME_RE.findall(text)})


def symbols(files: WorkspaceFiles, disks: dict[str, Snapshot] | None = None) -> tuple[dict[str, str], dict[NodeId, list[str]]]:
    """({name as names are compared, or UId in lower case: item}, {plain C# file: its declared types}).
    Of two the later one wins, but a C# type never takes a name that is there; a file that cannot be read has no types.
    For a package in `disks`, only C# files present in its snapshot exist for this refresh."""
    names, types = {}, {}
    for schema in files.identities():
        names[folded(schema.name)] = schema.name
        names[schema.uid.lower()] = schema.name
        names[logical_uid(schema)] = schema.name  # a lookup points at the base UId of a replacing schema
    for script in files.scripts():
        names[folded(script)] = script
    for package, path in files.code():  # a plain C# file is referred to by the types it declares
        node = NodeId(package, "Files", path)
        if disks is not None and package in disks and node not in disks[package]:
            continue
        try:
            file = files.text(package, path)
        except OSError:
            declared = []
        else:
            declared = [] if file.refused else declared_types(file.text)
        types[node] = declared
        for type_name in declared:
            names.setdefault(type_name, path)
    return names, types


def mentioned(texts: Iterable[str], names: dict[str, str], own: str) -> list[str]:
    """The items these texts name, itself excluded, also when another item spells its name otherwise."""
    own = folded(own)
    return sorted({name for text in texts for token in set(TOKEN_RE.findall(text)) if (name := names.get(folded(token))) and folded(name) != own})
