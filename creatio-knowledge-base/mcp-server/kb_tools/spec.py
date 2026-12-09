"""The spec family: a task's specification validated, scaffolded and applied."""

from __future__ import annotations


import server


def _spec(verb: str, task: str, project: str, env: str, **options) -> str:
    server._tools_path()
    from creatio_schemas import spec as _spec_lib
    try:
        lines, code = getattr(_spec_lib, verb)(task, project or None, env or None, **options)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {type(e).__name__}: {e.args[0] if e.args else e}"
    return "\n".join(lines + [f"exit code {code}"])


def spec_validate(task: str, project: str = "", env: str = "") -> str:
    """Package specification: validate - one pass over a task's application.toon before any file is written.
    The manifest (`<task>/application.toon`: application, packages per level, requirements with AC ids, spec files with
    their package, contracts, tests) is read with every file it names; every spec row (objects, rules, processes .toon, a
    .pages script) runs in a scratch copy of the workspace; the layer gate runs over the result; the schemas.json locks of
    the other active tasks, AC coverage (every requirement has an AC id, every AC a test row or tier unit/probe in plan.md)
    and ownership (one row per file, one file per schema) are checked. One `<file>:<row> <kind> <text>` line per finding
    (kinds: manifest, missing, dry-run, arch, level, lock, coverage, ownership), or `ok: N files, M schemas, K tests`.
    Writes nothing. `project`: project.json (default: the first one in the task folder or above it)."""
    return _spec("validate", task, project, env)


def spec_scaffold(task: str, project: str = "", env: str = "", dry_run: bool = False) -> str:
    """Package specification: scaffold - the workspace, architecture.json, the five-layer packages and the application descriptor.
    From the manifest's packages block: `clio create-workspace --empty` when the workspace has no .clio settings,
    architecture.json when missing, every missing package in level order (level 3 an assembly package, the others plain),
    and `Files/app-descriptor.json` in the application row's package - push-pkg of that package registers the application
    over every listed package. A package that exists is kept. A platform dependency's UId is read from `env` (default
    environment.clioName). Then push every package in one call: push_package("*", env, project=...)."""
    return _spec("scaffold", task, project, env, dry_run=dry_run)


def spec_apply(task: str, project: str = "", env: str = "", dry_run: bool = False) -> str:
    """Package specification: apply - the manifest's spec rows in order, each through its toolkit, into the row's package.
    The rows run in a scratch copy; the first stop ends the run and nothing is written; otherwise the changed files are
    copied into the workspace (`written: N file(s) in <packages>`). `dry_run` prints the plan and the files that would
    change. Run spec_validate first and spec_scaffold once; the push is the dev's next step."""
    return _spec("apply", task, project, env, dry_run=dry_run)
