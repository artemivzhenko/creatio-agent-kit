"""What the copies of a schema make of it, seen from one place: its state. And the one function that says if two of them are the same.

**No base is ever read.** Most of what is replaced stands on a schema that is not in the workspace. So a state holds what the copies set, what they take away, and what they leave as their base has it.
What follows: `equal` is equal over every base these lines can stand on. And where one side says something and the other leaves it to the base, nobody here knows if that is a difference: `not known`, and that stops as well.

A state is a tree. A list of things that have a UId has each under `(uid,)`, and their order beside them. A value is its JSON text, for Python takes 1 and true for one.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple

EQUAL, BY_DECISION, DIFFERENT, NOT_KNOWN = "equal", "different by decision", "different", "not known"


class Mark(Enum):
    """In the place of a value."""
    GONE = "taken away"
    BASE = "as its base has it"
    NOTHING = "nothing"


class Key(Enum):
    """Beside the keys of a tree."""
    REST = "the rest is as the base has it"
    NEW = "a copy brings it, so the base does not have it"
    OWNED = "belongs to the copy that brings it"
    ORDER = "order"
    PLACE = "its neighbours in the order"
    MADE = "a copy sets something in it, so it is there, if with nothing in it"


type Path = tuple[str | tuple[str] | Key, ...]
type Said = dict | str | tuple | Mark  # what stands at a path; a tuple is an order, and None in it stands for all the base has


class Reason(NamedTuple):
    """Why something is not known."""
    text: str
    on: object = None  # everything it hangs on, as a value: when the other side has the same reason, and it hangs on the same, then it is as open as it was. None: nobody can say what that is


@dataclass(frozen=True)
class State:
    says: dict  # a tree for each sort of content
    why: tuple[Reason, ...] = ()  # what is not known of it


class Difference(NamedTuple):
    path: Path
    before: Said
    after: Said

    @property
    def is_sure(self) -> bool:
        return Mark.BASE not in (self.before, self.after)

    @property
    def is_more(self) -> bool:
        """A whole thing that was not there: the schema, one with a UId, a text or a file. A value that is another one is not more."""
        return self.before is Mark.NOTHING and (not self.path or isinstance(self.path[-1], tuple) or self.path[0] in ("texts", "files"))


class Allowed(NamedTuple):
    """One difference, as it was when somebody allowed it: when any of it is another one, it is not allowed."""
    view: str  # a package; "": the whole
    path: Path
    before: Said
    after: Said
    by: str


class Verdict(NamedTuple):
    word: str
    differences: tuple[tuple[str, Difference], ...]  # each with its view, all of them
    left: tuple[tuple[str, Difference], ...]  # those nothing allows
    reasons: tuple[str, ...]  # why it is not known


def leaf(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def differences(before: State | None, after: State | None) -> tuple[Difference, ...]:
    """None: nobody here sees it."""
    if before is None or after is None:
        return () if before is after else (Difference((), before.says if before else Mark.NOTHING, after.says if after else Mark.NOTHING),)
    found: list[Difference] = []
    _compare((), before.says, after.says, found)
    return tuple(found)


def _compare(path: Path, before: Said, after: Said, found: list[Difference]) -> None:
    gone = (Mark.GONE, Mark.NOTHING)
    if before == after or before in gone and after in gone:
        return
    one, other = _tree_of(before, after), _tree_of(after, before)
    if isinstance(one, dict) and isinstance(other, dict) and (Key.ORDER in one) is (Key.ORDER in other):
        places = [{uid: at for at, uid in enumerate(tree.get(Key.ORDER, ()))} for tree in (one, other)]
        so_far = len(found)
        for key in sorted((one.keys() | other.keys()) - {Key.REST, Key.NEW, Key.ORDER, Key.MADE}, key=str):
            sides = [_placed(tree, key, at) if isinstance(key, tuple) and key not in beside else tree.get(key, _unsaid(tree)) for tree, beside, at in ((one, other, places[0]), (other, one, places[1]))]
            _compare((*path, key), *sides, found)
        orders = _order(one, other), _order(other, one)
        found += [Difference((*path, Key.ORDER), *orders)] * (orders[0] != orders[1])
        if (Key.REST in one) is not (Key.REST in other):  # a base can have more, and only one of them keeps it
            found.append(Difference((*path, Key.REST), *(Mark.BASE if Key.REST in tree else Mark.NOTHING for tree in (one, other))))
        if len(found) == so_far and (Key.MADE in one) is not (Key.MADE in other):  # empty then in one of them, and in the other not there, if the base has none
            found.append(Difference((*path, Key.MADE), *(tree.get(Key.MADE, Mark.BASE) for tree in (one, other))))
    else:
        found.append(Difference(path, one, other))


def _tree_of(side: Said, beside: Said) -> Said:
    """What is left to the base is a tree of which nothing is said, where the other side says a part of it; and nothing, where the other side brings the whole thing: then the base does not have it."""
    if side is Mark.BASE and isinstance(beside, dict):
        return {Key.REST: True} | ({Key.ORDER: (None,)} if Key.ORDER in beside else {}) if Key.REST in beside else Mark.NOTHING if Key.NEW in beside else side
    return side


def _unsaid(tree: dict) -> Mark:
    return Mark.BASE if Key.REST in tree else Mark.NOTHING


def if_missing(uid: str) -> str:
    """In an order: here it stands when the base does not have it; else where it stood."""
    return f"?{uid}"


def _placed(tree: dict, key: tuple, places: Mapping[str | None, int]) -> Said:
    """A thing only this side says, with its neighbours: who allows it allows it there."""
    said, order = tree[key], tree[Key.ORDER]
    if not isinstance(said, dict) or Key.NEW not in said:
        return said
    at = places[key[0]]
    return said | {Key.PLACE: (*order[max(at - 1, 0) : at], "", *order[at + 1 : at + 2])}


def _order(tree: dict, beside: dict) -> tuple:
    """Without what only this side brings: that is a difference for itself, and no other order."""
    return tuple(uid for uid in tree.get(Key.ORDER, ()) if (uid,) in beside or not (isinstance(tree.get((uid,)), dict) and Key.NEW in tree[(uid,)]))


def judge(views: Iterable[tuple[tuple[str, ...], State | None, State | None]], allowed: Iterable[Allowed] = (), *, is_together: bool = False, may_gain: bool = False) -> Verdict:
    """The one place of the four words. `views`: (the packages that see it so; none: the whole), before and after. `is_together`: the packages are always installed together, so what a single one sees is
    told and stops nothing. `may_gain`: one may see more than it did. Neither says anything of the whole."""
    given = [(one.view, Difference(one.path, one.before, one.after)) for one in allowed]
    every, left, reasons = [], [], []
    for packages, before, after in views:
        found = differences(before, after)
        if not packages or not is_together:
            sides = [side.why if side else () for side in (before, after)]
            reasons += [one.text for mine, other in (sides, sides[::-1]) for one in mine if one.on is None or one not in other]
        for view in packages or ("",):
            every += [(view, one) for one in found]
            left += [(view, one) for one in found if not (view and (is_together or may_gain and one.is_more) or (view, one) in given)]
    word = DIFFERENT if any(one.is_sure for _, one in left) else NOT_KNOWN if left or reasons else BY_DECISION if every else EQUAL
    return Verdict(word, tuple(every), tuple(left), tuple(dict.fromkeys(reasons)))


def over(layers: Iterable[Mapping[str, Mapping[str, str]]]) -> dict[str, dict[str, str]]:
    """Texts by culture and key: the last copy that has one gives it."""
    found: dict[str, dict[str, str]] = {}
    for texts in layers:
        for culture, values in texts.items():
            found.setdefault(culture, {}).update(values)
    return found
