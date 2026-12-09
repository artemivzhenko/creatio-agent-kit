#!/usr/bin/env python3
"""
The application manifest of a task: validate it in one pass, scaffold the five layers and the application, apply the spec rows.
The manifest is `<task>/application.toon` (S69-T03); nothing is written before `validate` says ok.

    python spec.py validate <task folder> [--project <project.json>] [-e <env>]    every finding `<file>:<row> <kind> <text>`, exit 1; or `ok: N files, M schemas, K tests`
    python spec.py scaffold <task folder> [--project <project.json>] [-e <env>] [--dry-run]   workspace, architecture.json, packages, Files/app-descriptor.json
    python spec.py apply    <task folder> [--project <project.json>] [-e <env>] [--dry-run]   the spec rows in order through their toolkits; the first stop writes nothing
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from creatio_schemas import spec  # noqa: E402
from creatio_schemas.cli import CommandLine  # noqa: E402


def _verb(function):
    def handler(_, a) -> int:
        options = {"dry_run": a.dry_run} if hasattr(a, "dry_run") else {}
        lines, code = function(a.task, a.project, a.env, **options)
        print("\n".join(lines))
        return code
    return handler


def build_cli() -> CommandLine:
    c = CommandLine(__doc__, "task")
    for name, function, help, writes in (
            ("validate", spec.validate, "one pass over the manifest: files, DSL dry runs, the layer gate, the locks, AC coverage, ownership", False),
            ("scaffold", spec.scaffold, "the workspace, architecture.json, the packages per level and the application descriptor", True),
            ("apply", spec.apply, "the spec rows in order through their toolkits; the first stop writes nothing", True)):
        p = c.command(name, _verb(function), help, target=False)
        p.add_argument("task", help="the task folder that holds application.toon")
        p.add_argument("--project", help="project.json (default: the first one in the task folder or above it)")
        p.add_argument("-e", "--env", help="clio environment: lookups of a process or rules file, a platform dependency's UId")
        if writes:
            p.add_argument("--dry-run", action="store_true", help="print what would be written, write nothing")
    return c


def main(argv=None) -> int:
    return build_cli().run(sys.argv[1:] if argv is None else argv, lambda a: None)


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # S33-T09: a Cyrillic caption must not need PYTHONIOENCODING
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    sys.exit(main())
