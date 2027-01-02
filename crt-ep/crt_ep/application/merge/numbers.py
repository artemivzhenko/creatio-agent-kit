"""How much a plan is, counted in the plan alone. Every item is counted once: what stays and what moves is easy, the rest is what somebody has to do."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

from crt_ep.domain.package.files import BUILT, TOOL, builds_of, sort_of
from crt_ep.domain.package.levels import LOWER

from .plan import HOMELESS, ONE_PATH, WAITS, Fold, Move, Plan, Remove, Split


class Row(NamedTuple):
    """One package then. `has`: its items today. `then`: what there is when all is put together. `gets`: what of that was not in it. `leaves`: what of today is not in it any more."""
    package: str
    level: int | None
    has: int
    gets: int
    then: int
    leaves: int
    is_new: bool


@dataclass(frozen=True)
class Numbers:
    items: int
    stay: int
    move: int  # as they are
    meet: int  # of these at least a part becomes one with another copy
    become: int  # and this many is what they become
    parted: int  # objects of which a part goes elsewhere and meets nobody
    homeless: int
    folds: Mapping[str, int]  # by kind
    up: int  # objects with a part that goes up
    new_above: int  # for which a copy has to be made there
    down: int
    rows: tuple[Row, ...]
    gone: int
    built: int  # files that go with their package: of a build
    tools: int  # and those that tools make
    bindings: int  # names two packages use
    texts: int  # folders of texts that meet another one, or the schema they belong to


def numbers(plan: Plan) -> Numbers:
    homeless = {one.about[0] for one in plan.findings if one.what in HOMELESS and one.about[0] not in plan.parts}
    folds, splits = ([step for step in plan.steps if isinstance(step, sort)] for sort in (Fold, Split))
    folded = {part for step in folds for part in step.parts}
    meet = {part.node for part in folded}
    parted = {step.part.node for step in splits} - meet
    move = {step.item for step in plan.steps if isinstance(step, Move)} - meet - parted
    then, own = Counter(step.to for step in folds), Counter(step.to for step in folds if any(part.node.package == step.to for part in step.parts))
    for node, parts in plan.parts.items():
        for part in parts:
            if part.package and part not in folded:
                then[part.package] += 1
                own[part.package] += node.package == part.package
    alone = Counter(node.package for node in homeless)
    has = Counter(node.package for node in plan.parts) + alone
    left = Counter(node.package for node, parts in plan.parts.items() if all(part.package != node.package for part in parts))
    rows = [Row(name, plan.levels.number.get(name), has[name], then[name] - own[name], then[name] + alone[name], left[name], name not in plan.today) for name in plan.packages]
    meeting = [any(node.collection == "Data" for node in one.about) for one in plan.findings if one.what == ONE_PATH and one.weight == WAITS]
    files = [sort_of(path, builds) for step in plan.steps if isinstance(step, Remove) for builds in [builds_of(step.files)] for path in step.files]
    up = [step for step in splits if step.part.role != LOWER]
    return Numbers(len(plan.parts) + len(homeless), len(plan.parts) - len(meet) - len(parted) - len(move), len(move), len(meet), len(folds), len(parted), len(homeless), Counter(step.kind for step in folds),
                   len(up), sum(step.is_new for step in up), len(splits) - len(up), tuple(sorted(rows, key=lambda row: (row.level or 99, row.package))), len({*plan.today} - {*plan.packages}),
                   files.count(BUILT), files.count(TOOL), sum(meeting), len(meeting) - sum(meeting))
