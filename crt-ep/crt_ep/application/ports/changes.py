"""Many files of many packages saved as one: what is to be changed, what speaks against it, and what an apply asks of the disk and of git."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from contextlib import AbstractContextManager
from enum import Enum
from typing import NamedTuple, Protocol

from .contents import Contents, Place

type Digests = Mapping[Place, str | OSError]  # of every file that was read, or why it could not be


class Changes(NamedTuple):
    """A place has one role. A file that stays as it is is renamed and not written; one that is written can be there already."""
    write: Mapping[Place, bytes]
    rename: Mapping[Place, Place]  # from -> to
    remove: frozenset[Place]
    emptied: frozenset[str] = frozenset()  # packages that are to go: any other one that is not there then is a difference

    @property
    def packages(self) -> frozenset[str]:
        return frozenset(package for package, _ in (*self.write, *self.rename, *self.rename.values(), *self.remove))


class Why(Enum):
    """What speaks against it; the text of each is in `interfaces/text/applying.py`."""
    SYSTEM = "only on Windows"
    RUNS = "another apply runs"
    CUT_OFF = "an apply was cut off"
    OF_ANOTHER = "a merge was cut off that nobody here can take back"
    ORPHANED = "files of an apply whose journal is gone or cannot be read"
    NOT_CUT_OFF = "no apply was cut off"
    OTHER_PLAN = "the plan is another one"
    TWO_ROLES = "one place, two roles"
    THERE = "something is there"
    NOT_THERE = "nothing is there"
    NAME = "no name for a file"
    TOO_LONG = "the path is too long"
    OTHER_DISK = "it lies on another disk"
    NO_GIT = "git cannot answer"
    NOT_COMMITTED = "not as in the last commit"
    HIDDEN = "git was told not to look"
    NOT_KEPT = "git does not have it"
    NOT_COMPARED = "the comparison did not read it"
    CHANGED = "it is another one than it was"
    HELD = "another program has it open"
    ERROR = "an error"
    IN_THE_WAY = "it is not what an apply left here"


class Objection(NamedTuple):
    why: Why
    about: tuple[str, ...] = ()  # paths from the workspace, or lines


class Refused(ValueError):
    def __init__(self, *objections: Objection):
        super().__init__("; ".join(f"{one.why.value}: {', '.join(one.about)}" for one in objections))
        self.objections = objections


class Done(NamedTuple):
    """What is to be known when it is done."""
    left: tuple[str, ...] = ()  # what could not be taken away, for another program has it: folders that are empty now, and the mark
    kept: tuple[str, ...] = ()  # `where it was -> where it lies now`: of an apply what went or was written over, of going back what somebody wrote in the last moment. The next apply takes it away


class Ready(Contents, Protocol):
    """The workspace as it is then: the disk, with what lies ready on top."""

    def publish(self, seen: tuple[Digests, Digests], plan: str) -> Done:
        """`seen`: what the comparison read, before and then; nothing is touched that is not in there, but for output of a build that goes, or that is another one by now. `Refused`: with `CUT_OFF` among its reasons it ended in the middle, and it can be taken back."""
        ...


class Opened(Protocol):
    """One apply, and no other one beside it."""
    before: Contents

    def wrong(self, changes: Changes) -> tuple[Objection, ...]:
        """What cannot be done with these files on this disk."""
        ...

    def lay(self, changes: Changes) -> Ready:
        """Nothing of the packages is touched."""
        ...


class Saving(Protocol):
    def opened(self) -> AbstractContextManager[Opened]:
        """`Refused` when another one runs, or one was cut off."""
        ...

    def back(self) -> Done:
        """Take back the one that was cut off: every file it touched is where and what it was. It can be cut off itself and called again. `Refused`: it is not, and can be called again."""
        ...


class Kept(NamedTuple):
    """What git says of the packages of an apply. It is the way back from one that was carried out and is not wanted."""
    refused: str = ""  # its own words when it cannot answer; then nothing else is known
    changed: tuple[str, ...] = ()  # not as in the last commit, or new
    hidden: tuple[str, ...] = ()  # git was told not to look if they are
    missing: frozenset[Place] = frozenset()  # of what is asked for: git does not know it


class History(Protocol):
    def kept(self, packages: Collection[str], taken: Collection[Place]) -> Kept:
        """`taken`: what goes, or is written over. It only reads."""
        ...
