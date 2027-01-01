"""A schema: the four parts every kind has. It knows the keys of a schema's descriptor and the root of `metadata.json`; what only the descriptor of a
package or of a SQL script has is in the `model.py` of that folder.

The trees are the truth and keep every key, known or not. Reading goes through the properties; a change is a function.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from .captions import Captions, set_text
from .diff import Applied, SchemaDiff, apply_op
from .identity import Identity, Reference

MODIFIED_ON = "ModifiedOnUtc"  # the one key a save writes by itself
REQUIRED = ("UId", "Name")  # what every descriptor says, of a schema, a script or a package; a reader refuses one that does not


def identity_of(descriptor: dict) -> Identity:
    """KeyError or ValueError for one that does not say what `REQUIRED` names."""
    if not all(isinstance(descriptor[key], str) and descriptor[key] for key in REQUIRED):
        raise ValueError(f"no text in one of {', '.join(REQUIRED)}")
    said = descriptor.get("Parent") or {}
    parent = Reference(*(value if isinstance(value, str) else "" for value in (said.get("UId"), said.get("Name"))))
    manager, extends = descriptor.get("ManagerName"), descriptor.get("ExtendParent")
    return Identity(descriptor["UId"], descriptor["Name"], manager if isinstance(manager, str) else None, parent if parent.uid or parent.name else None,
                    extends if isinstance(extends, bool) else False if extends is None else None)


@dataclass
class Schema:
    name: str
    descriptor: dict
    metadata: dict | SchemaDiff  # the whole tree, or the lines a layer adds to its parent
    captions: Captions = field(default_factory=Captions)
    properties: dict | None = None

    @property
    def identity(self) -> Identity:
        return identity_of(self.descriptor)

    @property
    def uid(self) -> str:
        return self.identity.uid

    @property
    def manager(self) -> str | None:
        return self.identity.manager

    @property
    def parent(self) -> Reference | None:
        return self.identity.parent

    @property
    def replacing(self) -> bool | None:
        return self.identity.replacing

    @property
    def caption(self) -> str:
        return self.descriptor.get("Caption", "")


def set_caption(schema: Schema, text: str, cultures: list[str] | None = None) -> None:
    """In the given cultures, or in every one. The descriptor carries the en-US caption as well."""
    set_text(schema.captions, "Caption", text, cultures)
    if "Caption" in schema.descriptor and (cultures is None or "en-US" in cultures):
        schema.descriptor["Caption"] = text


def effective(schema: Schema, parent: dict | None = None) -> Applied:
    """The metadata as the platform sees it: the own tree, or the parent's with the lines of this layer applied. A copy: changes go
    through `set_value`."""
    if isinstance(schema.metadata, SchemaDiff):
        return schema.metadata.apply(parent or {})
    return Applied(copy.deepcopy(_tree(schema)), [])


def set_value(schema: Schema, parent: dict | None, path: str, value) -> None:
    """Make the effective value at `path` equal `value`: in the own tree, or as a line of the diff against `parent`."""
    if isinstance(schema.metadata, SchemaDiff):
        schema.metadata.set(parent or {}, path, value)
    else:
        apply_op(_tree(schema), "=", path, value)


def _tree(schema: Schema) -> dict:
    return schema.metadata["MetaData"]["Schema"]
