"""What a map makes of a workspace: steps, and what stands against them. A value: it is made of values, says everything a page shows, and writes nothing.

Every item and every file that leaves its package has a step. One that has none stays, and a finding says why when it should not.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from crt_ep.application.ports.files import Look
from crt_ep.application.ports.store import ALL, REFERENCES, Inventory
from crt_ep.domain.object.traits import UNCLEAR
from crt_ep.domain.package.dependencies import direct, reach
from crt_ep.domain.package.files import APPLICATION, OWN, sort_of, unusual
from crt_ep.domain.package.levels import GAINS, LAYER, LOWER, NO_SITE, OUTSIDE, PAGE_BINDING, PAGE_OBJECTS, TOGETHER, UPPER, WHOLE, Levels, Part, Thing, node_at, parts_of, path_of
from crt_ep.domain.package.regroup import Need, Parts, Regrouped, apart, crossings, outside_name, regrouped
from crt_ep.domain.process.traits import OPENS_PAGE
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.layers import NO_ORDER, NO_OWN, Layer, Ordered, in_order, is_before
from crt_ep.domain.schema.names import folded
from crt_ep.shared.text import digest

from .references import DEFAULT, LOOKUP, PARENT, References, references

BASE, PART, ORDER = "base", "part", "order"  # a copy needs the one it replaces; the upper part of an object the lower one; one that came after another has to come after it
STOPS, DECIDE, WAITS, KNOW = WEIGHTS = ("stops", "decide", "waits", "know")
NEVER_ONE = frozenset({"process", "dcm", "user-task", "source", "service"})  # two copies of one are no matter for a tool
PAGES = frozenset({"page", "classic", "mobile"})
type Files = Mapping[str, Sequence[str]]  # package -> its files that belong to no item, from its folder
type Projects = Mapping[tuple[str, str], Sequence[tuple[str, str]] | None]  # (package, path) -> what the project names, and where that is found; None: it cannot be read


class Move(NamedTuple):
    """The item itself; what of it goes elsewhere is a `Split`."""
    item: NodeId
    to: str


class Fold(NamedTuple):
    """Several parts of one schema come into one package: they have to become one, in their order. `pairs`: None when every two of them have one. Else those that do, the earlier one first, and it can
    be that none does: whoever gives an order has to keep them."""
    kind: str
    to: str
    parts: tuple[Part, ...]
    pairs: tuple[tuple[NodeId, NodeId], ...] | None


class Split(NamedTuple):
    """An object is what the database holds, and above it what the application makes of it. What a copy says that belongs to the other one goes there."""
    part: Part
    is_down: bool
    is_new: bool  # nothing of the object is in that package then but what is split off: a copy has to be made


class Gain(NamedTuple):
    package: str
    needs: str
    is_here: bool
    uid: str  # of a package that is not here
    because: tuple[Need, ...]  # none: a descriptor or the file of the map says it, or its sources had it


class Drop(NamedTuple):
    """A package that stays no longer names one that is gone."""
    package: str
    named: str


class Remove(NamedTuple):
    package: str
    files: tuple[str, ...]  # those that go with it: none is an item, none is written by hand


type Step = Move | Fold | Split | Gain | Drop | Remove


class Finding(NamedTuple):
    what: str
    weight: str
    about: tuple[str, ...]  # paths, or names of packages
    needs: tuple[Need, ...] = ()


@dataclass(frozen=True)
class Plan:
    levels: Levels
    parts: Parts  # of every item that has a place then, also of those that stay
    packages: tuple[str, ...]  # that are there then
    steps: tuple[Step, ...]
    findings: tuple[Finding, ...]

    @property
    def digest(self) -> str:
        """Of all that is done and said. Not of the disk: a file that changes none of this changes nothing here."""
        levels = self.levels
        return digest(_plain([levels.number, levels.rules, levels.needs, levels.packages, levels.items, levels.said, self.parts, self.packages, self.steps, self.findings]))


def _plain(said):
    if isinstance(said, NodeId):
        return path_of(said)
    if isinstance(said, Mapping):
        return sorted([_plain(key), _plain(value)] for key, value in said.items())
    if isinstance(said, tuple | list):
        return [type(said).__name__, *map(_plain, said)]
    return said


def loose_files(look: Look, packages: Iterable[str]) -> dict[str, tuple[str, ...]]:
    found = {}
    for package in packages:
        owned = {path for files in look.snapshot(package).values() for path in files}
        found[package] = tuple(sorted(path for path in look.listed(look.path(package), "**/*") if path not in owned and isinstance(look.stamp(look.path(package, path)), list)))
    return found


def things_of(found: Inventory, files: Files) -> dict[NodeId, Thing]:
    """The items of the index, each folder of resources that belongs to no schema of its package, and every other file."""
    binds = {edge.node: edge.edge.to_name for edge in found.edges if edge.edge.via == "binds"}
    things = {}
    for item in found.items:
        traits = {*item.traits}
        if item.layer and item.layer.base is not None:
            traits.add(LAYER)
        if binds.get(item.node) in PAGE_OBJECTS:
            traits.add(PAGE_BINDING)
        things[item.node] = Thing(item.node, item.kind, item.name or item.node.name, frozenset(traits))
    for package, paths in files.items():
        for path in paths:
            node = _node_of(package, path)
            things[node] = Thing(node, "resources" if node.collection == "Resources" else "file" if sort_of(path) == OWN else "", node.name, frozenset())
    return things


def _node_of(package: str, path: str) -> NodeId:
    """Of a file that belongs to no item of the index."""
    folder, _, inside = path.partition("/")
    name, _, below = inside.partition("/")
    return NodeId(package, "Resources", name) if folder.lower() == "resources" and below else NodeId(package, "Files", path)


def name_of(part: Part) -> str:
    return path_of(part.node) + (f": {part.role}" if part.role else "")


def plan(found: Inventory, files: Files, levels: Levels, projects: Projects) -> Plan:
    return _Making(found, files, levels, projects).plan()


class _Making:
    def __init__(self, found: Inventory, files: Files, levels: Levels, projects: Projects):
        self.found, self.files, self.levels, self.projects = found, files, levels, projects
        self.packages = dict(sorted(found.packages.items()))
        self.things, self.findings, self.steps = things_of(found, files), [], []
        self.held: set[str] = set()  # packages that are there then only because something in them has no place yet: what they see is no matter
        self.facts = {item.node: item for item in found.items}
        self.parts = self._placed()
        self.gone = self._emptied()

    def say(self, what: str, weight: str, about: Iterable[NodeId | Part | str], needs: Iterable[Need] = ()) -> None:
        names = (path_of(one) if isinstance(one, NodeId) else name_of(one) if isinstance(one, Part) else one for one in about)
        self.findings.append(Finding(what, weight, tuple(names), tuple(sorted(needs, key=_by_place))))

    def plan(self) -> Plan:
        for package in self.found.withheld:
            self.say("withheld", STOPS, [package])
        try:
            before = reach(self.packages)
        except ValueError as error:  # two packages with one UId, or a name that several have: nobody can say who needs whom
            self.say("no-graph", STOPS, [str(error)])
            return self._done(tuple(sorted({part.package for each in self.parts.values() for part in each if part.package} | self.packages.keys())))
        schemas = in_order((item.layer for item in self.found.items if item.layer), before)
        said = references(self.found)
        pairs = [pair for schema in schemas.values() for pair in apart(schema, self.parts, before, self.levels.ground)]
        needs = self._needs(said, schemas)
        then = regrouped(self.packages, self.parts, self.gone, [need for need in needs if need.is_sure], [Need(second, first, ORDER, True) for first, second in pairs], self.levels)
        self._notes(said, needs, then)
        self._land(schemas, before)
        self._schemas(schemas)
        for one in crossings(pairs, then.reach):
            self.say("order", STOPS, [one.first, one.second, one.now])
        self._packages(then)
        self._projects()
        self._seen(before, then)
        self._lines(then, bool(schemas))
        return self._done(then.packages)

    def _done(self, packages: tuple[str, ...]) -> Plan:
        order = [Move, Fold, Split, Gain, Drop, Remove]
        return Plan(self.levels, self.parts, packages, tuple(sorted(self.steps, key=lambda step: (order.index(type(step)), str(_plain(step))))),
                    tuple(sorted(self.findings, key=lambda one: (WEIGHTS.index(one.weight), one.what, one.about, str(_plain(one.needs))))))

    # ---------- where everything goes ----------

    def _placed(self) -> dict[NodeId, tuple[Part, ...]]:
        found = {}
        for node, thing in self.things.items():
            if self._is_of_the_package(node):
                continue
            by_hand = node in self.levels.items or node.package in self.levels.packages
            parts, what = parts_of(self.levels, thing), self._unknown(node)
            if what:
                self.say(what, STOPS, [node])
            if by_hand or parts and what in ("", "half-read", "unclear-object"):
                found[node] = parts
                if not all(part.package for part in parts):
                    self.say("no-place-above", STOPS, [node])
            elif not what:
                self.say("no-place" if node.collection == "Files" and node not in self.facts else "no-rule", STOPS, [node])
        return found

    def _is_of_the_package(self, node: NodeId) -> bool:
        """A file that only makes the package a package: it goes with it, or stays with it."""
        return node.collection == "Files" and node not in self.facts and sort_of(node.name) not in (OWN, None) and node not in self.levels.items

    def _unknown(self, node: NodeId) -> str:
        fact = self.facts.get(node)
        if not fact:
            return ""
        if fact.missing == ALL:
            return "unreadable"
        if node.collection == "Schemas" and not fact.layer:
            return "says-nobody"
        return "half-read" if fact.missing == REFERENCES else "unclear-object" if UNCLEAR in fact.traits else ""

    def _emptied(self) -> frozenset[str]:
        gone, keeps = set(), {}
        for node in self.things:
            if not self._is_of_the_package(node) and (node not in self.parts or any(part.package == node.package for part in self.parts[node])):
                keeps.setdefault(node.package, []).append(node)
        for package in self.packages:
            if package in self.levels.number or self.levels.packages.get(package) == package:
                continue
            if package in keeps:
                self.say("not-emptied", KNOW, [package, *sorted(map(path_of, keeps[package]))])
                if not any(node in self.parts for node in keeps[package]):
                    self.held.add(package)
            else:
                gone.add(package)
        return frozenset(gone)

    # ---------- who needs whom ----------

    def _having(self, node: NodeId, via: str) -> list[Part]:
        """The parts of an item that have a property: a column has its lookup, both parts stand on the parent and on what they replace, and all else is a matter of the application."""
        parts = self.parts[node]
        role = LOWER if via.startswith(LOOKUP) else None if via in (PARENT, BASE) else UPPER
        return [part for part in parts if part.package and (len(parts) == 1 or role in (None, part.role))]

    def _named(self, node: NodeId) -> list[Part]:
        """The parts somebody means who names an item: the object itself, which is the lower one; of a copy over another one all of it."""
        return [part for part in self.parts[node] if part.package and (part.role != UPPER or LAYER in self.things[node].traits)]

    def _needs(self, said: References, schemas: Mapping[tuple[str, str], Ordered]) -> list[Need]:
        """The sure ones between two parts that have a place. What is not clear, or about an item without a place, is said."""
        needs: dict[Need, None] = {}
        lost: dict[NodeId, list[Need]] = {}
        for one in said.found:
            nowhere = [node for node in (one.source, *one.suppliers) if node not in self.parts]
            for node in nowhere:
                lost.setdefault(node, []).append(Need(_whole(one.source), _whole(one.suppliers[0] if node == one.source else node), one.via, one.is_sure))
            if nowhere:
                continue
            named = [part for node in one.suppliers for part in self._named(node)]
            if len(one.suppliers) > 1 and len({part.package for part in named}) > 1:
                self.say("unclear", STOPS if one.is_sure else KNOW, [one.source, *one.suppliers])
            else:
                needs |= {Need(part, target, one.via, one.is_sure): None for part in self._having(one.source, one.via) for target in named}
        for at, finding in enumerate(self.findings):  # of those that were said so far: the items without a place
            if about := lost.get(node_at(finding.about[0])):
                self.findings[at] = finding._replace(needs=tuple(sorted(about, key=_by_place)))
        for schema in schemas.values():
            own = [part for layer in schema.own[:1] if layer.node in self.parts for part in self._named(layer.node)]
            copies = [layer.node for group in schema.replacing for layer in group if layer.node in self.parts]
            needs |= {Need(part, target, BASE, True): None for node in copies for part in self._having(node, BASE) for target in own}
        for parts in self.parts.values():
            if len(parts) > 1 and all(part.package for part in parts):
                upper, lower = sorted(parts, key=lambda part: part.role != UPPER)
                needs[Need(upper, lower, PART, True)] = None
        return list(needs)

    def _notes(self, said: References, needs: list[Need], then: Regrouped) -> None:
        number, sure = self.levels.number, {(need.source.node, need.target.node) for need in needs if need.is_sure}
        higher = [need for need in needs if not need.is_sure and (need.source.node, need.target.node) not in sure
                  and number.get(need.source.package, 9) < number.get(need.target.package, 0)]
        if higher:
            self.say("maybe-upward", KNOW, [], higher)
        if said.not_here:
            self.say("not-here", KNOW, sorted({name for _, name in said.not_here}))
        if said.computed:
            self.say("computed", KNOW, said.computed)
        pages = {need.source.node for need in needs if need.is_sure and self.things[need.target.node].kind in PAGES}
        if blind := sorted((item.node for item in self.found.items if OPENS_PAGE in item.traits and item.node not in pages), key=path_of):
            self.say("unknown-page", KNOW, blind)
        for one in said.unknown_defaults:
            if all(node in self.parts for node in (one.source, *one.suppliers)):  # no matter when the package has those rows anyway
                has = all(target.package == part.package or target.package in then.reach[part.package] for part in self._having(one.source, DEFAULT) for node in one.suppliers for target in self._named(node))
                self.say("unknown-default", KNOW if has else STOPS, [one.source, *one.suppliers])

    # ---------- the steps ----------

    def _land(self, schemas: Mapping[tuple[str, str], Ordered], before: Mapping[str, set[str]]) -> None:
        """What comes into each package, and what meets there."""
        lands: dict[tuple[str, str, str], list[NodeId]] = {}
        folded_in: set[Part] = set()
        for schema in schemas.values():
            at: dict[str, list[tuple[Layer, Part]]] = {}
            for layer in (*schema.own, *(layer for group in schema.replacing for layer in group)):
                for part in self.parts.get(layer.node, ()):
                    if part.package:
                        at.setdefault(part.package, []).append((layer, part))
            for package, come in at.items():
                is_fold = len(come) > 1 and any(part.role or part.node.package != package for _, part in come)
                if is_fold:
                    self._fold(package, come, before)
                    folded_in |= {part for _, part in come}
                for _, part in come[:1] if is_fold else come:
                    lands.setdefault((package, "Schemas", folded(part.node.name)), []).append(part.node)
                self.steps += [Split(part, part.role == LOWER, all(other != self.parts[other.node][0] for _, other in come)) for _, part in come if part != self.parts[part.node][0]]
        for node, parts in self.parts.items():
            first = parts[0]
            if not (node in self.facts and self.facts[node].layer):
                lands.setdefault((first.package, node.collection, folded(node.name)), []).append(node)
            if first.package != node.package and first not in folded_in:
                self.steps.append(Move(node, first.package))
        self._meet(lands)
        for package in self.gone:
            self.steps.append(Remove(package, tuple(sorted(path for path in self.files.get(package, ()) if _node_of(package, path) not in self.parts))))

    def _meet(self, lands: Mapping[tuple[str, str, str], list[NodeId]]) -> None:
        for (package, collection, _), nodes in lands.items():
            if collection == "Resources":  # those of a schema that lands beside it, and of no schema here: they come together
                nodes = nodes + lands.get((package, "Schemas", folded(nodes[0].name.rpartition(".")[0])), [])
            if len(nodes) > 1 and any(node.package != package for node in nodes):
                self.say("one-path", WAITS if collection in ("Data", "Resources") else STOPS, sorted(map(path_of, nodes)))

    def _fold(self, package: str, come: list[tuple[Layer, Part]], before: Mapping[str, set[str]]) -> None:
        kind = self.things[come[0][1].node].kind
        pairs = [(one.node, two.node) for one, two in combinations([layer for layer, _ in come], 2) if is_before(one, two, before)]
        is_whole = len(pairs) == len(come) * (len(come) - 1) // 2
        self.steps.append(Fold(kind, package, tuple(part for _, part in come), None if is_whole else tuple(pairs)))
        if kind in NEVER_ONE:
            self.say("cannot-fold", STOPS, [part for _, part in come])

    def _schemas(self, schemas: Mapping[tuple[str, str], Ordered]) -> None:
        said = set()
        for schema in schemas.values():
            copies = (*schema.own, *(layer for group in schema.replacing for layer in group))
            is_touched = any(part.package != layer.node.package for layer in copies for part in self.parts.get(layer.node, ()))
            for what, about in schema.findings if is_touched else ():
                if what != NO_OWN and (what, about) not in said:  # a stock schema has its own copy elsewhere
                    said.add((what, about))
                    self.say(what, WAITS if what == NO_ORDER else STOPS, [layer.node for layer in about])

    def _packages(self, then: Regrouped) -> None:
        self.steps += [Gain(package, needs, True, "", tuple(sorted(then.edges[package, needs], key=_by_place))) for package, needs in then.gains]
        self.steps += [Gain(package, outside_name(said), False, said.uid, ()) for package, outside in then.outside.items() for said in outside]
        self.steps += [Drop(package, named) for package, named in then.drops]
        for way in then.circles:
            self.say("circle", STOPS, way)
        for edge in then.gone_needs:
            self.say("needs-a-gone-one", STOPS, edge)
        ground = self.levels.ground
        for (package, needs), why in then.edges.items():
            if package == ground:  # whatever level the other one has, or none
                self.say("level-1-needs", STOPS, [package, needs], why)
        for (package, needs), why in then.upward.items():
            if package != ground:
                self.say("upward", STOPS, [package, needs], why)

    def _projects(self) -> None:
        coders: dict[str, set[str]] = {}
        for node, parts in self.parts.items():
            if node.collection == "Files":
                coders.setdefault(parts[0].package, set()).add(node.package)
        for package, sources in coders.items():
            if len(sources) > 1:
                self.say("several-projects", STOPS, [package, *sorted(sources)])
        known = {*self.packages, *(package.name for package in self.packages.values()), *(said.name for package in self.packages.values() for said in package.depends_on)}
        for (package, path), named in self.projects.items():
            if package in self.gone and named is None:
                self.say("unreadable-project", STOPS, [f"{package}/{path}"])
            elif package in self.gone and (names := unusual(named, known)):
                self.say("project-names", WAITS, [f"{package}/{path}", *names])
        for package in sorted(self.gone):
            if about := [f"{package}/{path}" for path in sorted(self.files.get(package, ())) if sort_of(path) == APPLICATION]:
                self.say("application", KNOW, about)

    def _seen(self, before: Mapping[str, set[str]], then: Regrouped) -> None:
        """Of the schemas a package could see that is there before and after: what it does not see any more, and what it did not see. What it saw as one copy it has to see as both parts."""
        today: dict[str, set[Part]] = {}
        later: dict[str, set[Part]] = {}
        for item in self.found.items:
            if item.layer:
                parts = self.parts.get(item.node) or (Part(item.node, item.node.package, WHOLE, ()),)
                today.setdefault(item.node.package, set()).update(parts)
                for part in parts:
                    later.setdefault(part.package, set()).add(part)
        for package in self.packages.keys() - self.gone - self.held:
            had = set().union(*(today.get(name, ()) for name in {package} | before[package]))
            has = set().union(*(later.get(name, ()) for name in {package} | then.reach[package]))
            for what, seen, word, otherwise in (("sees-less", had - has, TOGETHER, STOPS), ("sees-more", has - had, GAINS, DECIDE)):
                if seen:
                    self.say(what, KNOW if word in self.levels.said else otherwise, [package, *sorted(map(name_of, seen))])

    def _lines(self, then: Regrouped, has_schemas: bool) -> None:
        """The questions only the owner can answer, and nobody has; and the packages that are not here and cannot be told apart."""
        said = self.levels.said
        if TOGETHER not in said and len(then.packages) > 1:
            self.say(TOGETHER, DECIDE, then.packages)
        outside: dict[str, set[str]] = {}
        for _, others in direct(self.packages).values():
            for one in others:
                outside.setdefault(outside_name(one), set()).add(one.uid.lower())
        here = {*then.packages, *self.packages}
        for name in {name for needed in self.levels.needs.values() for name in needed} - here:
            outside.setdefault(name, set())
        for name, uids in sorted(outside.items()):
            if len(uids - {""}) > 1:
                self.say("two-of-one-name", STOPS, [name, *sorted(uids - {""})])
            if name in then.packages:
                self.say("name-from-outside", STOPS, [name])
        if open_ := [f"{name} {' '.join(sorted(uids))}".strip() for name, uids in sorted(outside.items()) if name not in (said[OUTSIDE].packages if OUTSIDE in said else ())]:
            self.say(OUTSIDE, DECIDE, open_)
        if NO_SITE not in said and has_schemas:
            self.say(NO_SITE, DECIDE, [])


def _whole(node: NodeId) -> Part:
    return Part(node, "", WHOLE, ())


def _by_place(need: Need) -> tuple[str, str, str]:
    return name_of(need.source), name_of(need.target), need.via
