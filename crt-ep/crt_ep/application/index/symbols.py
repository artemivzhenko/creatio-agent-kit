"""Which name means which item, over all packages of the workspace."""

from __future__ import annotations

import re
from collections.abc import Iterable

from crt_ep.application.ports.files import WorkspaceFiles
from crt_ep.domain.schema.identity import logical_uid
from crt_ep.domain.schema.names import folded

TYPE_NAME_RE = re.compile(r"\b(?:class|interface|struct|enum|record)\s+(\w+)")
# Identifiers and GUIDs: the two ways a file names another schema.
TOKEN_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Za-z_][A-Za-z0-9_]{2,}")  # GUID first: one may start with a letter


def symbols(files: WorkspaceFiles) -> dict[str, str]:
    """{name as names are compared, or UId in lower case: item}. Of two the later one wins, but a C# type never takes a name that is there."""
    names = {}
    for schema in files.identities():
        names[folded(schema.name)] = schema.name
        names[schema.uid.lower()] = schema.name
        names[logical_uid(schema)] = schema.name  # a lookup points at the base UId of a replacing schema
    for script in files.scripts():
        names[folded(script)] = script
    for package, path in files.code():  # a plain C# file is referred to by the types it declares
        try:
            text = files.text(package, path).text
        except OSError:
            continue
        for type_name in TYPE_NAME_RE.findall(text):
            names.setdefault(folded(type_name), path)
    return names


def mentioned(texts: Iterable[str], names: dict[str, str], own: str) -> list[str]:
    """The items these texts name, itself excluded, also when another item spells its name otherwise."""
    own = folded(own)
    return sorted({name for text in texts for token in TOKEN_RE.findall(text) if (name := names.get(folded(token))) and folded(name) != own})
