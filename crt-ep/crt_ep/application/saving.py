"""Check a changed model before previewing or saving it."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from crt_ep.application.ports.schemas import Opened
from crt_ep.domain.schema.rules import Problem, errors


@dataclass(frozen=True)
class Result:
    problems: list[Problem]
    diff: str
    paths: list[str]


def finish[Model](opened: Opened[Model], check: Callable[[Model], list[Problem]], now: datetime, dry_run: bool) -> Result:
    problems = check(opened.model)
    if errors(problems):
        return Result(problems, "", [])
    if dry_run:
        return Result(problems, opened.diff(now), [])
    return Result(problems, "", opened.save(now))
