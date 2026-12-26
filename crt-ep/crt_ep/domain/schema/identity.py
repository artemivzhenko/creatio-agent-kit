"""Who a schema is. Five questions that are easily taken for one (the plan, step 5); the fifth, semantic equality, belongs to each consumer.

physical    one artifact: a package and a schema folder          `Artifact`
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
class Artifact:
    """One copy of a schema on disk. `package` is the name of the package, not the package."""
    package: str
    name: str


@dataclass(frozen=True)
class Identity:
    """What a descriptor says about who its schema is."""
    uid: str
    name: str
    manager: str | None = None
    parent: Reference | None = None
    replacing: bool = False


def logical_uid(schema: Identity) -> str:
    """The UId of the base for a replacing layer, the own one otherwise."""
    return (schema.parent.uid if schema.replacing and schema.parent else schema.uid).lower()


def matches(schema: Identity, typed: str) -> bool:
    return typed.lower() in (schema.name.lower(), schema.uid.lower(), logical_uid(schema))


def resolve(wanted: str, schemas: Iterable[Identity], manager: str | None = None) -> list[str]:
    """The logical UIds `wanted` can mean: one is the answer, several are an ambiguous name, none is a miss."""
    return sorted({logical_uid(schema) for schema in schemas if manager in (None, schema.manager) and matches(schema, wanted)})
