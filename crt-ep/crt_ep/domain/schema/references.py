"""What one schema says about another: the edges of the dependency graph, and why a text refers to an item."""

from __future__ import annotations

from dataclasses import dataclass

REASONS = ("uid", "metadata", "type", "literal", "text")
CONFIRMED = frozenset({"uid", "metadata", "type"})
# Edge `via` values that do not confirm a `metadata` reference: a bare string naming an object is a guess, and `uncovered` marks a computed name.
UNCONFIRMED_EDGE_VIAS = frozenset({"string", "uncovered"})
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
