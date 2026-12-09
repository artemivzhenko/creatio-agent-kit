"""push_package, verify_pushed, precommit_check and cases_from_package: a package installed, proven live and covered by cases."""

from __future__ import annotations

from pathlib import Path

import server


def push_package(package: str, env: str, probe: bool = False, dry_run: bool = False,
                 project: str = "", tasks: str = "", task: str = "", force: bool = False,
                 baseline: str = "", skip_drift: bool = False, skip_foreign_files: bool = False,
                 skip_sql_dates: bool = False, skip_compile_package: bool = False, allow_removed: str = "", page: str = "",
                 skip_stale_bin: bool = False, build: bool = False, full_rebuild: bool = False, strict: bool = False) -> str:
    """Push package: install - load, compile, and optionally probe schemas on a site.
    Install a package with the push CLI's checks around it: drift (schemas modified on the site after the package's last
    commit), dropped dependencies, task ownership (`project` + `task`, or `tasks`), SQL dates, IsChanged cleared, push-pkg,
    the compilation (the log of push-pkg's own build, then BuildPackage for an assembly package with schemas; never
    compile-configuration). `full_rebuild`: clio compile-package (RebuildPackage: the client content of every schema plus an
    application restart, minutes) instead of BuildPackage - never during a task; once at the end, only if the human asks.
    The last step, `site matches package`, holds the package's SQL scripts, indexes and rights bindings against the site
    (verify_pushed's lines); a difference is a warning, `strict` stops on a site-only script, index or rights row. `probe` also checks objects and SQL scripts; `dry_run` prints the commands and sends nothing.
    `force`, `baseline` and the `skip_*` flags are the CLI's. The answer is one line per step and `details: <file>`; it
    stops when the install would delete a schema the site or git HEAD has, or would overwrite a force-update binding
    value the site holds otherwise. `allow_removed` ("UsrOrder,UsrShipment"): the schemas a merge took out of this package
    on purpose - pushed only when each is absent from the folder and no site row references it (the merge's check). A failed
    compile names whose errors: `compile FAILED: N error(s) in <Pkg>, ...`. An assembly package whose `Files/Bin/<Pkg>.dll` is older
    than `Files/cs` stops (push-pkg would install the old dll); build it, or `skip_stale_bin` on purpose. `build`: the CLI's `--build` - the dll compiled against the project's `paths.platformBin` before the install (needs `project`; its `environment.platformVersion` must match the bin). `page` ("UsrOrder_FormPage"): no install - that ONE
    Freedom UI page of the package saved with clio update-page (replace, into this package, against the checksum get-page
    reads) and then verified; the package's bindings and other schemas are not touched (a push cannot skip a binding,
    P-2.18). The site must let the designer edit the package (its Maintainer, not an archive install), else it says so.
    `package="*"` with `project`: every package of the project's workspace in DependsOn order (the five layers of a
    `spec scaffold`), one push each with these options; the first failure stops (`push.py project`).
    """
    if package.strip() == "*":
        server._tools_path()
        from creatio_schemas.push import project_packages
        try:
            packages = project_packages(project)
        except (OSError, ValueError, TypeError) as e:
            return f"error: package \"*\" needs a project.json with package.workspace: {e}"
        options = dict(probe=probe, dry_run=dry_run, project=project, tasks=tasks, task=task, force=force, baseline=baseline,
                       skip_drift=skip_drift, skip_foreign_files=skip_foreign_files, skip_sql_dates=skip_sql_dates,
                       skip_compile_package=skip_compile_package, allow_removed=allow_removed, skip_stale_bin=skip_stale_bin,
                       build=build, full_rebuild=full_rebuild, strict=strict)
        out = [f"project: {len(packages)} package(s) in order: {', '.join(p.name for p in packages)}"]
        for n, folder in enumerate(packages, 1):
            answer = server.push_package(str(folder), env, **options)
            out += [f"== {folder.name} ({n}/{len(packages)})", answer]
            if not answer.endswith("exit code 0"):
                return "\n".join(out + [f"project: stopped at {folder.name}; not pushed: {', '.join(p.name for p in packages[n:]) or '-'}"])
        return "\n".join(out + [f"project: {len(packages)} package(s) pushed", "exit code 0"])
    package = server._package_path(package, project)
    if not package.strip() or not (Path(package) / "descriptor.json").is_file():
        return "error: package must be a folder with descriptor.json, or a package name found under the project's workspace (project.json paths.workspace) or the current folder's packages/"
    if not env.strip():
        return "error: env must not be empty"
    server._tools_path()
    from creatio_schemas import push as _push
    if page.strip():
        from creatio_schemas.environment import open_environment
        from creatio_schemas.push_page import push_page
        from creatio_schemas.verify import verify
        try:
            env_obj = None if dry_run else open_environment(env)
            out, code = push_page(Path(package), page.strip(), env, _push.Clio(env), lambda pkg, names: verify(pkg, env_obj, names),
                                  dry_run=dry_run, force=force)
        except (OSError, KeyError, ValueError, RuntimeError) as e:
            out, code = [f"error: {type(e).__name__}: {e.args[0] if e.args else e}"], 2
        return server._site_line(project) + "\n".join(out + [f"exit code {code}"])
    lines: list[str] = []
    # the answer is the summary, the whole log a file (a dry run's answer is its commands)
    task_folder = _push.resolve_task(task or None, tasks or None, project or None)  # a relative task under the project's paths.tasks, not the server's cwd
    details = {} if dry_run else {"details": _push.details_path(Path(package), task_folder)}
    try:
        code = _push.push(Path(package), env, _push.Clio(env), probe, dry_run, log=lines.append,
                          project=Path(project) if project else None, tasks=Path(tasks) if tasks else None,
                          task=task_folder, force=force,
                          baseline=Path(baseline) if baseline else None, skip_drift=skip_drift,
                          skip_foreign_files=skip_foreign_files, skip_sql_dates=skip_sql_dates,
                          skip_compile_package=skip_compile_package, allow_removed=allow_removed.split(","),
                          skip_stale_bin=skip_stale_bin, build=build, full_rebuild=full_rebuild, strict=strict, **details)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        lines.append(f"error: {e.args[0] if e.args else e}")
        code = 2
    lines.append(f"exit code {code}")
    return server._site_line(project) + "\n".join(lines)


def verify_pushed(package: str, env: str, schemas: str = "", bin: str = "", project: str = "", detail: bool = False) -> str:
    """Push verification: compare - check package schemas against the site.
    Is the site running the pushed code (after push_package, before trusting a test): per schema of the package (or
    `schemas`, comma-separated) the site's SysSchema metadata and body (md5) against the working copy - `same`, `same (line
    endings)`, `differs (metadata|body: site <md5> repo <md5>)`, `not on the site`; a script process: `not published: ...` when
    its generated source is missing or older than its schema, `compile error: CS....` when it does not compile (with `bin`, the
    Creatio assemblies, else the `project` json's `paths.platformBin`); a client schema: `not served: ...` when conf/content/<Schema>.js does not hold the new body (the site's
    client cache). Then one line per schema with its layer order on the site (`<Schema>: pkg1 < pkg2 < Custom`, the last wins;
    `layers: not read (<reason>)` when the site does not answer). Then the package beyond its schemas (S67-T06): `script <Name>: same |
    differs (body|install type[, site older]) | not on site | site-only` (SysPackageSqlScript), `index <Name> on <Table>: present |
    missing | differs (columns: ...) | site-only` (pg_indexes against the objects' indexes and the scripts' `create index`), `rights
    <Subject> (<Table>): same | site has N rows the package does not (<roles>) | package has N rows the site does not (<roles>)` (the
    rights bindings against the live rows). A repair is "installed" only when these lines say same / present. Names only (no UId);
    `compiled` reports the package's compilation after its latest schema change. `live` reports the service endpoint probe
    or marks types without an assembly probe as unverified. With a project, active tasks in `paths.tasks` supply
    contract rows for this package. `detail=true` lifts the 6000-character cap.
    Read-only. `env`: a clio name or a project.json path (a package name then resolves through it)."""
    server._tools_path()
    from creatio_schemas.cli import resolve_package
    from creatio_schemas.describe.layers import order_line, schema_layers as _layers
    from creatio_schemas.verify import project_contracts, render, verify, verify_contracts
    project = project.strip() or (env.strip() if env.strip().endswith(".json") else "")
    try:
        site = server._site(env)
        resolved = resolve_package(package, Path(project) if project else None)
        results = verify(resolved, site, [s.strip() for s in schemas.split(",") if s.strip()] or None,
                         Path(bin) if bin else None, project=Path(project) if project else None)
    except (FileNotFoundError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    try:
        live, state, types = server._push_liveness(resolved, site, env)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        live, state, types = [f"compiled: not read ({str(e).splitlines()[-1]})"], "unverified", {}
    lines = render([(name, "same (not live)" if status.startswith("same") and
                     (state in ("never", "errors") or "no" in types.get(name, {}).values()) else status)
                    for name, status in results]).splitlines()
    try:
        layers = [order_line(_layers(site, n)) for n, _ in results]
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        layers = [f"layers: not read ({str(e.args[0] if e.args else e).splitlines()[-1]})"]
    from creatio_schemas.site_match import counts, site_match
    try:  # S67-T06: the package beyond its schemas - SQL scripts, indexes, rights bindings
        beyond = site_match(resolved, site.sql)
        total = f"; {counts(beyond)}"
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        beyond, total = [f"scripts, indexes, rights: not read ({str(e.args[0] if e.args else e).splitlines()[-1]})"], ""
    statuses = [status for source in types.values() for status in source.values()]
    if live:
        total += f"; compiled {state}, {statuses.count('yes') + statuses.count('built')} of {len(statuses)} types live"
    try:
        contracts = project_contracts(Path(project), Path(resolved).name) if project else []
        contract_lines = verify_contracts(Path(resolved).name, site, contracts, lambda path: _service_liveness(env, path), beyond)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        contract_lines = [f"contracts: not read ({e})"]
    text = "\n".join(lines[:-1] + layers + beyond + live + contract_lines + [lines[-1] + total])
    return text if detail else server._with_details(text, server.DETAILS_CAP, "verify_pushed")


def _service_liveness(env: str, path: str) -> str:
    """Probe a service route using the push liveness convention."""
    result = server.env_call(env, "GET", path).partition("\n")[0]
    if result == "status: 200" or result.startswith("error: 405:"):
        return "yes"
    return "no" if result.startswith("error: 404:") else "unverified"


def _utc(text):
    """A CompilationHistory time (UTC, naive text) as a naive datetime."""
    from datetime import datetime
    return datetime.fromisoformat(str(text).replace("T", " ")[:26])


def _push_liveness(package: Path, site, env: str) -> tuple[list[str], str, dict]:
    """Read package compilation history and probe declared service operations."""
    from datetime import datetime, timezone
    from creatio_schemas.csharp.source import CSharpSource
    from creatio_schemas.push import _schemas

    name = Path(package).name.replace("'", "''")
    package = Path(package)
    rows = site.sql(
        'select h."CreatedOn"::text "at", h."Result" "ok" from "CompilationHistory" h '
        f"""where h."ProjectName" = '{name}.csproj' and h."CreatedOn" > coalesce((
            select max(s."ModifiedOn") from "SysSchema" s join "SysPackage" p on p."Id" = s."SysPackageId"
            where p."Name" = '{name}'), '1970-01-01') order by h."CreatedOn" desc limit 1""")
    row = rows[0] if rows else {}
    state = ("ok" if str(row["ok"]).lower() in ("true", "1") else "errors") if row else "never"
    lines = [f"compiled: {row.get('at', '-')} {state}"]
    types = {}
    files = [(folder.name, folder / f"{folder.name}.cs") for folder in _schemas(package, "SourceCodeSchemaManager")]
    files.extend((str(path.relative_to(package)), path) for path in sorted((package / "Files" / "cs").rglob("*.cs")))
    for owner, path in files:
        source = CSharpSource(package, path)
        for declared in source.types:
            name = declared["name"]
            status = "unverified"
            if declared["role"] == "web service":
                methods = [m["name"] for m in declared["members"] if "OperationContract" in m["attributes"]]
                if methods:
                    status = _service_liveness(env, f"rest/{name}/{methods[0]}")
            shown = status
            if declared["role"].startswith("entity event listener"):
                # S69-T11: a listener is registered by the package build, not by the dll reload; the build row after the last change says so
                dll = package / "Files" / "Bin" / f"{package.name}.dll"
                stale = state == "ok" and dll.is_file() and datetime.fromtimestamp(dll.stat().st_mtime, timezone.utc).replace(tzinfo=None) > _utc(row["at"])
                status = "built" if state == "ok" and not stale else "no"
                shown = f"built {row['at']}" if status == "built" else "no (no successful package build since the last change)"
            types.setdefault(owner, {})[name] = status
            lines.append(f"live: {name} {shown}")
    return lines, state, types


def precommit_check(workspace: str, project: str = "") -> str:
    """Workspace precommit: check - flag staged files that should stay out.
    The staged files of a workspace that must not be committed - over 5 MB, an archive (.rar .zip .7z .gz .bak),
    a binary (.dll .exe .pdb) outside Files/Bin of an assembly package, a file outside packages/ and the known roots -
    one line each, then `exit code 1`; `ok` when there is none; outside a git work tree `not a git work tree: nothing checked ...` and `exit code 1`, never `ok`. Also a staged object whose new columns or new schema the last
    `index_workspace(env=)` pass found on the site in another package (reuse it). Lines that do not stop (`no site pass yet`, a
    physical column, a new object with no `SysEntitySchemaOperationRight` binding in its package and no `inherits` in the newest task's plan.md) follow as `note:` lines. Enterprise lint flags esq-in-loop as a problem and esq-without-limit,
    lookup-without-cache and script-task-too-long as notes. mssql-only-sql and sql-backward-compatible are problems
    for PostgreSQL in the optional project.json and notes when the database is unspecified. The layer gate uses
    paths.architecture from project.json or architecture.json in the workspace. Read-only."""
    server._tools_path()
    from creatio_schemas.describe.review import NotGitTree, precommit
    try:
        notes: list[str] = []
        problems = precommit(workspace, notes, project)
    except NotGitTree:
        return "not a git work tree: nothing checked (the staged-files rules need git)\nexit code 1"
    except (FileNotFoundError, RuntimeError) as e:
        return f"error: {e}"
    return "\n".join(problems + [f"note: {n}" for n in notes] + ["exit code 1"]) if problems else "\n".join([f"note: {n}" for n in notes] + ["ok"])


def cases_from_package(package: str, out: str = "", env: str = "", user: str = "Supervisor", report: bool = False, project: str = "",
                       detail: bool = False, from_site: bool = False, spec: str = "", bind: str = "") -> str:
    """Test cases: generate - write baseline cases; report - show schema coverage.
    The baseline test cases of a package, written from its schemas into the project's layout `<out>/<Package>/` (`out` = the tests folder,
    default `<package.workspace>/tests` of `project`): integration/<Object>.act for an own object (insert the required columns, read back,
    update, read back, delete - over OData), integration/<Process>.act + <Process>.json for a process without a user task,
    pages/<Page>.json + e2e/<Page>.act for a Freedom UI form page. One line per file (`wrote`, `same`, `kept` = an edited case is never
    overwritten), `stop <Schema>: ...` for a value or a field the generator will not guess (a lookup without `env`, a required column the
    page does not show) and `not generated: ...`. `report=True` writes nothing and answers the coverage: per schema and `Files/cs` class
    `unit n | integration n | e2e n` (cases counted by their `# schema:` line or file name), `not covered: <Schema> (<kind>)` for every one
    with 0, `covered N of M` - the line the success report must answer for every schema. `env` lets a lookup take the first row of its
    object. With `from_site=True`, use the masked latest record and update each writable workspace-layer column.
    Set `spec` to a task folder to draft UI acceptance cases from plan.md and the page spec while keeping existing files.
    Set `bind` to the analysed pages folder to check draft targets and remove the marker from matched cases.
    A long answer is cut at 6000 characters with `showing N of M lines; details: <file>`; `detail=true` lifts the cap. Writes files into `out` only."""
    server._tools_path()
    from creatio_schemas.cases import bind_drafts, cases_from_package as generate, coverage_report, tests_root
    try:
        if sum(map(bool, (report, spec, bind))) > 1:
            return "error: choose one of report, spec or bind"
        if not bind and (not package.strip() or not Path(package).is_dir()):
            resolved = server._package_path(package, project)
            if not resolved.strip() or not Path(resolved).is_dir():
                return (f"package {package} not found: pass its folder, or project=<project.json> "
                        f"whose workspace holds packages/{package}")
            package = resolved
        root = out or (str(tests_root(project)) if project else "")
        if not root:
            return "error: give out or project"
        if bind:
            lines = bind_drafts(package, root, bind)
        elif report:
            lines = coverage_report(package, root)
        else:
            options = {"spec": spec, "project": project} if spec else {}
            lines = generate(package, root, server._site(env or project) if env or (from_site and project) else None,
                             user, from_site=from_site, **options)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    status = int(any(line.startswith(("stop", "unbound:")) for line in lines))
    text = "\n".join(lines) if report else "\n".join(lines) + f"\nexit code {status}" if lines else "(no schema to write cases for)"
    cut = text if detail else server._with_details(text, server.DETAILS_CAP - 40, "cases_from_package")  # 40: room for the `showing N of M lines; ` the tail gains
    if cut == text:
        return text
    shown, _, tail = cut.rpartition("\n")
    return f"{shown}\nshowing {len(shown.split(chr(10)))} of {text.count(chr(10)) + 1} lines; {tail}"
