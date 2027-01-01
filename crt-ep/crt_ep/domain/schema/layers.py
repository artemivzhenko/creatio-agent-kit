"""The layers of a schema, and the order in which a package sees them: the own copy, then the replacing ones, a package after what it reaches.

Where the packages do not say which of two comes first, nobody here does: no name, no depth, no place in the list. What a site serves to a browser is another order.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Set
from typing import NamedTuple

from .identity import Identity, NodeId

NO_OWN = "its own copy is not here"  # it can be a stock one
SEVERAL_OWN = "several own copies"
NO_BASE = "does not say what it replaces"
NO_ORDER = "no order as a whole"
CHAIN = "replaces a copy that replaces another"
OTHER_MANAGER = "replaces a schema of another manager"
ONE_UID = "several copies with one UId"


class Layer(NamedTuple):
    """One copy of a schema in one package."""
    node: NodeId
    uid: str
    manager: str
    base: str | None  # the UId of what it replaces; None: it is an own copy; "": it does not say


type Finding = tuple[str, tuple[Layer, ...]]


class Ordered(NamedTuple):
    """`replacing`: groups, each one after all before it. A group of several has no order as a whole, though two of it can have one (`is_before`): how they stand there is no answer, and is always the same."""
    own: tuple[Layer, ...]
    replacing: tuple[tuple[Layer, ...], ...]
    findings: tuple[Finding, ...]


def layer_of(node: NodeId, schema: Identity | None) -> Layer | None:
    """None: the item says nobody, so it can be a layer of anything."""
    if not schema or not schema.manager or schema.replacing is None:
        return None
    base = (schema.parent.uid.lower() if schema.parent else "") if schema.replacing else None
    return Layer(node, schema.uid.lower(), schema.manager, base)


def by_schema(layers: Iterable[Layer]) -> dict[tuple[str, str], list[Layer]]:
    """{(manager, UId of the base): its layers}. One that does not say what it replaces is alone under its own UId."""
    found: dict[tuple[str, str], list[Layer]] = {}
    for layer in layers:
        found.setdefault(_schema_of(layer), []).append(layer)
    return found


def _schema_of(layer: Layer) -> tuple[str, str]:
    return layer.manager, layer.base or layer.uid


def _place(layer: Layer) -> tuple[str, str]:
    """For the same answer to the same layers in another order, and for nothing else."""
    return layer.node.package, layer.node.name


def is_before(one: Layer, two: Layer, reach: Mapping[str, Set[str]]) -> bool:
    """Of two layers of one schema: the own copy is before every other, and a package after what it reaches. Neither of two can be before the other, as in a circle: then nothing orders them.
    `reach`: {package: all it needs, directly or not}, closed as `domain/package` makes it; one that is not there needs nothing."""
    if one.base is None or two.base is None:
        return one.base is None and two.base is not None
    below, above = one.node.package, two.node.package
    return below in reach.get(above, ()) and above not in reach.get(below, ())


def ordered(layers: Iterable[Layer], reach: Mapping[str, Set[str]]) -> Ordered:
    """Of one schema, and only what it shows by itself: `in_order` has the rest."""
    known = sorted(layers, key=_place)
    own, replacing = tuple(layer for layer in known if layer.base is None), [layer for layer in known if layer.base is not None]
    below = {layer: sum(is_before(other, layer, reach) for other in replacing) for layer in replacing}
    groups, left = [], sorted(replacing, key=lambda layer: (below[layer], _place(layer)))
    while left:  # the one with the fewest below it, and whatever it has no order to, and so on: the group is before all that is left
        group, todo = [], [left[0]]
        left = left[1:]
        while todo:
            group.append(one := todo.pop())
            loose = [other for other in left if not is_before(one, other, reach) and not is_before(other, one, reach)]
            todo += loose
            left = [other for other in left if other not in loose]
        groups.append(tuple(sorted(group, key=lambda layer: (below[layer], _place(layer)))))
    nameless = tuple(layer for layer in replacing if not layer.base)
    found = [(NO_BASE, nameless), (NO_OWN, tuple(replacing) if not own and not nameless else ()), (SEVERAL_OWN, own if len(own) > 1 else ()), *((NO_ORDER, group) for group in groups if len(group) > 1)]
    return Ordered(own, tuple(groups), tuple((what, layers) for what, layers in found if layers))


def across(layers: Iterable[Layer]) -> tuple[Finding, ...]:
    """What only all layers of all schemas show, each with every layer it is about. A base is looked for and not followed to its own base."""
    by_uid: dict[str, list[Layer]] = {}
    for layer in sorted(layers, key=_place):
        by_uid.setdefault(layer.uid, []).append(layer)
    found: list[Finding] = []
    for same in by_uid.values():
        if len(same) > 1 and {(layer.manager, layer.base) for layer in same} != {(same[0].manager, None)}:  # several own copies of one schema: `ordered` says it
            found.append((ONE_UID, tuple(same)))
        for layer in same:
            bases = by_uid.get(layer.base or "", [])
            of_its_manager = [base for base in bases if base.manager == layer.manager]
            if of_its_manager and all(base.base is not None for base in of_its_manager):
                found.append((CHAIN, (layer, *(base for base in of_its_manager if base != layer))))
            elif bases and not of_its_manager:
                found.append((OTHER_MANAGER, (layer, *bases)))
    return tuple(found)


def in_order(layers: Iterable[Layer], reach: Mapping[str, Set[str]]) -> dict[tuple[str, str], Ordered]:
    """Every schema with its order and with all that is said of it, what goes beyond it as well: that stands in each schema it is about. The one to ask, for `ordered` sees a part."""
    known = list(layers)
    found = {schema: ordered(group, reach) for schema, group in by_schema(known).items()}
    for what, about in across(known):
        for schema in dict.fromkeys(map(_schema_of, about)):
            found[schema] = found[schema]._replace(findings=(*found[schema].findings, (what, about)))
    return found
