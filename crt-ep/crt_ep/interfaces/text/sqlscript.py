"""A SQL script in words."""

from __future__ import annotations

from crt_ep.domain.schema.rules import Problem
from crt_ep.domain.sqlscript.model import SqlScript

from .problems import problem_line


def describe(script: SqlScript, problems: list[Problem]) -> str:
    lines = [f"{script.name}: {script.engine}, {script.install_type}, backward compatible={script.backward_compatible}, "
             f"{len(script.body.splitlines())} line(s), uid={script.uid}"]
    if script.depends_on:
        lines.append("  runs after: " + ", ".join(needed.name for needed in script.depends_on))
    if problems:
        lines += ["  problems:", *(f"    - {problem_line(problem)}" for problem in problems)]
    return "\n".join(lines)
