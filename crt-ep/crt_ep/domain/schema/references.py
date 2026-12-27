"""What one schema says about another: the edges of the dependency graph."""

from __future__ import annotations

from dataclasses import dataclass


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

    def line(self) -> str:
        text = f"{self.to_kind} {self.to_name}  {self.via}"
        if self.detail:
            text += ": " + ", ".join(self.detail)
        return text + ("" if self.ref == "uid" else f"  [{self.ref}]")
