"""What one schema says about another: the edges of the dependency graph, and why a text refers to an item."""

from __future__ import annotations

import re
from dataclasses import dataclass

REASONS = ("uid", "metadata", "type", "literal", "text")
CONFIRMED = frozenset({"uid", "metadata", "type"})
# Edge `via` values that do not confirm a `metadata` reference: a bare string naming an object is a guess, and `uncovered` marks a computed name.
UNCONFIRMED_EDGE_VIAS = frozenset({"string", "uncovered"})
# What a text may name an item by. UIds and Latin names, as the current tree finds them, so an object with a Cyrillic name has no users by text. The UId first: it may
# start with a letter. A longer run of hex digits is none, but a digit behind a backslash is an escape (`\0`, `\b`) and no part of the run: the last
# branch takes one that is a letter, which is no name of anything. What stands before a UId is asked last, so only of what is one otherwise.
_UID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?![0-9a-fA-F])"
TOKEN_RE = re.compile(rf"{_UID}(?<!(?<!\\)[0-9a-fA-F].{{36}})|[A-Za-z_][A-Za-z0-9_]{{2,}}|\\[a-fA-F](?={_UID})")
_RANK = {reason: rank for rank, reason in enumerate(REASONS)}


@dataclass(frozen=True)
class SchemaEdge:
    """`via` is the relation in one word (`parent`, `lookup`, `signal`, `binds` ...). `ref` is how sure it is: `uid` when the metadata stores the UId,
    `name` when the place names the object, `text` for a word in code. `detail` lists the columns or elements involved."""
    to_kind: str
    to_name: str
    to_uid: str | None
    via: str
    ref: str = "uid"
    detail: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        d = {"kind": self.to_kind, "name": self.to_name, "via": self.via, "ref": self.ref}
        if self.to_uid:
            d["uid"] = self.to_uid
        if self.detail:
            d["detail"] = list(self.detail)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> SchemaEdge:
        return cls(d["kind"], d["name"], d.get("uid"), d["via"], d.get("ref", "uid"), tuple(d.get("detail", ())))


def is_confirmed(reason: str) -> bool:
    """Whether a reference reason is confirmed (`uid`, `metadata`, `type`) rather than uncertain (`literal`, `text`)."""
    return reason in CONFIRMED


def surest(first: str, second: str) -> str:
    """The surer of two reasons."""
    return first if _RANK[first] <= _RANK[second] else second
