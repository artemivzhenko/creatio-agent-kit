"""The state of an object over its copies: each copy is replayed from the lines it has on the disk, the first one first.

**No base is read, so two things are kept apart: what is there now, and what is known of the base.** A tree whose rest is the base's (`REST`) leaves everything it does not name to the base; a thing that is taken away stays taken
away when another one comes in its place; a thing that is set without anybody knowing if it was there has a place in the order that says so (`if_missing`). What cannot be told over an unknown base is a reason, never a guess.

**Two limits.** `+` says that a thing is new, and a UId does not come about twice. So a base that has what a `+` brings is no base of these lines, and nothing is promised over it. Where the lines themselves say that it was
there, that is a reason. And a `+` of a thing without a UId is taken for one thing, if the lines show no list there: upon a base with a list it would be one more in it.

What is compared is not listed here; what is **left out** is, each by its place, and everything else counts, also a key nobody knows. It takes the grammar of the lines from `diff.py` and nothing that writes one: whoever
puts copies together must not be the one who says that nothing was lost (`kit-architecture.json`, `replay`). The law behind it is `tests/domain/test_state_law.py`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import NamedTuple

from crt_ep.domain.schema.diff import parse_diff, tokens
from crt_ep.domain.schema.state import Key, Mark, Path, Reason, State, if_missing, leaf, over

IDENTITY = frozenset({("UId",), ("B7",), ("B8",), ("D8",), ("EG1", "UId"), ("EG1", "A2"), ("EG1", "B8"), ("EG1", "BK8")})  # of a copy that replaces another one: which copy it is
NO_CONTENT = frozenset({"EventsProcessSchema.Caption"})  # a text every object gets for its event process
VERSION = "CreatedInVersion"  # of `properties.json`
NO_PROCESS = "its copy has no event process of its own, and those below name several: whose it is hangs on their order"  # a reason; who knows the packages knows what else that order hangs on
# The things that say whose they are, and by which keys: who made it (`A3`), who changed it, in which package it was made. One by one, as they stand on the disk (`tests/domain/object-shapes.json`): a key that only looks like one is
# compared. `A3` is not left out: it is read as "belongs to its copy, or not".
_THINGS = {"D2.[]": "A3 A4 A5", "D6.[]": "A3 A4 A5", "D6.[].F4.[]": "A3 A4 A5", "EG1.B3.[]": "A3 A4 A5", "EG1.BK15.[]": "A3 A4", "EG1.BK3.[]": "A3 A4 A5",
           "EG1.BK3.[].BM4.[]": "A3 A4 A5", "EG1.BK37.[]": "A3 A4", "EG1.BK4.[]": "A3 A4 A5", "EG1.BK4.[].CK2.[]": "A3 A4 A5", "EG1.BK4.[].CK2.[].BP2.[]": "A3 A4", "EG1.FJ1.[]": "A3 A4 A5"}
_MADE_BY = frozenset(f"{thing}.A3" for thing in _THINGS)
OWNERS = frozenset(f"{thing}.{key}" for thing, keys in _THINGS.items() for key in keys.split()) | {"A5", "B6", "D20.A5", "D36.A3", "EG1.A5", "EG1.B6", "EG1.B1.[].A5", "EG1.B1.[].C7.[].A5", "EG1.BK37.A3", "EG1.BK37.A4"}
_KEYS = frozenset({"A3", "A4", "A5", "B6"})
_LISTS = frozenset(shape.rpartition(".[]")[0] for shape in OWNERS if "[]" in shape)  # of these an empty one is the same as none
_ONE = ("D36", "D35", "D20", "EG1")  # one thing with a UId, and no list of such


class Copy(NamedTuple):
    """One copy, read."""
    lines: tuple[tuple[str, Path, object], ...]
    tree: dict | None  # instead of lines: the whole schema
    uid: str
    process: str  # the UId of its event process; "": it does not say one
    is_replacing: bool
    properties: Mapping[str, object]
    files: Mapping[str, str]  # the digests of all others, and of one that could not be read
    texts: Mapping[str, Mapping[str, str]]
    why: tuple[str, ...]


def read(name: str, files: Mapping[str, bytes], digests: Mapping[str, str], texts: Mapping[str, Mapping[str, str]], uid: str, is_replacing: bool) -> Copy:
    """`files`, `digests`: by their path in the folder of the schema. `name`: for the reasons."""
    why, lines, properties, tree, process = [], [], {}, None, ""
    others = {file: digest for file, digest in digests.items() if file not in ("descriptor.json", "metadata.json", "properties.json")}
    try:
        text = files.get("metadata.json", b"").decode("utf-8-sig").replace("\r\n", "\n")
        if text.lstrip().startswith("{"):
            tree = _tree(_json(text)["MetaData"]["Schema"], "the schema")
            process = _process(tree.get("EG1", {}))
        else:
            said = parse_diff(text)
            if _lines(text) != _lines("\n".join(f"{operation} {path} {value}" for operation, path, value in said)):
                raise ValueError("a line that is none")
            for operation, path, value in said:
                at = tuple((token[0].lower(),) if isinstance(token, tuple) else token for token in tokens(path))
                lines.append((operation, at, _json(value) if value else None))
                if not at or operation == "~" and not isinstance(lines[-1][2], list):
                    raise ValueError("a line that names no key, or an order that is no list")
                if at in (("EG1",), ("EG1", "UId")):
                    process = "" if operation == "-" else _process(lines[-1][2]) if len(at) == 1 else str(lines[-1][2] or "").lower()
        properties = _tree(_json(files["properties.json"].decode("utf-8-sig")).get("Properties") or {}, "Properties") if "properties.json" in files else {}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        tree, lines = None, []
        why.append(f"{name} cannot be read: {error}")
        others |= {file: digests[file] for file in ("metadata.json", "properties.json") if file in digests}
    return Copy(tuple(lines), tree, uid.lower(), process, is_replacing, {key: value for key, value in properties.items() if key != VERSION}, others,
                {culture: {key: value for key, value in values.items() if key not in NO_CONTENT} for culture, values in texts.items()}, tuple(why))


def state_of(copies: Sequence[Copy], parents: Sequence[str]) -> State:
    """`parents`: what these copies stand on, as they name it, the outermost first."""
    replay, files = _Replay(), {}
    for number, copy in enumerate(copies):
        replay.take(copy, number == len(copies) - 1)
        for file, digest in copy.files.items():
            files[file] = (*files.get(file, ()), digest)
    return State({"object": replay.root, "parents": tuple(parents), "without a place": tuple(replay.nowhere), "properties": {key: leaf(value) for copy in copies for key, value in copy.properties.items()},
                  "texts": over(copy.texts for copy in copies), "files": files}, tuple(Reason(why) for why in dict.fromkeys([*(one for copy in copies for one in copy.why), *replay.why])))


class _Replay:
    def __init__(self):
        self.root: dict = {Key.REST: True}
        self.nowhere: list[str] = []  # lines whose place is not there. The parent of today can have it and the one of then not; such a line is kept as it stands
        self.why: list[str] = []
        self.process = ""  # the last one a copy said, a parent's as well: a child that says none has that one
        self.beside: set[str] = set()  # those the replacing copies of this schema said: in another order another one of them is the last
        self.processes = self.beside  # and of the schema that `process` is from, which can be a parent

    def take(self, copy: Copy, is_last: bool) -> None:
        self.copy, self.process = copy, copy.process or self.process
        if not copy.is_replacing:  # the next schema: it stands above all before it, in any order
            self.beside = set()
        if copy.process:
            if copy.is_replacing:
                self.beside.add(copy.process)
            self.processes = self.beside
        if copy.tree is not None:
            self.root = self._known(copy.tree, ())
        for operation, path, value in copy.lines:
            if self._is_left_out(path) or not is_last and _is_dropped(operation, path) or (operation, path) == ("-", ("EG1", "JC1")):
                continue
            is_off = value is False and _is_routine(path)
            if not self._line("-" if is_off else operation, path, value) and not is_off:
                self.nowhere.append(f"{operation} {path} {leaf(value)}")

    def _is_left_out(self, path: Path) -> bool:
        return self.copy.is_replacing and path in IDENTITY or path[-1] in _KEYS and (shape := _shape(path)) in OWNERS and shape not in _MADE_BY

    def _line(self, operation: str, path: Path, value: object) -> bool:
        """False: its place is not there, and the line does nothing."""
        if (node := self._way_to(path, operation)) is None:
            return False
        last = path[-1]
        if last == "A3" and _shape(path) in _MADE_BY:
            last, value = Key.OWNED, self._owned(value, path)
        if operation == "-":
            return self._take_away(node, last)
        if operation == "~":
            return not isinstance(last, tuple) and self._put_in_order(node, last, [str(uid).lower() for uid in value])
        if isinstance(last, tuple):
            return isinstance(value, dict) and self._set_thing(node, last[0], value, path)
        there = node.get(last)
        is_open = there is None and Key.REST in node
        if operation == "+" and isinstance(value, dict) and (isinstance(there, dict) and Key.ORDER in there or there in (None, Mark.GONE) and "UId" in value and last not in _ONE):
            if not isinstance(there, dict):
                there = node[last] = _nothing_of((None,), is_open)
            _is_made(there, path)
            return self._add(there, value, path)
        if operation == "+" and isinstance(value, dict) and isinstance(there, str) and there.startswith("["):
            self.why.append(f"{_words(path)}: one more in a list whose things have no UId")
        node[last] = value if last is Key.OWNED else self._known(value, path)
        return True

    def _way_to(self, path: Path, operation: str) -> dict | None:
        """What holds the last step. It is made where nothing stands, but for a thing with a UId and for a line that only takes away."""
        node = self.root
        for number, (step, following) in enumerate(zip(path, (*path[1:], None)), 1):
            if isinstance(step, tuple) is not (Key.ORDER in node):
                if Key.REST in node:
                    self.why.append(f"{_words(path)}: one line takes it for a list, and another one for one thing")
                return None
            if isinstance(step, tuple) and (_again(step[0]),) in node:
                self.why.append(f"{_words(path)}: it is there twice, and a line names one of them")
            if following is None:
                return node
            there = node.get(step)
            if there is None and Key.REST in node:
                there = node[step] = _nothing_of(following, True)
            elif there in (None, Mark.GONE):
                if isinstance(step, tuple) or operation == "-":
                    return None
                there = node[step] = _nothing_of(following, False)
            elif not isinstance(there, dict):
                if isinstance(following, tuple) and there.startswith("["):
                    self.why.append(f"{_words(path)}: a list in which not everything has a UId")
                return None
            if operation != "-":
                _is_made(there, path[:number])
            node = there

    @staticmethod
    def _take_away(node: dict, last: str | tuple | Key) -> bool:
        there = node.pop(last, None)
        if isinstance(last, tuple):
            if there is Mark.GONE or there is None and Key.REST not in node:
                node |= {last: there} if there else {}
                return False
            node[Key.ORDER] = tuple(one for one in node[Key.ORDER] if one not in (last[0], if_missing(last[0])))
        if Key.REST in node and not (isinstance(there, dict) and Key.NEW in there):  # what a copy brought is not in the base, and all else can be
            node[last] = Mark.GONE
        return True

    def _put_in_order(self, node: dict, last: str | Key, uids: list[str]) -> bool:
        there = node.get(last)
        if there is None and Key.REST in node:
            there = node[last] = _nothing_of((None,), True)
        if not isinstance(there, dict) or Key.ORDER not in there:
            return False
        if len({*uids}) != len(uids):
            self.why.append(f"{last}: an order names one thing twice")
        uids = [one for uid in dict.fromkeys(uids) for one in _each(uid, there)]  # what is there twice stands there twice, side by side
        first = [uid for uid in uids if there.get((uid,), None if Key.REST in there else Mark.GONE) is not Mark.GONE]
        named = {*uids}
        there[Key.ORDER] = (*first, *(one for one in there[Key.ORDER] if one is None or one.removeprefix("?") not in named))
        return True

    def _set_thing(self, node: dict, uid: str, value: dict, path: Path) -> bool:
        """In its place where it is there, at the end where it is not. Where nobody knows, the order says so."""
        if self._uid_of(value, path) != uid:
            self.why.append(f"{_words(path)}: another thing in its place")
            return True
        there = node.get((uid,), None if Key.REST in node else Mark.NOTHING)
        if not isinstance(there, dict) or Key.REST in there:
            place = uid if there in (Mark.GONE, Mark.NOTHING) else if_missing(uid)
            node[Key.ORDER] = (*(one for one in node[Key.ORDER] if one != place), place)
        is_new = there is Mark.NOTHING or isinstance(there, dict) and Key.NEW in there
        node[(uid,)] = self._thing(value, path) | ({Key.NEW: True} if is_new else {})
        return True

    def _add(self, things: dict, value: dict, path: Path) -> bool:
        """`+`: it is new, so the base does not have it, if nobody took it away before. When two copies bring the same one, it is there twice, as the lines say."""
        uid = self._uid_of(value, path)
        while isinstance(there := things.get((uid,)), dict):
            if Key.NEW not in there:
                self.why.append(f"{_words(path)} {uid}: a line names it before another one brings it")
            uid = _again(uid)
        things[(uid,)] = self._thing(value, (*path, (uid,))) | ({} if there is Mark.GONE else {Key.NEW: True})
        things[Key.ORDER] = (*(one for one in things[Key.ORDER] if one not in (uid, if_missing(uid))), uid)
        return True

    def _uid_of(self, value: dict, path: Path) -> str:
        if not isinstance(uid := value.get("UId"), str):
            self.why.append(f"{_words(path)}: a UId that is no text, or none")
        return str(uid).lower()

    def _thing(self, value: dict, path: Path) -> dict:
        return {key: one for key, one in self._known(value, path).items() if key != "UId"}  # it stands under it

    def _owned(self, maker: object, path: Path) -> str:
        """Does it belong to the copy, or to the event process, the line stands in? Of a process nobody here names only the name can be kept."""
        owner = self.process if path[0] == "EG1" else self.copy.uid
        if path[0] == "EG1" and not self.copy.process and len(self.processes) > 1:
            self.why.append(f"{_words(path)}: {NO_PROCESS}")
        return leaf(str(maker).lower() == owner) if owner else leaf(str(maker).lower())

    def _known(self, value: object, path: Path) -> dict | str:
        """All of it, as it stands in a tree."""
        if isinstance(value, dict):
            is_made = "A3" in value and _shape((*path, "A3")) in _MADE_BY
            found = {key: self._known(one, (*path, key)) for key, one in value.items() if not self._is_left_out((*path, key)) and not (key == "A3" and is_made) and not (one is False and _is_routine((*path, key)))}
            return found | ({Key.OWNED: self._owned(value["A3"], path)} if is_made else {})
        if isinstance(value, list) and all(isinstance(one, dict) and "UId" in one for one in value):
            uids = [self._uid_of(one, path) for one in value]
            if len({*uids}) != len(uids):
                self.why.append(f"{_words(path)}: two things of one list have one UId")
            return {Key.ORDER: tuple(uids)} | {(uid,): self._thing(one, (*path, (uid,))) | {Key.NEW: True} for uid, one in zip(uids, value)}
        return leaf(value)


def _nothing_of(following: object, is_open: bool) -> dict:
    """A list or one thing, by what is looked for in it. Open: what it has is the base's, if it has any."""
    return ({Key.REST: True} if is_open else {}) | ({Key.ORDER: (None,) if is_open else ()} if isinstance(following, tuple) else {})


def _is_made(there: dict, path: Path) -> None:
    """Something is set in it, so then it is there, whatever its base has."""
    if Key.REST in there and not isinstance(path[-1], tuple) and _shape(path) not in _LISTS:
        there[Key.MADE] = leaf(True)


def _again(uid: str) -> str:
    return f"{uid} again"


def _each(uid: str, things: dict) -> list[str]:
    return [uid, *(_each(_again(uid), things) if (_again(uid),) in things else [])]


def _shape(path: Path) -> str:
    return ".".join("[]" if isinstance(step, tuple) else step for step in path)


def _is_routine(path: Path) -> bool:
    """Off and not there are the same: the change log of a column, a virtual object, the events that are raised. The designer writes them, and takes them from the parent when they are off."""
    return bool(re.fullmatch(r"D2\.\[\]\.E16|D1|D20\.FA\d+", _shape(path)))


def _is_dropped(operation: str, path: Path) -> bool:
    """What the platform leaves out of every copy but the last of the whole row, parents and child together (MG-13, MG-34, MG-38)."""
    return operation == "+" and path[0] == "EG1" and path[-1] == "C2" or operation == "-" and len(path) == 2 and path[0] == "D20" and path[1].startswith("FA")


def _words(path: Path) -> str:
    return ".".join(step[0] if isinstance(step, tuple) else str(step) for step in path)


def _process(said: object) -> str:
    return str(_tree(said, "EG1").get("UId") or "").lower()


def _tree(said: object, what: str) -> dict:
    if not isinstance(said, dict):
        raise ValueError(f"{what} is no object")
    return said


def _lines(text: str) -> list[str]:
    return sorted(line.rstrip() for line in text.split("\n") if line.strip())


def _json(text: str) -> object:
    def once(pairs: list[tuple[str, object]]) -> dict:
        found = dict(pairs)
        if len(found) != len(pairs):
            raise ValueError("a key stands twice in one place")
        return found

    return json.loads(text, object_pairs_hook=once)
