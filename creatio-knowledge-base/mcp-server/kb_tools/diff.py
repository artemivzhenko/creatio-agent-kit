"""The diff family, with schema_layers: two states of a schema, a package or a site compared."""

from __future__ import annotations

from pathlib import Path

from creatio_schemas.describe import DEFAULT_LIMIT

import server


def env_diff(env: str = "", save: str = "", before: str = "", after: str = "", other: str = "", limit: int = DEFAULT_LIMIT) -> str:
    """Site state: save - capture a manifest; compare - show changes between manifests.
    What changed on a site between two moments, from clio's manifest. `save=<file.yaml>` with `env` runs `clio save-state`
    (features, settings, web services, packages with their schemas' hashes) and answers the file and the item count per
    section - save one before a push and one after. `before` + `after` (two such files) answers the differences grouped by
    section, one line per change (`+ item`, `- item`, `~ item key: was -> now`), or `no differences`. `other` with `env`
    runs `clio show-diff --source <env> --target <other>` (two environments now; clio compares environments, not files).
    Read-only: `apply-manifest` is not wrapped."""
    from creatio_schemas.describe import cut
    server._tools_path()
    from creatio_schemas import manifest
    try:
        if save.strip():
            if not env.strip():
                return "error: save needs env"
            return manifest.save_state(env.strip(), save.strip())
        if before.strip() and after.strip():
            lines = manifest.manifest_diff(before.strip(), after.strip())
        elif other.strip() and env.strip():
            lines = manifest.show_diff(env.strip(), other.strip())
        else:
            return "error: give env and save, or before and after, or env and other"
    except (OSError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return "\n".join(cut(lines, limit, "lines")) or "no differences"


def schema_diff(package: str, schemas: str = "", against: str = "", limit: int = DEFAULT_LIMIT) -> str:
    """Schema diff: compare - show changes against a package or revision.
    What did my edit change, in schema terms, before a push or a commit: the working copy against git HEAD
    (default), another revision, or a folder holding the package (a pulled copy of the
    environment). Per item the lines the describe layer prints: `+` added (a column, an
    element, a rule), `-` removed, `~ key old -> new` changed; `+ Name kind (new)` /
    `- Name kind (removed)` for whole items. `schemas` limits it to a space-separated
    list of items. against="env:<clio env>": the site's copy of the named `schemas` (what a designer edit changed; read-only). The tester's reading of what the author changed; never a JSON hunk. `limit` cuts the lines (0 = all).
    """
    server._tools_path()
    from creatio_schemas.describe import cut
    from creatio_schemas.describe.diff import schema_diff as _sd
    try:
        lines = _sd(package, schemas.split() or None, against or None).splitlines()
        return "\n".join(cut(lines[:-1], limit, "lines") + lines[-1:])  # the last line is the count
    except (OSError, KeyError, ValueError, RuntimeError) as e:  # RuntimeError / OSError: the site path (clio, SQL, the temp copy)
        return f"error: {e.args[0] if e.args else e}"


def review_download(package: str, keep: str = "", limit: int = DEFAULT_LIMIT) -> str:
    """Package download: review - compare pulled files with the committed state.
    A pulled package (a folder that holds it, or its path) sorted against git HEAD before anything is committed:
    files that differ only in line endings or a BOM (nothing changed), the items changed in content (`schema_diff`'s
    lines, renames by UId), dependencies dropped or added (descriptor.json, csproj), resource folders with no schema,
    files git does not track. `keep` (space-separated items) adds the `git checkout HEAD -- <path>` lines that would
    restore every other changed file; this tool only prints them - `describe.py review --keep ... --apply` runs them.
    `limit` cuts the content lines (0 = all)."""
    server._tools_path()
    from creatio_schemas.describe.review import render, review
    try:
        return render(review(package, keep.split() if keep.strip() else None), limit)
    except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e}"


def schema_layers(path_or_env: str, schema: str, rule: str = "", workspace: str = "", detail: bool = False) -> str:
    """Schema layers: list - show replacement chains across packages or on a site.
    `schema` may be a comma list (one block per schema, in that order). Is this page, object or method overridden in another package or in Custom on the site, and why are my changes not
    visible after a push: the copies of a schema on the environment in the order the platform applies them (the last wins):
    package, replacing or not, modified on / by, IsChanged, body size and md5. Run it BEFORE planning a change to a page
    or object that the platform or another package already has, and as the tester's first preflight step: a copy in the
    customisation package is applied after every package you push and silently overrides it - the answer then ends with
    `Custom layer present: <package>`. `path_or_env`: a clio environment name or a project.json path (its
    `environment.customLayer`). `rule`: a business rule UId, its state per layer. `workspace`: finds a schema the site renamed
    by its UId. Packages by name, no UId; `detail=true` lifts the 6000-character cap. Reads the environment (SELECTs), writes nothing."""
    import json
    from creatio_schemas.describe.layers import CUSTOM_LAYER, render, schema_layers as _layers
    project = path_or_env.strip() if path_or_env.strip().endswith(".json") else None
    try:
        env = server._site(path_or_env)
        custom = json.loads(Path(project).read_text(encoding="utf-8-sig")).get("environment", {}).get("customLayer") if project else None
        text = "\n".join(render(_layers(env, s, rule or None, custom or CUSTOM_LAYER, workspace or None), env.clio_name or env.url)
                         for s in (x.strip() for x in schema.split(",")) if s) or "error: give a schema"
        return text if detail else server._with_details(text, server.DETAILS_CAP, "schema_layers")
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"


def schema_snapshot(schema: str, env: str = "", workspace: str = "", columns: str = "", out: str = "", limit: int = 0,
                    page_file: str = "") -> str:
    """Schema snapshot: capture - export an effective object or page for comparison.
    An OBJECT (or a PAGE) as text lines, to prove a layer merge changed nothing. `workspace`: the effective schema over
    every layer on disk (`layers: a > b`, `column <Name> <uid> <type> ...`, `index ...`); `env`: what the site holds
    (`table T column <col> <type>`, `rows <n>`, `checksum <col> <md5>` per column ordered by Id, `copy <package>` per
    layer). Take it BEFORE and AFTER, then `snapshot_compare`. `columns`: the columns to checksum (name them on a big
    table). `out`: the file to write (the evidence). A page: its folded elements, handlers, methods and keys, plus one
    `page <code> <type> <label>` line per element with `page_file` (the file creatio-tests `analyse` wrote). Reads with
    SELECTs and files, writes nothing."""
    from creatio_schemas.describe import cut
    from creatio_schemas.integrity import snapshot
    server._tools_path()
    try:
        if not workspace and not env and not page_file:
            return "error: give a workspace (disk lines), an env (site lines), or both"
        lines = snapshot(workspace or None, schema, server._site(env) if env else None, [c.strip() for c in columns.split(",") if c.strip()] or None,
                         page_file=page_file or None)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    if out:
        Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "\n".join(cut(lines, limit, "lines")) or "(nothing)"


def snapshot_compare(before: str, after: str, ignore_layers: bool = False) -> str:
    """Schema snapshots: compare - report added, removed, and changed lines.
    Two snapshot files (`schema_snapshot` out=...) compared: `+ - ~` lines, or `same` when nothing differs.
    A difference ends with `exit code 1` - after a layer merge it is the bug report. `ignore_layers` leaves out the lines a
    merge changes by design (`layers:`, `siblings`, `copy`, `layer ...`)."""
    from creatio_schemas.integrity import compare
    try:
        diff = compare(Path(before).read_text(encoding="utf-8").splitlines(), Path(after).read_text(encoding="utf-8").splitlines(), ignore_layers)
    except OSError as e:
        return f"error: {e}"
    return "\n".join(diff + ["exit code 1"]) if diff else "same"
