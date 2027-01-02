"""Who a schema is. Five questions that are easily taken for one (the plan, step 5); the fifth, semantic equality, belongs to each consumer.

physical    one item of a package on the disk                   `NodeId`
logical     the schema an artifact belongs to                    `logical_uid`
resolution  a UId or a name to one logical schema                `resolve`
search      what a person types: no case, several hits allowed   `matches`
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .names import folded

_UID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def is_uid(value) -> bool:
    return isinstance(value, str) and bool(_UID.fullmatch(value))


@dataclass(frozen=True)
class Reference:
    uid: str
    name: str


@dataclass(frozen=True)
class NodeId:
    """One item of a package on the disk. `package` is the name of its folder, which can differ from the name in its descriptor. `collection` is the
    folder that holds the item: Schemas, SqlScripts, Data or Files. `name` is that of its own folder, or the path in the package of a C# file."""
    package: str
    collection: str
    name: str


def key_of(node: NodeId) -> str:
    """The item inside its package as one text: the name column of the store, and what people read. A schema and a script of one name have the same."""
    return f"Data/{node.name}" if node.collection == "Data" else node.name


ITEM_FOLDERS = ("Schemas", "SqlScripts", "Data", "Resources")


def path_of(node: NodeId) -> str:
    """As on the disk, from the folder of packages. A file is one below its package, whatever its folder."""
    return f"{node.package}/{node.name}" if node.collection == "Files" else f"{node.package}/{node.collection}/{node.name}"


def node_at(path: str) -> NodeId | None:
    """The way back; of a path somebody wrote."""
    package, _, inside = path.partition("/")
    folder, _, name = inside.partition("/")
    if not (package and inside):
        return None
    return NodeId(package, folder, name) if folder in ITEM_FOLDERS and name and "/" not in name else NodeId(package, "Files", inside)


def node_of_file(package: str, path: str) -> NodeId:
    """What a file is that belongs to no item of the index: one of a folder of resources, which is an item for itself, or an item of its own."""
    folder, _, inside = path.partition("/")
    name, _, below = inside.partition("/")
    return NodeId(package, "Resources", name) if folder.lower() == "resources" and below else NodeId(package, "Files", path)


@dataclass(frozen=True)
class Identity:
    """What a descriptor says about who its schema is."""
    uid: str
    name: str
    manager: str | None = None
    parent: Reference | None = None
    replacing: bool | None = False  # None: it does not say it in words we know


def logical_uid(schema: Identity) -> str:
    """The UId of the base for a replacing layer that names it, the own one otherwise."""
    return (schema.parent.uid if schema.replacing and schema.parent and schema.parent.uid else schema.uid).lower()


def keys_of(schema: Identity) -> set[str]:
    """What finds it: its name as names are compared, its UId and that of its base."""
    return {folded(schema.name), schema.uid.lower(), logical_uid(schema)}


def by_key(schemas: Mapping[str, Identity]) -> dict[str, list[str]]:
    """{what finds a schema: the places of those it finds, in their order}: `matches` turned round, for many questions over all schemas."""
    found: dict[str, list[str]] = {}
    for place, schema in schemas.items():
        for key in keys_of(schema):
            found.setdefault(key, []).append(place)
    return found


def matches(schema: Identity, typed: str) -> bool:
    return folded(typed) in keys_of(schema)


def resolve(wanted: str, schemas: Iterable[Identity], manager: str | None = None) -> list[str]:
    """The logical UIds `wanted` can mean: one is the answer, several are an ambiguous name, none is a miss."""
    return sorted({logical_uid(schema) for schema in schemas if manager in (None, schema.manager) and matches(schema, wanted)})
