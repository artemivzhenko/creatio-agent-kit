"""A broken rule as a line; an advisory one starts with `warning: `."""

from __future__ import annotations

from crt_ep.domain.schema.rules import Problem


def problem_line(problem: Problem) -> str:
    return ("warning: " if problem.advisory else "") + problem.text
