"""Who a schema is. Five questions that are easily taken for one (the plan, step 5); the fifth, semantic equality, belongs to each consumer.

physical    one item of a package on the disk                   `NodeId`
logical     the schema an artifact belongs to                    `logical_uid`
resolution  a UId or a name to one logical schema                `resolve`
search      what a person types: no case, several hits allowed   `matches`
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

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
    """The item inside its package as one text, for the store and for people. An object and a script of one name share it (S72-T02)."""
    return f"Data/{node.name}" if node.collection == "Data" else node.name


def node_of(package: str, key: str, files: Iterable[str]) -> NodeId:
    """The way back from `key_of`. The key does not say the collection of a schema or a script; any file of the item does, but its resources, which lie
    elsewhere."""
    collection = next((top for file in files if (top := file.partition("/")[0]) != "Resources"), "")
    return NodeId(package, collection, key.removeprefix("Data/") if collection == "Data" else key)


def as_on_disk[Value](stored: dict[NodeId, Value], disk: Iterable[NodeId]) -> dict[NodeId, Value]:
    """What the store holds, under the items of the disk: where a script takes the place of an object of its name, or gives it back, the store still
    knows one item under one key (S72-T02)."""
    here = {key_of(node): node for node in disk}
    return {here.get(key_of(node), node): value for node, value in stored.items()}


@dataclass(frozen=True)
class Identity:
    """What a descriptor says about who its schema is."""
    uid: str
    name: str
    manager: str | None = None
    parent: Reference | None = None
    replacing: bool = False


def logical_uid(schema: Identity) -> str:
    """The UId of the base for a replacing layer that names it, the own one otherwise."""
    return (schema.parent.uid if schema.replacing and schema.parent and schema.parent.uid else schema.uid).lower()


def matches(schema: Identity, typed: str) -> bool:
    return typed.lower() in (schema.name.lower(), schema.uid.lower(), logical_uid(schema))


def resolve(wanted: str, schemas: Iterable[Identity], manager: str | None = None) -> list[str]:
    """The logical UIds `wanted` can mean: one is the answer, several are an ambiguous name, none is a miss."""
    return sorted({logical_uid(schema) for schema in schemas if manager in (None, schema.manager) and matches(schema, wanted)})


def with_descendants(names: frozenset[str], schemas: Iterable[Identity]) -> frozenset[str]:
    """`names` (lower case) and every object that inherits from one of them, at any depth. A parent is found by UId, because it may be renamed,
    or by name, because it may be gone."""
    objects = [schema for schema in schemas if schema.manager == "EntitySchemaManager"]
    found, size = set(names), -1
    while size != len(found):
        size = len(found)
        uids = {uid for schema in objects if schema.name.lower() in found for uid in (schema.uid.lower(), logical_uid(schema))}
        found |= {schema.name.lower() for schema in objects if schema.parent and (schema.parent.uid.lower() in uids or schema.parent.name.lower() in found)}
    return frozenset(found)
