"""Two workspaces held against each other: every schema from everywhere it is looked at, and every other item where it is then. It gives answers and writes nothing, and it knows neither a plan nor how
anything was put together."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from itertools import combinations
from typing import NamedTuple

from crt_ep.application.ports.contents import Contents, Place
from crt_ep.domain.object import state as of_object
from crt_ep.domain.object.traits import is_known
from crt_ep.domain.package.dependencies import reach
from crt_ep.domain.schema import plain_state
from crt_ep.domain.schema.identity import Identity, NodeId, path_of
from crt_ep.domain.schema.layers import NO_BASE, SEVERAL_OWN, Layer, Ordered, across, is_before, layer_of
from crt_ep.domain.schema.model import identity_of
from crt_ep.domain.schema.state import BY_DECISION, EQUAL, Allowed, Reason, State, Verdict, differences, judge
from crt_ep.domain.schema.views import SchemaKey, Side, views

OBJECT = "EntitySchemaManager"
DESCRIPTOR = "descriptor.json"
_SILENT = of_object.read("", {}, {}, {}, "", True)  # a copy that says nothing


class Answer(NamedTuple):
    """A folder below `Schemas` that is `not known` can be a copy of any schema here: then nobody may say `equal` of the whole."""
    verdicts: dict[SchemaKey | NodeId, Verdict]  # of every schema, and of every other item, under the place it had
    names: dict[SchemaKey, str]
    made: tuple[str, ...]  # packages that are only there then, and those that are not any more: nobody can hold what they see against anything
    gone: tuple[str, ...]
    built: int  # files a build left beside its project, on both sides: they are not compared
    unknown: Counter[str]  # keys of objects that nobody here knows, and how often: they are compared as they stand
    seen: tuple[Mapping[Place, str | OSError], Mapping[Place, str | OSError]]  # before and then, every file all this was told from: its digest, or why there is none


def may_publish(answer: Answer) -> dict[SchemaKey | NodeId, Verdict]:
    """What speaks against it: all that is neither equal nor different by decision. Nothing: what lies ready may be published. This is the one place that says so."""
    return {what: verdict for what, verdict in answer.verdicts.items() if verdict.word not in (EQUAL, BY_DECISION)}


def compare(before: Contents, after: Contents, moves: Mapping[NodeId, NodeId | None] | None = None, allowed: Mapping[SchemaKey | NodeId, Iterable[Allowed]] | None = None, *,
            emptied: Collection[str] = (), is_together: bool = False, may_gain: bool = False) -> Answer:
    """`moves`: where an item that is no schema is then; None: a step takes it away. One that is not named stays. A schema is found by who it is, and so is a package.
    `emptied`: the packages that are to go; any other one that is not there then is a difference.
    `equal`: over every base that these lines can have been written on, within the two limits in the head of `domain/object/state.py`."""
    uids = frozenset(package.uid.lower() for side in (before, after) for package in side.packages().values() if package.uid)
    old, new = _Workspace(_Seen(before), uids), _Workspace(_Seen(after), uids)
    moves, allowed, verdicts, unknown = moves or {}, allowed or {}, {}, Counter()

    def ask(what: SchemaKey | NodeId, seen: Iterable[tuple[tuple[str, ...], State | None, State | None]]) -> None:
        verdicts[what] = judge(seen, allowed.get(what, ()), is_together=is_together, may_gain=may_gain)

    for schema in sorted(old.side.layers.keys() | new.side.layers.keys()):
        states = [(view.packages, old.state(view.before), new.state(view.after)) for view in views(schema, old.side, new.side)]
        ask(schema, states)
        if schema[0] == OBJECT and states[0][2]:
            unknown.update(_unknown_keys(states[0][2]))
    there = {node: moves.get(node, node) for node in old.others}
    for node in sorted(old.others, key=path_of):
        was = old.alone(node)  # read, also when a step takes it away: who publishes that has to have it in `seen`
        if there[node]:
            ask(node, [((), was, new.alone(there[node]))])
    for node in sorted(new.others.keys() - {*there.values()}, key=path_of):
        ask(node, [((), None, new.alone(node))])
    here, then = old.side.reach.keys(), new.side.reach.keys()
    by_uid = {package.uid.lower(): folder for folder, package in new.packages.items() if package.uid}
    said = {package: new.descriptor(package) for package in sorted(then)}  # of a new one as well: who publishes it has to have it read here
    for folder, package in sorted(old.packages.items()):
        was, there = old.descriptor(folder), by_uid.get(package.uid.lower(), folder)
        if there in said or folder not in emptied:
            ask(NodeId(folder, "Files", DESCRIPTOR), [((), was, said.get(there))])
    return Answer(verdicts, old.names | new.names, tuple(sorted(then - here)), tuple(sorted(here - then)), old.built + new.built, unknown, (old.contents.digests, new.contents.digests))


def _unknown_keys(state: State) -> Iterator[str]:
    said = state.says["object"]
    yield from (key for key in said if isinstance(key, str) and not is_known(key))
    columns = said.get("D2")
    yield from (f"D2.{key}" for column in (columns.values() if isinstance(columns, dict) else ()) if isinstance(column, dict) for key in column if isinstance(key, str) and not is_known(key, of_column=True))


class _Seen:
    """Contents, and what every file was when it was read. Who reads one again gets the same, or an error: an answer stands on one state of it."""

    def __init__(self, contents: Contents):
        self._contents, self.digests = contents, {}
        self.packages, self.items, self.built, self.texts = contents.packages, contents.items, contents.built, contents.texts

    def read(self, package: str, path: str) -> bytes:
        known = self.digests.get((package, path))
        if isinstance(known, OSError):
            raise known
        try:
            raw = self._contents.read(package, path)
            if self.digests.setdefault((package, path), found := hashlib.sha256(raw).hexdigest()) != found:
                raise OSError("it is another one than a moment ago")
        except OSError as error:
            self.digests[package, path] = error
            raise
        return raw


class _Files(NamedTuple):
    """Of one item."""
    bodies: dict[str, bytes]  # by their path in its folder
    digests: dict[str, str]
    texts: dict[str, dict[str, str]]
    why: tuple[Reason, ...]  # what could not be read
    bytes: tuple[tuple[str, str], ...]  # every file as it is: what all else here is told from


class _Workspace:
    """One side, read. A file is read when somebody asks for its schema."""

    def __init__(self, contents: _Seen, uids: frozenset[str]):
        self.contents, self.uids, self.packages = contents, uids, contents.packages()
        items, built = contents.items(), frozenset(contents.built())
        self.items = {node: kept for node, files in items.items() if (kept := tuple(path for path in files if (node.package, path) not in built))}
        self.built = len(built)
        self.others = dict(self.items)
        self.identities: dict[Layer, Identity] = {}
        self.names: dict[SchemaKey, str] = {}
        layers: dict[SchemaKey, list[Layer]] = {}
        for node in [node for node in self.items if node.collection == "Schemas"]:
            identity = self._identity(node)
            if layer := layer_of(node, identity):
                self.identities[layer] = identity
                del self.others[node]
                key = _schema_of(layer)
                layers.setdefault(key, []).append(layer)
                self.names.setdefault(key, identity.name)
        parents = {_schema_of(layer): (layer.manager, identity.parent.uid.lower()) for layer, identity in self.identities.items() if layer.base is None and identity.parent}
        self.side = Side(layers, {schema: parent for schema, parent in parents.items() if parent in layers}, reach(self.packages))
        self.wrong: dict[Layer, list[str]] = {}
        for what, about in across(self.identities):
            for layer in about:
                self.wrong.setdefault(layer, []).append(f"{what}: {', '.join(path_of(one.node) for one in about)}")
        # A site puts two that do not reach each other in an order by the longest way down, and then by their names (MG-3); and a package from outside can need one of these
        self.graph = tuple((folder, package.name, package.uid, package.depends_on) for folder, package in sorted(self.packages.items()))
        self._read: dict[Layer, tuple[_Files, of_object.Copy | None]] = {}
        self._states: dict[tuple[Layer, ...], State] = {}
        self._matters: dict[tuple[Layer, Layer], bool] = {}

    def _identity(self, node: NodeId) -> Identity | None:
        """None: nobody can say who it is. Then it is an item like any other, and equal as long as its files are."""
        try:
            return identity_of(json.loads(self.contents.read(node.package, f"Schemas/{node.name}/descriptor.json").decode("utf-8-sig"))["Descriptor"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return None

    def state(self, line: Sequence[Ordered]) -> State | None:
        """Of copies in their order, those of the parents first. None: there are none."""
        layers = tuple(layer for schema in line for layer in _copies(schema))
        if not layers:
            return None
        if layers not in self._states:
            state, on = self._replayed(layers), tuple((path_of(layer.node), self._copy(layer)[0].bytes) for layer in layers)
            why = [one if one.text in self._unread(layers) else Reason(one.text, (on, self.graph) if of_object.NO_PROCESS in one.text else on) for one in state.why]
            self._states[layers] = State(state.says, (*why, *(Reason(text, (on, *beside)) for text, *beside in self._open(line))))
        return self._states[layers]

    def _unread(self, layers: Iterable[Layer]) -> set[str]:
        return {one.text for layer in layers for one in self._copy(layer)[0].why if one.on is None}

    def _open(self, line: Sequence[Ordered]) -> Iterator[tuple]:
        """(why the copies do not say what stands above what, what else that hangs on)."""
        above = [_schema_of(_copies(schema)[0]) for schema in line]
        if self.side.parents.get(above[0]) in above:
            yield (f"parents in a circle: {', '.join(self.names[schema] for schema in above)}",)
        for schema in line:
            yield from ((f"{what}: {', '.join(path_of(layer.node) for layer in about)}",) for what, about in schema.findings if what in (SEVERAL_OWN, NO_BASE))
            yield from ((why,) for layer in _copies(schema) for why in self.wrong.get(layer, ()))
            for group in schema.replacing:
                for one, other in combinations(group, 2):
                    if not (is_before(one, other, self.side.reach) or is_before(other, one, self.side.reach)) and self._is_order_a_matter(one, other):
                        yield f"nothing says which of two comes first: {path_of(one.node)}, {path_of(other.node)}", self.graph

    def _is_order_a_matter(self, one: Layer, other: Layer) -> bool:
        """Tried as the last two, and with one more above them: what the last copy says can count for more (MG-13). Any two orders of a group are some swaps of neighbours apart, and a state holds over every base, so that is enough."""
        if (one, other) not in self._matters:
            tries = [(self._replayed((one, other), above), self._replayed((other, one), above)) for above in ((), (_SILENT,))]
            self._matters[one, other] = any(differences(*states) or states[0].why != states[1].why for states in tries)
        return self._matters[one, other]

    def _replayed(self, layers: tuple[Layer, ...], above: tuple[of_object.Copy, ...] = ()) -> State:
        copies = [self._copy(layer) for layer in layers]
        if layers[0].manager != OBJECT:
            return plain_state.state_of([files.digests for files, _ in copies], [files.texts for files, _ in copies], [one for files, _ in copies for one in files.why])
        first = {_schema_of(layer): layer for layer in reversed(layers)}  # of each schema: what it stands on, as it says itself
        parents = [layer.base if layer.base is not None else parent.uid.lower() if (parent := self.identities[layer].parent) else "" for layer in reversed(first.values())]
        state = of_object.state_of([*(copy for _, copy in copies), *above], parents)
        return State(state.says, (*(one for files, _ in copies for one in files.why), *state.why))

    def _copy(self, layer: Layer) -> tuple[_Files, of_object.Copy | None]:
        if layer not in self._read:
            files = self._files(layer.node)
            if layer.manager == OBJECT:
                stub = f"{layer.node.name}.cs".lower()  # the C# of an object is an empty file, and a copy has it or not
                digests = {path: digest for path, digest in files.digests.items() if path.lower() != stub or files.bodies[path].removeprefix(b"\xef\xbb\xbf")}
                self._read[layer] = files, of_object.read(path_of(layer.node), files.bodies, digests, files.texts, layer.uid, layer.base is not None)
            else:
                self._read[layer] = files, None
        return self._read[layer]

    def _files(self, node: NodeId) -> _Files:
        bodies, digests, texts, why, every = {}, {}, {}, [], []
        for path in self.items[node]:
            inside = path.removeprefix(f"{node.collection}/{node.name}/")
            try:
                raw = self.contents.read(node.package, path)
            except OSError as error:
                why.append(Reason(f"{node.package}/{path} cannot be opened: {error}"))  # nobody knows what is in it, here or there
                continue
            every.append((path, self.contents.digests[node.package, path]))
            if path.lower().startswith("resources/") and path.lower().endswith(".xml"):
                try:
                    culture, values = self.contents.texts(path, raw)
                    texts.setdefault(culture, {}).update(values)
                    continue
                except ValueError as error:
                    why.append(Reason(f"{node.package}/{path} cannot be read: {error}", every[-1]))
            bodies[inside] = raw
            content = plain_state.content_of(inside, raw, self.uids) if node.collection in ("Schemas", "SqlScripts", "Data") else raw
            digests[inside] = every[-1][1] if content is raw else hashlib.sha256(content).hexdigest()
        return _Files(bodies, digests, texts, tuple(why), tuple(every))

    def alone(self, node: NodeId) -> State | None:
        if node not in self.others:
            return None
        files = self._files(node)
        return plain_state.state_of([files.digests], [files.texts], why=files.why)


    def descriptor(self, package: str) -> State:
        try:
            return plain_state.descriptor_of(self.contents.read(package, DESCRIPTOR))
        except (OSError, ValueError, AttributeError, RecursionError) as error:
            return State({}, (Reason(f"{package}/{DESCRIPTOR} cannot be read: {error}"),))


def _schema_of(layer: Layer) -> SchemaKey:
    return layer.manager, layer.base or layer.uid


def _copies(schema: Ordered) -> tuple[Layer, ...]:
    return (*schema.own, *(layer for group in schema.replacing for layer in group))
