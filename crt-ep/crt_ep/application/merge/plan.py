"""What a map makes of a workspace, as values: steps, and what stands against them. It says everything a page shows, and writes nothing. It is made in `making.py`.

Every item and every file that leaves its package has a step. One that has none stays, and a finding says why when it should not.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

from crt_ep.domain.package.levels import NO_SITE, OUTSIDE, TOGETHER, Levels, Part
from crt_ep.domain.package.regroup import Need, Places
from crt_ep.domain.schema.identity import NodeId, Reference, path_of
from crt_ep.domain.schema.layers import CHAIN, NO_BASE, NO_ORDER, ONE_UID, OTHER_MANAGER, SEVERAL_OWN
from crt_ep.shared.text import digest

STOPS, DECIDE, WAITS, KNOW = WEIGHTS = ("stops", "decide", "waits", "know")
# Every word a finding can be, in the order of a page. What is not here cannot be said (`Plan` sorts by it), and each has its text in `interfaces/text/merge.py`.
WITHHELD, NO_GRAPH, UNREADABLE, NOBODY, HALF_READ, UNCLEAR_OBJECT = "withheld", "no-graph", "unreadable", "says-nobody", "half-read", "unclear-object"
NO_RULE, NO_PLACE, NO_PLACE_ABOVE = "no-rule", "no-place", "no-place-above"
LEVEL_1_NEEDS, CIRCLE, UPWARD, GONE_ONE, FROM_OUTSIDE, TWO_OF_ONE_NAME = "level-1-needs", "circle", "upward", "needs-a-gone-one", "name-from-outside", "two-of-one-name"
ORDER_CHANGES, AMBIGUOUS, UNKNOWN_DEFAULT, ONE_PATH, CANNOT_FOLD = "order", "unclear", "unknown-default", "one-path", "cannot-fold"
SEVERAL_PROJECTS, UNREADABLE_PROJECT, PROJECT_NAMES = "several-projects", "unreadable-project", "project-names"
SEES_LESS, SEES_MORE, APPLICATION_GOES, NOT_EMPTIED = "sees-less", "sees-more", "application", "not-emptied"
MISSING_TODAY, MAYBE_UPWARD, UNKNOWN_PAGE, COMPUTED, NOT_HERE = "missing-today", "maybe-upward", "unknown-page", "computed", "not-here"
HOMELESS = frozenset({UNREADABLE, NOBODY, NO_RULE, NO_PLACE})  # said of an item that has no place
FINDINGS = (WITHHELD, NO_GRAPH, LEVEL_1_NEEDS, CIRCLE, UPWARD, GONE_ONE, FROM_OUTSIDE, TWO_OF_ONE_NAME, ORDER_CHANGES, SEVERAL_OWN, NO_BASE, CHAIN, OTHER_MANAGER, ONE_UID, UNREADABLE, NOBODY, HALF_READ,
            UNCLEAR_OBJECT, NO_RULE, NO_PLACE, NO_PLACE_ABOVE, AMBIGUOUS, UNKNOWN_DEFAULT, ONE_PATH, CANNOT_FOLD, SEVERAL_PROJECTS, UNREADABLE_PROJECT, TOGETHER, SEES_LESS, SEES_MORE, OUTSIDE, NO_SITE,
            NO_ORDER, PROJECT_NAMES, MISSING_TODAY, MAYBE_UPWARD, UNKNOWN_PAGE, COMPUTED, NOT_HERE, NOT_EMPTIED, APPLICATION_GOES)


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
    part: Part  # its role says which way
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


type About = NodeId | Part | Reference | str  # an item or a file; a part of one; a package that is not here; the name of one that is, or a word


class Finding(NamedTuple):
    what: str  # one of `FINDINGS`
    weight: str
    about: tuple[About, ...]
    needs: tuple[Need, ...] = ()


@dataclass(frozen=True)
class Plan:
    levels: Levels
    parts: Places  # of every item that has a place then, also of those that stay
    today: tuple[str, ...]  # the packages that are there now
    packages: tuple[str, ...]  # and those that are there then
    steps: tuple[Step, ...]
    findings: tuple[Finding, ...]
    needs: tuple[Need, ...]  # all sure ones, those inside one package as well: what has to go along when an item goes elsewhere (`goes_down`)

    @property
    def digest(self) -> str:
        """Of all that is done and said. Not of the disk: a file that changes none of this changes nothing here, and so does a need inside one package."""
        levels = self.levels
        return digest(plain([levels.number, levels.rules, levels.needs, levels.packages, levels.items, levels.said, self.parts, self.today, self.packages, self.steps, self.findings]))


def plain(said):
    if isinstance(said, NodeId):
        return path_of(said)
    if isinstance(said, Reference):
        return [said.uid, said.name]
    if isinstance(said, Mapping):
        return sorted([plain(key), plain(value)] for key, value in said.items())
    if isinstance(said, tuple | list):
        return [type(said).__name__, *map(plain, said)]
    return said
