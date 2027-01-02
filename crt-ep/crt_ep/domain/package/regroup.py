"""What a map does to the packages: what each one needs then, in which order the copies of a schema stand then, and what each one sees then.

Everything is asked of the packages as they will be, with all their edges at once: two edges that are harmless alone can close a circle. And of the parts of an item, never of the item:
an object can be in two packages then (`levels.py`).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator, Mapping, Set
from dataclasses import dataclass
from typing import NamedTuple

from crt_ep.domain.schema.identity import NodeId, Reference
from crt_ep.domain.schema.layers import Ordered, is_before
from crt_ep.shared.graphs import cyclic_components, reachable, witnesses

from .dependencies import direct, reach
from .levels import COLUMNS, LOWER, RAISED, STAYS, UPPER, Levels, Part
from .model import Package

type Edges = dict[tuple[str, str], list["Need"]]
type Places = Mapping[NodeId, tuple[Part, ...]]  # of every item that has a place, its parts


class Need(NamedTuple):
    """One part of an item cannot do without a part of another one, or of the same."""
    source: Part
    target: Part
    via: str  # the property it comes from, or the reason of a mention
    is_sure: bool


class Crossing(NamedTuple):
    """Two copies of one schema, the first one before the second today."""
    first: Part
    second: Part
    now: str


TURNED, LOST = "turned round", "no order any more"


@dataclass(frozen=True)
class Regrouped:
    """`edges`: {(a package, one it needs): why}; nothing stands there for what a descriptor or the file of the map says without an item."""
    packages: tuple[str, ...]  # all that are there then
    edges: Edges
    gains: tuple[tuple[str, str], ...]  # the edges no descriptor has today
    outside: dict[str, tuple[Reference, ...]]  # what each one gains of the packages that are not here
    drops: tuple[tuple[str, str], ...]  # what a package that stays names today, and is gone
    reach: dict[str, set[str]]
    circles: tuple[tuple[str, ...], ...]  # one for each knot, a closed way: from the last one back to the first; and each descriptor that names its own package
    upward: dict[tuple[str, str], list[Need]]
    gone_needs: tuple[tuple[str, str], ...]  # what the map wants a package to need, and takes away
    missing: tuple[Need, ...]  # of two that stay where they are: no dependency covers it, today and then


def stands(packages: Mapping[str, Package], parts: Places, gone: Set[str]) -> tuple[str, ...]:
    return tuple(sorted({part.package for each in parts.values() for part in each if part.package} | packages.keys() - gone))


def is_untouched(source: Part, target: Part, levels: Levels) -> bool:
    """Both stay where they are, and no level asks anything of the first one's package: what is so today between them is no matter of the map."""
    return source.package == source.node.package and target.package == target.node.package and source.package not in levels.number


def regrouped(packages: Mapping[str, Package], parts: Places, gone: Set[str], needs: Iterable[Need], after: Iterable[Need], levels: Levels) -> Regrouped:
    """`packages`: as they are. `parts`: of every item that has a place then. `gone`: those nothing is left of. `needs`: the sure ones. `after`: a copy and the one it stands behind today;
    taken over where that closes no circle.

    One that is not touched makes no edge: what covers it today is there still, and where nothing does, that is so today (`missing`). Only what covered it and goes has to be made up for.
    And one that the plan turns round makes its edge, and with it a circle: today its order is open, and then it would be wrong."""
    names, today, before = stands(packages, parts, gone), direct(packages), reach(packages)
    edges: Edges = {}
    wishes: Edges = {}
    untouched: list[tuple[Need, bool]] = []  # whether it is only a wish
    for some, into, is_wish in ((needs, edges, False), (after, wishes, True)):
        for need in some:
            if is_untouched(need.source, need.target, levels):
                untouched.append((need, is_wish))
            else:
                into.setdefault((need.source.package, need.target.package), []).append(need)
    asked = [(package, name) for package, wanted in levels.needs.items() if package in names for name in wanted]
    edges |= {edge: edges.get(edge, []) for edge in asked if edge[1] in names}
    heirs: dict[str, set[str]] = {package: set() for package in gone}
    for node, each in parts.items():
        if node.package in gone:
            heirs[node.package] |= {part.package for part in each}
    for package in packages.keys() - gone:
        for name in _named_then(package, today, gone, heirs if package not in levels.number else {}):
            edges.setdefault((package, name), [])
    edges = {edge: why for edge, why in edges.items() if edge[0] != edge[1] and all(edge)}
    had = [(need, is_wish) for need, is_wish in untouched if need.target.package in before[need.source.package] and need.target.package != need.source.package]
    covered = _reach_of({need.source.package for need, _ in had}, names, edges)
    for need, is_wish in had:
        if need.target.package not in covered[need.source.package]:
            (wishes if is_wish else edges).setdefault((need.source.package, need.target.package), []).append(need)
    knot = {name: number for number, group in enumerate(cyclic_components(names, [(*edge, None) for edge in (*edges, *wishes)])) for name in group}
    for (package, name), why in wishes.items():
        if package != name and knot.get(package, -1) != knot.get(name, -2):
            edges.setdefault((package, name), []).extend(why)
    will_reach, missing = _reach_of(names, names, edges), [need for need, _ in untouched if need.target.package not in {need.source.package} | before[need.source.package]]
    while turned := [need for need in missing if need.source.package in will_reach[need.target.package] - before[need.target.package] and need.target.package not in will_reach[need.source.package]]:
        for need in turned:
            edges.setdefault((need.source.package, need.target.package), []).append(need)
        will_reach = _reach_of(names, names, edges)
    edges = dict(sorted(edges.items()))
    number = levels.number
    circles = [tuple(source for source, _, _ in way) for way in witnesses(names, [(*edge, None) for edge in edges])] + [(package,) for package in names if package in today.get(package, ((), ()))[0]]
    return Regrouped(names, edges, tuple(edge for edge in edges if edge[1] not in today.get(edge[0], ((), ()))[0]), _outside(packages, parts, names, today, before, will_reach, levels),
                     tuple(sorted((package, name) for package in packages.keys() - gone for name in today[package][0] & gone)), will_reach, tuple(circles),
                     {edge: why for edge, why in edges.items() if edge[0] in number and edge[1] in number and number[edge[0]] < number[edge[1]]},
                     tuple(edge for edge in asked if edge[1] in gone and edge[1] not in names),
                     tuple(need for need in missing if need.target.package not in will_reach[need.source.package]))


def _reach_of(some: Iterable[str], names: tuple[str, ...], edges: Iterable[tuple[str, str]]) -> dict[str, set[str]]:
    drawn = [(*edge, None) for edge in edges]
    return {name: reachable(names, drawn, [name]) for name in some}


def _named_then(package: str, today: Mapping[str, tuple[set[str], list[Reference]]], gone: Set[str], heirs: Mapping[str, set[str]]) -> set[str]:
    """What a package that stays names: what is still there; and for one that is gone, where the parts of its items are (`heirs`) and all that one named."""
    found, todo, seen = set(), sorted(today[package][0]), set()
    while todo:
        name = todo.pop()
        if name not in gone:
            found.add(name)
        elif name not in seen and heirs:
            seen.add(name)
            found |= heirs[name]
            todo += today[name][0]
    return found


def _outside(packages: Mapping[str, Package], parts: Places, names: tuple[str, ...], today: Mapping[str, tuple[set[str], list[Reference]]], before: Mapping[str, set[str]],
             will_reach: Mapping[str, set[str]], levels: Levels) -> dict[str, tuple[Reference, ...]]:
    """A package has all its sources had of the packages that are not here, themselves or through others: what they supplied has no name here. What it has through one below it is not said twice."""
    def by_name(said: Iterable[Reference]) -> dict[str, Reference]:
        found: dict[str, Reference] = {}
        for one in said:
            if not (known := found.get(outside_name(one))) or not known.uid:
                found[outside_name(one)] = one
        return found

    own = {package: by_name(outside) for package, (_, outside) in today.items()}
    known = by_name(said for package in sorted(own) for said in own[package].values())  # one of them can have the UId, and another one only the name
    reached = {package: by_name(said for each in (package, *sorted(below)) for said in own[each].values()) for package, below in before.items()}
    sources: dict[str, set[str]] = {name: {name} & packages.keys() for name in names}
    for node, each in parts.items():
        for part in each:
            if part.package:
                sources[part.package].add(node.package)
    all_of = {name: by_name(said for source in sorted(sources[name]) for said in reached[source].values()) for name in names}
    for name in names:
        all_of[name] |= {need: Reference("", need) for need in levels.needs.get(name, ()) if need not in names and need not in packages and need not in all_of[name]}
    found = {}
    for name in names:
        below = [other for other in will_reach[name] if name not in will_reach[other]]
        # what a descriptor names is there for all that need its package, also in a circle
        rest = all_of[name].keys() - {*names} - {what for other in (name, *will_reach[name]) for what in own.get(other, ())} - {what for other in below for what in all_of[other]}
        if rest:
            found[name] = tuple(known.get(what, all_of[name][what]) for what in sorted(rest))
    return found


def outside_name(said: Reference) -> str:
    """Two of one name are one package: with two UIds nobody can tell them apart in the file of the map, and the plan stops."""
    return said.name or said.uid.lower()


def apart(schema: Ordered, parts: Places, before: Mapping[str, Set[str]], ground: str) -> Iterator[tuple[Part, Part]]:
    """The pairs of copies that come into two packages and have an order today, the earlier one first: only parts that can say the same thing (`_sides`). An own copy is before
    all others, and what they replace; only its upper part becomes a copy beside them. `ground`: the package of level 1. A copy that has columns and does not go there has them for all that came after it."""
    copies = [(layer, [part for part in parts.get(layer.node, ()) if part.package and (layer.base is not None or part.role == UPPER)])
              for layer in (*schema.own, *(layer for group in schema.replacing for layer in group))]
    for first, mine in copies:
        for second, others in copies:
            if first is not second and mine and others and is_before(first, second, before):
                yield from ((one, two) for one in mine for two in others if one.package != two.package and (_sides(one) & _sides(two) or COLUMNS in one.words and one.package != ground))


def _sides(part: Part) -> set[str]:
    """Which of the two things an object is the part says something of. One that says nothing known can still have something of the application, its texts for one; what is no object has one side."""
    is_lower = any(word in STAYS and word != RAISED for word in part.words)
    is_upper = not is_lower or any(word not in STAYS for word in part.words)
    return {part.role} if part.role else {side for side, is_there in ((LOWER, is_lower), (UPPER, is_upper)) if is_there}


def crossings(pairs: Iterable[tuple[Part, Part]], after: Mapping[str, Set[str]]) -> list[Crossing]:
    """Those of `apart` whose order is another one then. Two that come into one package are put together in the order of today."""
    found = []
    for first, second in pairs:
        up, down = first.package in after[second.package], second.package in after[first.package]
        if not up or down:
            found.append(Crossing(first, second, LOST if up == down else TURNED))
    return found


def goes_down(upward: Mapping[tuple[str, str], Iterable[Need]], needs: Iterable[Need], parts: Places, levels: Levels) -> dict[NodeId, str]:
    """{item: the package below it would have to go to} so that nothing of `upward` is left: what is called, and all that needs in turn and lies higher.
    `needs`: all there are, also those inside one package. The reasons of the steps of a plan are not enough: they are only those between two."""
    number, further, found = levels.number, {}, {}
    for need in needs:
        further.setdefault(need.source.node, []).append(need.target.node)
    todo = deque(sorted(((need.target.node, package) for (package, _), why in upward.items() for need in why), key=lambda one: (number[one[1]], one[1], str(one[0]))))
    while todo:
        node, package = todo.popleft()
        if number.get(parts[node][0].package, 0) > number[package] and (node not in found or number[found[node]] > number[package]):
            found[node] = package
            todo += [(target, package) for target in further.get(node, ())]
    return found
