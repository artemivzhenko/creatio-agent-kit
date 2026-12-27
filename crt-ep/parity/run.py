#!/usr/bin/env python3
"""The same input through the current tree and through crt_ep: are the results the same?

    python crt-ep/parity/run.py [<case file>...]      default: every parity/case_*.py; exit 1 on any difference

A case file has a list `CASES`:

    from run import Case

    def current() -> bytes:
        from creatio_schemas import toon
        ...

    CASES = [Case("toon of the fixtures", current, new)]

Both calls return bytes. Each runs in a process of its own that has only its own tree on PYTHONPATH, so a case file imports a tree
inside the call, never at its top. The bytes must be equal. A case whose results may differ in order or in generated identifiers
gives `facts`, a function of both results that returns the first difference in words, or "" when they say the same. `remove` names
the RULES that take a time stamp out of both results before they are compared; a stamp no rule names is a difference. `bridged` gives the new
side the current tree as well, behind its own: only for a case of what still reads through `crt_ep/infrastructure/legacy`.
"""

from __future__ import annotations

import os
import re
import runpy
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
TREES = {"current": HERE.parents[1] / "creatio-knowledge-base" / "no-code" / "tools", "new": HERE.parent}
AROUND = 40  # bytes shown on each side of the first difference

# name -> (what is removed, what stays); a rule names the field that holds the time
RULES = {"index built": (re.compile(rb'("built": ")\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(")'), rb"\1\2")}


@dataclass(frozen=True)
class Case:
    name: str
    current: Callable[[], bytes]
    new: Callable[[], bytes]
    facts: Callable[[bytes, bytes], str] | None = None
    remove: tuple[str, ...] = ()
    bridged: bool = False


def cases_of(path: Path) -> dict[str, Case]:
    cases = runpy.run_path(str(path))["CASES"]
    named = {case.name: case for case in cases}
    if len(named) != len(cases):
        raise ValueError(f"{path}: two cases have one name")
    return named


def run_side(side: str, path: Path, name: str, trees: tuple[str, ...]) -> bytes:
    """The result of one call, from a new process; its own prints do not mix with it."""
    with tempfile.TemporaryDirectory() as folder:
        result = Path(folder) / "result"
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(TREES[tree]) for tree in trees), PYTHONUTF8="1")
        done = subprocess.run([sys.executable, __file__, "--side", side, str(path), name, str(result)], env=env, cwd=folder,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            raise RuntimeError(f"the {side} side failed:\n{done.stderr.strip()}")
        return result.read_bytes()


def difference(case: Case, current: bytes, new: bytes) -> str:
    """"" when the case holds, else the first difference."""
    for name in case.remove:
        pattern, rest = RULES[name]
        current, new = pattern.sub(rest, current), pattern.sub(rest, new)
    if case.facts:
        return case.facts(current, new)
    if current == new:
        return ""
    at = next((i for i, (a, b) in enumerate(zip(current, new)) if a != b), min(len(current), len(new)))
    start, line = max(0, at - AROUND), current.count(b"\n", 0, at) + 1
    return (f"first difference at byte {at}, line {line} (current {len(current)} bytes, new {len(new)})\n"
            f"  current {current[start:at + AROUND]!r}\n  new     {new[start:at + AROUND]!r}")


def main(argv: list[str]) -> int:
    if argv[:1] == ["--side"]:
        side, path, name, result = argv[1:]
        Path(result).write_bytes(getattr(cases_of(Path(path))[name], side)())
        return 0
    paths = [Path(arg).resolve() for arg in argv] or sorted(HERE.glob("case_*.py"))
    ok = fail = 0
    for path in paths:
        for case in cases_of(path).values():
            try:
                trees = ("new", "current") if case.bridged else ("new",)
                problem = difference(case, run_side("current", path, case.name, ("current",)), run_side("new", path, case.name, trees))
            except Exception as error:  # one broken case must not stop the others
                problem = f"{type(error).__name__}: {error}"
            ok, fail = ok + (not problem), fail + bool(problem)
            print(f"FAIL  {case.name}: {problem}" if problem else f"ok    {case.name}", flush=True)
    print(f"parity: ok {ok}, fail {fail}")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
