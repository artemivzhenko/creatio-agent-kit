"""One apply from its beginning to its end, for the dry run and for the real one: the same way, and the dry run stops before the first file of a package is touched. Here alone something is published, and only what
the comparison of `comparing.py` has read and found equal, or different by a decision."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from typing import NamedTuple

from crt_ep.application.ports.changes import Changes, History, Kept, Objection, Refused, Saving, Why
from crt_ep.application.ports.contents import Contents
from crt_ep.domain.package.files import APPLICATION, TOOL, Builds, sort_of
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.state import Allowed

from .comparing import Answer, SchemaKey, compare, may_publish


class Proposal(NamedTuple):
    """What a plan makes of a workspace, and what the owner has said to it."""
    changes: Changes
    plan: str  # its digest
    allowed: Mapping[SchemaKey | NodeId, Iterable[Allowed]] | None = None
    is_together: bool = False
    may_gain: bool = False


class Outcome(NamedTuple):
    is_saved: bool = False
    is_back: bool = False
    objections: tuple[Objection, ...] = ()  # why it was not saved, or, of a dry run, why it would not be. What the comparison has against it is in `answer`
    answer: Answer | None = None
    lost: tuple[str, ...] = ()  # output of a build that goes, and that git does not have
    left: tuple[str, ...] = ()  # as in `Done`
    kept: tuple[str, ...] = ()


def apply(saving: Saving, history: History, make: Callable[[Contents], Proposal], plan: str = "", *, dry_run: bool = False, agreed: Collection[str] = ()) -> Outcome:
    """`make` is asked within, so what is changed is made of what is compared. `plan`: the digest that a dry run showed; "": none was. `agreed`: the paths git does not have as they are, which the user was shown and said yes to; any other one is an objection."""
    try:
        with saving.opened() as opened:
            proposal = make(opened.before)
            changes = Changes(dict(proposal.changes.write), dict(proposal.changes.rename), frozenset(proposal.changes.remove), frozenset(proposal.changes.emptied))  # nobody else has these
            if plan not in ("", proposal.plan):
                return Outcome(objections=(Objection(Why.OTHER_PLAN, (f"the dry run: {plan}", f"now: {proposal.plan}")),))
            if wrong := opened.wrong(changes):
                return Outcome(objections=wrong)
            files = {(node.package, path) for node, paths in opened.before.items().items() for path in paths} | {(package, "descriptor.json") for package in opened.before.packages()}
            kept = history.kept(changes.packages, changes.remove | (changes.write.keys() & files))
            built = {place for place in kept.missing if place in opened.before.built()}
            objections, lost = _of_git(kept._replace(missing=kept.missing - built), {*agreed}), tuple(sorted(map("/".join, built)))
            if objections and not dry_run:
                return Outcome(objections=objections, lost=lost)
            ready = opened.lay(changes)
            answer = compare(opened.before, ready, _moves(opened.before, ready, changes), proposal.allowed, emptied=changes.emptied, is_together=proposal.is_together, may_gain=proposal.may_gain)
            if dry_run or may_publish(answer):
                return Outcome(False, False, objections, answer, lost)
            return Outcome(True, False, (), answer, lost, *ready.publish(answer.seen, proposal.plan))
    except Refused as refused:
        return Outcome(objections=refused.objections)


def go_back(saving: Saving) -> Outcome:
    """From an apply that was cut off, without git: every file is where and what it was."""
    try:
        left, kept = saving.back()
        return Outcome(is_back=True, left=left, kept=kept)
    except Refused as refused:
        return Outcome(objections=refused.objections)


def joined(parts: Iterable[Changes]) -> Changes:
    """Those of several steps. `Refused` when two of them want one place."""
    write, rename, remove, emptied, twice = {}, {}, set(), set(), set()
    for part in parts:
        taken = {*write, *rename, *rename.values(), *remove}
        twice |= taken & {*part.write, *part.rename, *part.rename.values(), *part.remove}
        write, rename, remove, emptied = write | dict(part.write), rename | dict(part.rename), remove | part.remove, emptied | part.emptied
    if twice:
        raise Refused(Objection(Why.TWO_ROLES, tuple(sorted("/".join(place) for place in twice))))
    return Changes(write, rename, frozenset(remove), frozenset(emptied))


def _of_git(kept: Kept, agreed: set[str]) -> tuple[Objection, ...]:
    if kept.refused:
        return (Objection(Why.NO_GIT, (kept.refused,)),)
    new = {*kept.changed}
    missing = tuple(sorted(path for place in kept.missing if (path := "/".join(place)) not in new))
    asked = ((why, tuple(path for path in paths if path not in agreed)) for why, paths in ((Why.NOT_COMMITTED, kept.changed), (Why.HIDDEN, kept.hidden), (Why.NOT_KEPT, missing)))
    return tuple(Objection(why, paths) for why, paths in asked if paths)


def _moves(before: Contents, ready: Contents, changes: Changes) -> dict[NodeId, NodeId | None]:
    """Where an item is then, told by where its files go. None: all of it goes, and it is output of a build or only made the package one. Anything else that goes is not named, and so it is a difference."""
    home = {(node.package, path): node for node, files in ready.items().items() for path in files}
    built, found = before.built(), {}
    for node, files in before.items().items():
        places = [(node.package, path) for path in files]
        if target := next((changes.rename[place] for place in places if place in changes.rename), None):
            found[node] = home.get(target, node)
        elif all(place in changes.remove and (place in built or sort_of(place[1], Builds()) in (TOOL, APPLICATION)) for place in places):
            found[node] = None
    return found
