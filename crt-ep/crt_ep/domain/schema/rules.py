"""What a check gives back, and the rules that several kinds share. A kind says in its own words what a broken rule means for it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .captions import Captions, caption_of
from .constants import ALL_DATA_VALUE_TYPES
from .identity import Identity, is_uid
from .names import is_name


@dataclass(frozen=True)
class Problem:
    """One broken rule. An advisory one is worth reading and stops nothing."""
    text: str
    advisory: bool = False


def errors(problems: Iterable[Problem]) -> list[Problem]:
    return [problem for problem in problems if not problem.advisory]


def check_identity(name: str, said: Identity) -> list[Problem]:
    """`name` is that of the folder, which finds the files; `said` is what the descriptor says. The two are one name."""
    problems = [] if is_name(name) else [Problem(f"{name!r} is not a valid name")]
    if said.name != name:
        problems.append(Problem(f"the folder is {name} and the descriptor says {said.name}"))
    return problems if is_uid(said.uid) else [*problems, Problem(f"{said.uid!r} is not a UId")]


def check_uid_unchanged(before: str, after: str) -> list[Problem]:
    """The UId never changes, a rename keeps it. Every save asks this, no use case has to."""
    return [] if before.lower() == after.lower() else [Problem(f"the UId changed from {before} to {after}")]


def repeated(names: Iterable[str]) -> list[str]:
    """The names that stand more than once, in the order of the alphabet; whoever ignores case hands in lower case."""
    return sorted(name for name, times in Counter(names).items() if times > 1)


def without_caption(captions: Captions, keys: Iterable[str], culture: str = "en-US") -> list[str]:
    return [key for key in keys if not caption_of(captions, key, culture)]


def is_known_type(uid: str | None) -> bool:
    return uid in ALL_DATA_VALUE_TYPES


def is_at_least(version: str, major: int, minor: int) -> bool:
    """A schema's version against a release: `is_at_least("8.2.3.1351", 8, 3)` is False."""
    return tuple(int(part) for part in version.split(".")[:2]) >= (major, minor)
