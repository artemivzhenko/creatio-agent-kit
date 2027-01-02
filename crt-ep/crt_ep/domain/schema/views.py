"""From where a schema is looked at: the whole, and every package that is there before and then. Two packages that see the same copies are one view."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence, Set
from typing import NamedTuple

from .layers import Layer, Ordered, ordered

type SchemaKey = tuple[str, str]  # the manager, and the UId of the schema that is replaced, or its own


class Side(NamedTuple):
    """A workspace at one moment."""
    layers: Mapping[SchemaKey, Sequence[Layer]]
    parents: Mapping[SchemaKey, SchemaKey]  # of a schema whose own copy names one that is here
    reach: Mapping[str, Set[str]]  # of every package


class View(NamedTuple):
    packages: tuple[str, ...]  # none: the whole
    before: tuple[Ordered, ...]  # the parents first: what changes there changes the schema as well
    after: tuple[Ordered, ...]


def views(schema: SchemaKey, before: Side, after: Side) -> Iterator[View]:
    """The whole comes first. A package that sees nothing of it on either side has no view."""
    ways = [(side, tuple(_line_of(schema, side))) for side in (before, after)]
    yield View((), *(tuple(ordered(side.layers[one], side.reach) for one in way if side.layers.get(one)) if side.layers.get(schema) else () for side, way in ways))
    seen: dict[tuple, list[str]] = {}
    for package in sorted(before.reach.keys() & after.reach.keys()):
        pair = [tuple(tuple(layer for layer in side.layers.get(one, ()) if layer.node.package == package or layer.node.package in side.reach[package]) for one in way) for side, way in ways]
        pair = tuple(found if found[-1] else () for found in pair)  # who sees only a parent sees nothing of the schema
        if any(pair):
            seen.setdefault(pair, []).append(package)
    for pair, packages in seen.items():
        yield View(tuple(packages), *(tuple(ordered(layers, side.reach) for layers in found if layers) for found, (side, _) in zip(pair, ways)))


def _line_of(schema: SchemaKey, side: Side) -> Iterator[SchemaKey]:
    way = [schema]
    while (parent := side.parents.get(way[-1])) and parent not in way:
        way.append(parent)
    return reversed(way)
