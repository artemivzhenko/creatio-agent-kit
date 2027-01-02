"""A map and a workspace become a plan (`plan.py`): one walk from what is there to what each package has and needs then, and what stands against it. Values in, a value out."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations

from crt_ep.application.ports.files import Look
from crt_ep.application.ports.store import ALL, REFERENCES, Inventory
from crt_ep.domain.object.traits import UNCLEAR
from crt_ep.domain.package.dependencies import direct, reach
from crt_ep.domain.package.files import APPLICATION, OWN, Builds, builds_of, sort_of, unusual
from crt_ep.domain.package.levels import GAINS, LAYER, LOWER, NO_SITE, OUTSIDE, PAGE_BINDING, PAGE_OBJECTS, TOGETHER, UPPER, WHOLE, Levels, Part, Thing, parts_of
from crt_ep.domain.package.regroup import Need, Regrouped, apart, crossings, is_untouched, outside_name, regrouped
from crt_ep.domain.process.traits import OPENS_PAGE
from crt_ep.domain.schema.identity import NodeId, Reference, node_of_file, path_of
from crt_ep.domain.schema.layers import NO_ORDER, NO_OWN, Layer, Ordered, in_order, is_before
from crt_ep.domain.schema.names import folded

from .plan import (
    AMBIGUOUS, APPLICATION_GOES, CANNOT_FOLD, CIRCLE, COMPUTED, DECIDE, FINDINGS, FROM_OUTSIDE, GONE_ONE, HALF_READ, KNOW, LEVEL_1_NEEDS, MAYBE_UPWARD, MISSING_TODAY, NOBODY,
    NOT_EMPTIED, NOT_HERE, NO_GRAPH, NO_PLACE, NO_PLACE_ABOVE, NO_RULE, ONE_PATH, ORDER_CHANGES, PROJECT_NAMES, SEES_LESS, SEES_MORE, SEVERAL_PROJECTS, STOPS,
    TWO_OF_ONE_NAME, UNCLEAR_OBJECT, UNKNOWN_DEFAULT, UNKNOWN_PAGE, UNREADABLE, UNREADABLE_PROJECT, UPWARD, WAITS, WEIGHTS, WITHHELD, About, Drop, Finding, Fold, Gain,
    Move, Plan, Remove, Split, plain,
)
from .references import DEFAULT, LOOKUP, PARENT, References, references

BASE, PART, ORDER = "base", "part", "order"  # a copy needs the one it replaces; the upper part of an object the lower one; one that came after another has to come after it
NEVER_ONE = frozenset({"process", "dcm", "user-task", "source", "service"})  # two copies of one are no matter for a tool
PAGES = frozenset({"page", "classic", "mobile"})
type Files = Mapping[str, Sequence[str]]  # package -> its files that belong to no item, from its folder
type Inputs = Mapping[tuple[str, str], Sequence[str] | None]  # (package, path of a project) -> the files it names; None: it cannot be read
type Projects = Mapping[tuple[str, str], Sequence[tuple[str, str]] | None]  # (package, path) -> what the project names, and where that is found; None: it cannot be read


def loose_files(look: Look, packages: Iterable[str]) -> dict[str, tuple[str, ...]]:
    found = {}
    for package in packages:
        owned = {path for files in look.snapshot(package).values() for path in files}
        found[package] = tuple(sorted(path for path in look.listed(look.path(package), "**/*") if path not in owned and isinstance(look.stamp(look.path(package, path)), list)))
    return found


def things_of(found: Inventory, files: Files, inputs: Inputs | None = None) -> dict[NodeId, Thing]:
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
        builds = _builds(package, paths, inputs)
        for path in paths:
            node = node_of_file(package, path)
            things[node] = Thing(node, "resources" if node.collection == "Resources" else "file" if sort_of(path, builds) == OWN else "", node.name, frozenset())
    return things


def plan(found: Inventory, files: Files, levels: Levels, projects: Projects, inputs: Inputs | None = None) -> Plan:
    return _Making(found, files, levels, projects, inputs).plan()


def _builds(package: str, paths: Iterable[str], inputs: Inputs | None) -> Builds:
    return builds_of(paths, {path: named for (owner, path), named in (inputs or {}).items() if owner == package})


class _Making:
    def __init__(self, found: Inventory, files: Files, levels: Levels, projects: Projects, inputs: Inputs | None):
        self.found, self.files, self.levels, self.projects = found, files, levels, projects
        self.packages = dict(sorted(found.packages.items()))
        self.things, self.findings, self.steps = things_of(found, files, inputs), [], []
        self.homeless: list[tuple[str, NodeId]] = []  # what is wrong with an item that has no place, or not all of its references
        self.unclear: list[tuple[list[About], bool, list[tuple[Part, Part]]]] = []  # a reference that can mean several that part: it, whether it is sure, and who would need whom
        self.blocked: set[str] = set()  # packages that are there then only because something in them has no place yet: what they see is no matter
        self.facts = {item.node: item for item in found.items}
        self.builds = {package: _builds(package, paths, inputs) for package, paths in files.items()}
        self.parts = self._placed()
        self.gone = self._emptied()

    def say(self, what: str, weight: str, about: Iterable[About], needs: Iterable[Need] = ()) -> None:
        self.findings.append(Finding(what, weight, tuple(about), tuple(sorted(needs, key=by_place))))

    def plan(self) -> Plan:
        for package in self.found.withheld:
            self.say(WITHHELD, STOPS, [package])
        try:
            before = reach(self.packages)
        except ValueError as error:  # two packages with one UId, or a name that several have: nobody can say who needs whom
            self.say(NO_GRAPH, STOPS, [str(error)])
            self._without_a_place({}, STOPS)
            return self._done(tuple(sorted({part.package for each in self.parts.values() for part in each if part.package} | self.packages.keys())))
        schemas = in_order((item.layer for item in self.found.items if item.layer), before)
        said = references(self.found)
        pairs = [pair for schema in schemas.values() for pair in apart(schema, self.parts, before, self.levels.ground)]
        needs, lost = self._needs(said, schemas)
        sure = [need for need in needs if need.is_sure]
        then = regrouped(self.packages, self.parts, self.gone, sure, [Need(second, first, ORDER, True) for first, second in pairs], self.levels)
        self._notes(said, needs, then, before)
        self._land(schemas, before)
        self._schemas(schemas)
        for one in crossings(pairs, then.reach):
            self.say(ORDER_CHANGES, STOPS, [one.first, one.second, one.now])
        self._packages(then)
        self._projects()
        self._seen(before, then)
        as_today = STOPS if self.steps else KNOW  # where nothing happens, what nobody knows is no matter
        self._without_a_place(lost, as_today)
        self._lines(then, bool(schemas), as_today)
        return self._done(then.packages, sure)

    def _done(self, packages: tuple[str, ...], needs: Iterable[Need] = ()) -> Plan:
        order = [Move, Fold, Split, Gain, Drop, Remove]
        return Plan(self.levels, self.parts, tuple(self.packages), packages, tuple(sorted(self.steps, key=lambda step: (order.index(type(step)), str(plain(step))))),
                    tuple(sorted(self.findings, key=lambda one: (WEIGHTS.index(one.weight), FINDINGS.index(one.what), str(plain(one.about)), str(plain(one.needs))))), tuple(sorted(needs, key=by_place)))

    # ---------- where everything goes ----------

    def _placed(self) -> dict[NodeId, tuple[Part, ...]]:
        found = {}
        for node, thing in self.things.items():
            if self._is_of_the_package(node):
                continue
            by_hand = node in self.levels.items or node.package in self.levels.packages
            parts, what = parts_of(self.levels, thing), self._unknown(node)
            if what:
                self.homeless.append((what, node))
            if by_hand or parts and what in ("", HALF_READ, UNCLEAR_OBJECT):
                found[node] = parts
                if not all(part.package for part in parts):
                    self.homeless.append((NO_PLACE_ABOVE, node))
            elif not what:
                self.homeless.append((NO_PLACE if node.collection == "Files" and node not in self.facts else NO_RULE, node))
        return found

    def _without_a_place(self, lost: Mapping[NodeId, list[Need]], as_today: str) -> None:
        """`lost`: what an item that has none needs, and who needs it. `as_today`: the weight of what cannot be read and stays by a line."""
        for what, node in self.homeless:
            stays = node in self.parts and all(part.package == node.package for part in self.parts[node])
            self.say(what, as_today if stays else STOPS, [node], lost.get(node, ()))

    def _is_of_the_package(self, node: NodeId) -> bool:
        """A file that only makes the package a package: it goes with it, or stays with it."""
        return node.collection == "Files" and node not in self.facts and sort_of(node.name, self.builds.get(node.package, Builds())) not in (OWN, None) and node not in self.levels.items

    def _unknown(self, node: NodeId) -> str:
        fact = self.facts.get(node)
        if not fact:
            return ""
        if fact.missing == ALL:
            return UNREADABLE
        if node.collection == "Schemas" and not fact.layer:
            return NOBODY
        return HALF_READ if fact.missing == REFERENCES else UNCLEAR_OBJECT if UNCLEAR in fact.traits else ""

    def _emptied(self) -> frozenset[str]:
        gone, keeps = set(), {}
        for node in self.things:
            if not self._is_of_the_package(node) and (node not in self.parts or any(part.package == node.package for part in self.parts[node])):
                keeps.setdefault(node.package, []).append(node)
        for package in self.packages:
            if package in self.levels.number or self.levels.packages.get(package) == package:
                continue
            if package in keeps:
                self.say(NOT_EMPTIED, KNOW, [package, *sorted(keeps[package], key=path_of)])
                if not any(node in self.parts for node in keeps[package]):
                    self.blocked.add(package)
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

    def _needs(self, said: References, schemas: Mapping[tuple[str, str], Ordered]) -> tuple[list[Need], dict[NodeId, list[Need]]]:
        """Those between two parts that have a place, and those of an item that has none. What is not clear is said."""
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
                self.unclear.append(([one.source, *one.suppliers], one.is_sure, [(part, target) for part in self._having(one.source, one.via) for target in named]))
            else:
                needs |= {Need(part, target, one.via, one.is_sure): None for part in self._having(one.source, one.via) for target in named}
        for schema in schemas.values():
            own = [part for layer in schema.own[:1] if layer.node in self.parts for part in self._named(layer.node)]
            copies = [layer.node for group in schema.replacing for layer in group if layer.node in self.parts]
            needs |= {Need(part, target, BASE, True): None for node in copies for part in self._having(node, BASE) for target in own}
        for parts in self.parts.values():
            if len(parts) > 1 and all(part.package for part in parts):
                upper, lower = sorted(parts, key=lambda part: part.role != UPPER)
                needs[Need(upper, lower, PART, True)] = None
        return list(needs), lost

    def _notes(self, said: References, needs: list[Need], then: Regrouped, before: Mapping[str, set[str]]) -> None:
        def is_as_today(part: Part, target: Part) -> bool:
            """Not touched, not a dependency less, and not turned round."""
            return is_untouched(part, target, self.levels) and part.package not in then.reach[target.package] - before[target.package] and (target.package not in before[part.package] or target.package in {part.package} | then.reach[part.package])

        for about, is_sure, each in self.unclear:
            self.say(AMBIGUOUS, STOPS if is_sure and not (each and all(is_as_today(*one) for one in each)) else KNOW, about)
        if then.missing:
            self.say(MISSING_TODAY, KNOW, [], then.missing)
        number, sure = self.levels.number, {(need.source.node, need.target.node) for need in needs if need.is_sure}
        higher = [need for need in needs if not need.is_sure and (need.source.node, need.target.node) not in sure
                  and number.get(need.source.package, 9) < number.get(need.target.package, 0)]
        if higher:
            self.say(MAYBE_UPWARD, KNOW, [], higher)
        users: dict[str, list[NodeId]] = {}
        for node, name in said.not_here:
            users.setdefault(name, []).append(node)
        for name, nodes in users.items():
            self.say(NOT_HERE, KNOW, [name, *nodes])
        if said.computed:
            self.say(COMPUTED, KNOW, said.computed)
        pages = {need.source.node for need in needs if need.is_sure and self.things[need.target.node].kind in PAGES}
        if blind := sorted((item.node for item in self.found.items if OPENS_PAGE in item.traits and item.node not in pages), key=path_of):
            self.say(UNKNOWN_PAGE, KNOW, blind)
        for one in said.unknown_defaults:
            if all(node in self.parts for node in (one.source, *one.suppliers)):  # no matter when the package has those rows anyway
                has = all(target.package == part.package or target.package in then.reach[part.package] or is_as_today(part, target) for part in self._having(one.source, DEFAULT) for node in one.suppliers for target in self._named(node))
                self.say(UNKNOWN_DEFAULT, KNOW if has else STOPS, [one.source, *one.suppliers])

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
                self.steps += [Split(part, all(other != self.parts[other.node][0] for _, other in come)) for _, part in come if part != self.parts[part.node][0]]
        for node, parts in self.parts.items():
            first = parts[0]
            if not (node in self.facts and self.facts[node].layer):
                lands.setdefault((first.package, node.collection, folded(node.name)), []).append(node)
            if first.package != node.package and first not in folded_in:
                self.steps.append(Move(node, first.package))
        self._meet(lands)
        for package in self.gone:
            self.steps.append(Remove(package, tuple(sorted(path for path in self.files.get(package, ()) if node_of_file(package, path) not in self.parts))))

    def _meet(self, lands: Mapping[tuple[str, str, str], list[NodeId]]) -> None:
        for (package, collection, _), nodes in lands.items():
            if collection == "Resources":  # those of a schema that lands beside it, and of no schema here: they come together
                nodes = nodes + lands.get((package, "Schemas", folded(nodes[0].name.rpartition(".")[0])), [])
            if len(nodes) > 1 and any(node.package != package for node in nodes):
                self.say(ONE_PATH, WAITS if collection in ("Data", "Resources") else STOPS, sorted(nodes, key=path_of))

    def _fold(self, package: str, come: list[tuple[Layer, Part]], before: Mapping[str, set[str]]) -> None:
        kind = self.things[come[0][1].node].kind
        pairs = [(one.node, two.node) for one, two in combinations([layer for layer, _ in come], 2) if is_before(one, two, before)]
        is_whole = len(pairs) == len(come) * (len(come) - 1) // 2
        self.steps.append(Fold(kind, package, tuple(part for _, part in come), None if is_whole else tuple(pairs)))
        if kind in NEVER_ONE:
            self.say(CANNOT_FOLD, STOPS, [part for _, part in come])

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
        self.steps += [Gain(package, needs, True, "", tuple(sorted(then.edges[package, needs], key=by_place))) for package, needs in then.gains]
        self.steps += [Gain(package, outside_name(said), False, said.uid, ()) for package, outside in then.outside.items() for said in outside]
        self.steps += [Drop(package, named) for package, named in then.drops]
        for way in then.circles:
            knot = {way[0]} | {name for name in then.reach[way[0]] if way[0] in then.reach[name]}
            self.say(CIRCLE, STOPS if knot & self.levels.number.keys() else KNOW, way)  # nothing comes into a package of no level: a circle of only such ones is one of today
        for edge in then.gone_needs:
            self.say(GONE_ONE, STOPS, edge)
        ground = self.levels.ground
        for (package, needs), why in then.edges.items():
            if package == ground:  # whatever level the other one has, or none
                self.say(LEVEL_1_NEEDS, STOPS, [package, needs], why)
        for (package, needs), why in then.upward.items():
            if package != ground:
                self.say(UPWARD, STOPS, [package, needs], why)

    def _projects(self) -> None:
        coders: dict[str, set[str]] = {}
        for node, parts in self.parts.items():
            if node.collection == "Files":
                coders.setdefault(parts[0].package, set()).add(node.package)
        for package, sources in coders.items():
            if len(sources) > 1:
                self.say(SEVERAL_PROJECTS, STOPS, [package, *sorted(sources)])
        known = {*self.packages, *(package.name for package in self.packages.values()), *(said.name for package in self.packages.values() for said in package.depends_on)}
        for (package, path), named in self.projects.items():
            if package in self.gone and named is None:
                self.say(UNREADABLE_PROJECT, STOPS, [node_of_file(package, path)])
            elif package in self.gone and (names := unusual(named, known)):
                self.say(PROJECT_NAMES, WAITS, [node_of_file(package, path), *names])
        for package in sorted(self.gone):
            if about := [node_of_file(package, path) for path in sorted(self.files.get(package, ())) if sort_of(path, Builds()) == APPLICATION]:
                self.say(APPLICATION_GOES, KNOW, about)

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
        for package in self.packages.keys() - self.gone - self.blocked:
            had = set().union(*(today.get(name, ()) for name in {package} | before[package]))
            has = set().union(*(later.get(name, ()) for name in {package} | then.reach[package]))
            for what, seen, word, otherwise in ((SEES_LESS, had - has, TOGETHER, STOPS), (SEES_MORE, has - had, GAINS, DECIDE)):
                if seen:
                    self.say(what, KNOW if word in self.levels.said else otherwise, [package, *sorted(seen, key=_part_order)])

    def _lines(self, then: Regrouped, has_schemas: bool, as_today: str) -> None:
        """The questions only the owner can answer, and nobody has; and the packages that are not here and cannot be told apart."""
        said = self.levels.said
        asks = bool(self.steps)  # where nothing happens, there is nothing to answer for
        if asks and TOGETHER not in said and len(then.packages) > 1:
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
                self.say(TWO_OF_ONE_NAME, as_today, [name, *sorted(uids - {""})])
            if name in then.packages:
                self.say(FROM_OUTSIDE, STOPS, [name])
        if asks and (open_ := [Reference(" ".join(sorted(uids)).strip(), name) for name, uids in sorted(outside.items()) if name not in (said[OUTSIDE].packages if OUTSIDE in said else ())]):
            self.say(OUTSIDE, DECIDE, open_)
        if asks and NO_SITE not in said and has_schemas:
            self.say(NO_SITE, DECIDE, [])


def _whole(node: NodeId) -> Part:
    return Part(node, "", WHOLE, ())


def _part_order(part: Part) -> tuple[str, str]:
    return path_of(part.node), part.role


def by_place(need: Need) -> tuple[tuple[str, str], tuple[str, str], str]:
    return _part_order(need.source), _part_order(need.target), need.via
