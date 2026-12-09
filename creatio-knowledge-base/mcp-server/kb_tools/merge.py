"""The merge family: layers and packages folded into one."""

from __future__ import annotations

from pathlib import Path

from creatio_schemas.describe import DEFAULT_LIMIT

import server


def merge_plan(path: str, schemas: str = "", env: str = "", limit: int = DEFAULT_LIMIT, offset: int = 0, direction: str = "up") -> str:
    """Merge plan: preview - show the impact of collapsing schema layers.
    What collapsing the replacing layers of a schema into one would do, without writing anything: per schema
    `<Schema> <kind>: <N> layers, target <package>` (`direction` "up", the default: the top package, the one that depends on
    every other layer's package, `depends: unchanged`, and `conflict reference from below` when a package under the top names
    a column a removed layer adds; "down": the lowest package, which gains the removed packages' dependencies), `layer <pkg>: +n columns / elements / methods` in
    the order the platform applies them, `siblings: ... (order guessed)` when two layers have no dependency between them,
    `conflict ...` lines (the describe README "Merge plan" lists them: a column name with two UIds, two layers on one page
    element, one method in two layers, a lookup above the target ...), `depends: <target> gains ...`; then `<M> schemas,
    <L> layers to remove, <C> conflicts` and the exit code (1 on a conflict). `schemas` comma-separated (default: every
    schema replaced by more than one package); `env` takes the layer order from the site. Safe on a client workspace."""
    server._tools_path()
    from creatio_schemas.describe.merge import merge_plan as _plan
    try:
        text, conflicts = _plan(path, [s.strip() for s in schemas.split(",") if s.strip()] or None, server._site(env) if env else None, limit, offset,
                                direction)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return text + f"\nexit code {1 if conflicts else 0}"


def merge_layers(path: str, schema: str, target: str = "", env: str = "", direction: str = "up", decisions: str = "",
                 across_branches: bool = False, order: str = "strict", only: str = "") -> str:
    """Merge layers: preview - collapse replacing object or page layers into one.
    The replacing layers of one OBJECT or PAGE (Freedom or Classic) collapsed into one layer of the target package -
    printed, NEVER written: the merge plan lines, then `write <file>` / `delete <folder>` for each file, or `stopped: ...
    - nothing written` (a conflict, siblings whose order only the site knows, a site row that still points at a layer to
    remove, a Classic method that cannot fold, a reference from below). A page: its diff arrays concatenated in fold order, a
    Classic method in two layers folded into one (the upper body with the lower body in place of its callParent).
    `direction` "up" (default): into the top package, nothing changes its dependencies; push the top, then the packages that
    lost a layer (`allow_removed`), then the top again with its schema's descriptor date advanced (its generated source
    still overrides the lower layers' columns until then). "down": into the lowest package. `target`: the package to merge into (default the single top, or the lowest with "down"). `env` (a clio environment) gives the
    site's layer order and runs the references check. `across_branches` allows an explicit downward target on another
    branch and previews the added DependsOn entries. Offline, `order="hierarchy"` uses dependency depth then package name.
    `only` is a comma-separated list of packages whose layers to fold. The plan lists the layers left in place.
    `decisions` is the path to the JSON decision file. To apply, the author runs `describe.py merge <workspace> <Schema>
    -e <env> --apply` and pushes the packages; prove it with schema_snapshot before and after."""
    server._tools_path()
    from creatio_schemas.describe.merge import merge_schema
    try:
        text, code = merge_schema(path, schema, target or None, server._site(env) if env else None, apply=False, direction=direction, decisions=decisions or None,
                                  across_branches=across_branches, order=order,
                                  only={p.strip() for p in only.split(",") if p.strip()} if only else None)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return text + f"\nexit code {code}"


def merge_package(path: str, child: str, parent: str, env: str = "") -> str:
    """Merge package: preview - fold a child package into its parent.
    One CHILD package folded into its PARENT - printed, NEVER written: one line per item, `layer <kind> <Name> -> <parent>
    ... merge` for a schema both replace (merged through merge_layers' engines), `move <kind> <Name> -> <parent> uid kept` for
    what the child owns (processes, own objects and pages, bindings, SQL scripts, Files/cs), `depends <pkg>: DependsOn <child>
    -> <parent>` for the packages to redirect, `note` lines, and `stop` lines (a name clash, a Custom layer on the site, a rule
    layer in both) with `exit code 1`. `env` (a clio environment) adds the site's checks. To apply, the author runs
    `describe.py merge-package <workspace> <child> --into <parent> --apply`, pushes the PARENT FIRST (the moved schema rows keep
    their Id), then the redirected packages, and removes the child's application on the site."""
    server._tools_path()
    from creatio_schemas.describe.package_merge import merge_package as _merge_package
    try:
        text, code = _merge_package(path, child, parent, server._site(env) if env else None, apply=False)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return text + f"\nexit code {code}"


def merge_run(path: str, child: str, parent: str, env: str, evidence: str) -> str:
    """Merge rehearsal: capture - save the plan, baseline cases, and evidence.
    The rehearsal of the whole package-merge procedure, NEVER merging or pushing: the plan (plan.txt), the baseline cases
    generated from the child (cases/) unless the folder has some, every case run on the site `env` (before/report.*; a red case
    stops), a snapshot of every object and page of the plan (before/<Schema>.snapshot), then `rehearsal: nothing written`. Evidence
    goes to the `evidence` folder; the last line is the first stop or the rehearsal line, `exit code` 1 on a stop. To merge, the
    author runs `describe.py merge-run <workspace> <child> --into <parent> -e <env> --evidence <folder> --apply`, removes the
    child's application when it pauses (exit 3), and reruns with `--continue` (compare, tests after)."""
    server._tools_path()
    from creatio_schemas.describe.merge_run import Engines, merge_run as _run
    try:
        text, code = _run(path, child, parent, evidence, env, False, False, Engines(Path(path), env))
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return text + f"\nexit code {code}"
