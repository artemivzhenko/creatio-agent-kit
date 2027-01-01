"""What each item of a workspace refers to, and who of the workspace can be meant. Where they go is not asked here."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import NamedTuple

from crt_ep.application.ports.store import Inventory, ItemFact
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.names import folded
from crt_ep.domain.schema.references import UNCONFIRMED_EDGE_VIAS, is_confirmed

LOOKUP, PARENT, DEFAULT = "lookup", "parent", "default"


class Reference(NamedTuple):
    """By one property, or one mention. Two properties that name the same item are two: they can belong to two parts of an object."""
    source: NodeId
    suppliers: tuple[NodeId, ...]  # one is the answer; several: one of them, and nothing says which
    via: str
    is_sure: bool


class References(NamedTuple):
    found: tuple[Reference, ...]
    not_here: tuple[tuple[NodeId, str], ...]  # an item and a name nobody here has: it is supplied from outside, or was broken before
    computed: tuple[NodeId, ...]  # items that make a name while they run
    unknown_defaults: tuple[Reference, ...]  # a record as the default of a column whose object is not said where it is changed: these bring it, if it is theirs


def _order(node: NodeId) -> tuple[str, str, str]:
    return node.package, node.collection, node.name


def _name(item: ItemFact) -> str:
    """What a text says when it means the item, as names are compared."""
    return folded(item.name if item.node.collection == "Schemas" and item.name else item.node.name)


class _Suppliers:
    """Own copies, scripts and C# files. A copy that replaces another one is none, but for who names its own UId: its name stands for the one it replaces. A binding supplies nothing."""

    def __init__(self, items: Iterable[ItemFact]):
        self.by_uid: dict[str, list[ItemFact]] = {}
        self.by_name: dict[str, list[ItemFact]] = {}
        replacing = []
        for item in items:
            if item.node.collection == "Data":
                continue
            if item.uid:
                self.by_uid.setdefault(item.uid, []).append(item)
            if item.layer and item.layer.base is not None:
                replacing.append(item)
            else:
                self.by_name.setdefault(_name(item), []).append(item)
        for item in replacing:
            named = self.by_name.setdefault(_name(item), [])
            named += [own for own in self.by_uid.get(item.layer.base, []) if own.layer and own.layer.base is None and own not in named]

    def of(self, uid: str | None, name: str, kind: str = "") -> list[NodeId]:
        found = self.by_uid.get(uid.lower(), []) if uid else self.by_name.get(folded(name), [])
        return [item.node for item in [one for one in found if one.kind == kind] or found]


def references(found: Inventory) -> References:
    suppliers, said, not_here, computed = _Suppliers(found.items), set(), set(), set()
    known: dict[NodeId, set[NodeId]] = {}  # what the sure edges of an item name: a mention of nothing else says nothing new

    def note(source: NodeId, named: list[NodeId], name: str, via: str, is_sure: bool) -> None:
        others = tuple(sorted((node for node in named if node != source), key=_order))
        if others:
            said.add(Reference(source, others, via, is_sure))
        elif is_sure and not named:
            not_here.add((source, name))

    for node, _, edge in found.edges:
        if edge.via == "uncovered":
            computed.add(node)
            continue
        named, is_sure = suppliers.of(edge.to_uid, edge.to_name, edge.to_kind), edge.ref != "text" and edge.via not in UNCONFIRMED_EDGE_VIAS
        note(node, named, edge.to_name, f"{edge.via} {' '.join(edge.detail)}" if edge.via == LOOKUP else edge.via, is_sure)  # the column it is
        if is_sure:
            known.setdefault(node, set()).update(named)
    said_by_edge = {(node, f"{LOOKUP} {column}") for node, _, edge in found.edges if edge.via == LOOKUP for column in edge.detail}
    for item in found.items:  # a change of what a column looks up is no edge where its name is not said
        for column, uid in item.lookups:
            named, via = suppliers.of(uid, ""), f"{LOOKUP} {column}"
            if (item.node, via) not in said_by_edge:
                note(item.node, named, uid, via, True)
                known.setdefault(item.node, set()).update(named)
    for node, name, reason in found.mentions:
        named = suppliers.of(None, name)
        if not named or not known.get(node, set()).issuperset(named):
            note(node, named, name, reason, is_confirmed(reason))
    unknown = _defaults(found, note)
    return References(tuple(sorted(said, key=_by_place)), tuple(sorted(not_here, key=lambda one: (_order(one[0]), one[1]))), tuple(sorted(computed, key=_order)), tuple(sorted(unknown, key=_by_place)))


def _by_place(one: Reference) -> tuple:
    return _order(one.source), [*map(_order, one.suppliers)], one.via, one.is_sure


def _defaults(found: Inventory, note: Callable[[NodeId, list[NodeId], str, str, bool], None]) -> list[Reference]:
    """A record is one of an object: another object can have a record of the same UId, and its rows are no help."""
    brings: dict[str, list[tuple[str, NodeId]]] = {}
    of = {edge.node: (edge.edge.to_uid or "").lower() for edge in found.edges if edge.edge.via == "binds"}  # the object of each binding
    for item in found.items:
        for record in item.records:
            brings.setdefault(record, []).append((of.get(item.node, ""), item.node))
    unknown = []
    for item in found.items:
        for uid, record in item.defaults:
            rows = brings.get(record, [])
            if uid:
                sure, open_ = [node for bound, node in rows if bound == uid], [node for bound, node in rows if not bound]
                if sure or not open_:
                    note(item.node, sure, f"record {record}", DEFAULT, True)
                    continue
                rows = [("", node) for node in open_]
            if rows:
                unknown.append(Reference(item.node, tuple(sorted((node for _, node in rows), key=_order)), DEFAULT, True))
            else:
                note(item.node, [], f"record {record}", DEFAULT, True)
    return unknown
