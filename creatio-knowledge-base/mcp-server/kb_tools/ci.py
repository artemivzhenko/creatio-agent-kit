"""The ci family: the CI scripts over a packages folder."""

from __future__ import annotations

from pathlib import Path

import server


def _ci(script: str, argv: list[str]) -> str:
    """Run a ci-cd command line (pipeline.py or clio-ext/clio-ext.py) in-process, its output captured; ends with `exit code N`."""
    import importlib.util
    import io
    from contextlib import redirect_stderr, redirect_stdout
    path = server._ROOT.parent / "ci-cd" / script
    if not path.is_file():
        return f"error: {path} not found (the kit's ci-cd folder is not next to the knowledge base)"
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    out = io.StringIO()
    try:
        with redirect_stdout(out), redirect_stderr(out):
            spec.loader.exec_module(module)
            code = module.main(argv)
    except SystemExit as e:  # sys.exit("message") inside a stage, or argparse
        code = e.code if isinstance(e.code, int) else 1
        if e.code and not isinstance(e.code, int):
            out.write(f"{e.code}\n")
    return out.getvalue().rstrip() + f"\nexit code {code}"


def _names(package: str) -> list[str]:
    return ["--package", package.strip()] if package.strip() else []


def ci_check(packages: str, package: str = "", cyrillic: bool = False, base: str = "", architecture: str = "", json: bool = False) -> str:
    """CI package rules: check - validate package and schema metadata.
    The package rules of the CI pipeline (`ci-cd/pipeline.py check`), the stage that runs before a merge: every schema folder has
    `metadata.json`, `descriptor.json`, `properties.json`; no duplicate schema UId across the packages; no `alert(` or `debugger`
    in a `.js` schema; one `.sql` per `SqlScripts/<Name>/` named after its folder; one `.dll` per `Assemblies/<Name>/`; with
    `cyrillic` also no Cyrillic outside comments; with `base` (a git ref, `origin/main`) also no data binding or SQL script
    changed since that ref whose `descriptor.json` `ModifiedOnUtc` stayed (the site installs them only on a new date). `packages`
    is the folder that holds the package folders, `package` a comma-separated subset. With `architecture` (a config file path),
    also check placement of objects and columns across the packages folder; `json` with `architecture` answers only the architecture
    report as JSON (`{status, configHash, violations, grandfathered, counts, kept}`). One line per problem, `package rules: ok` when
    there is none; ends with `exit code` 0/1. Read-only."""
    if json and architecture.strip():
        server._tools_path()
        from creatio_schemas.describe.architecture import arch_check
        return arch_check(packages, architecture.strip(), as_json=True)[0]
    args = ["check", packages] + _names(package)
    if cyrillic:
        args.append("--cyrillic")
    if base.strip():
        args.extend(["--base", base.strip()])
    if architecture.strip():
        args.extend(["--architecture", architecture.strip()])
    return server._ci("pipeline.py", args)


def ci_hierarchy(packages: str) -> str:
    """Package dependencies: order - report dependency levels and install order.
    The install order of the packages of a folder and their dependency report (`clio-ext.py hierarchy`): levels from
    `descriptor.json` DependsOn (level 0 depends on nothing inside the folder), per package what it depends on, what lies outside
    the folder and who uses it, then PROBLEMS (a descriptor `Name` that differs from its folder, a `ProjectPath` that does not
    exist). Read it before a deploy of several packages or a dependency change. Read-only (the files go to a temp folder)."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.txt"
        text = server._ci("clio-ext/clio-ext.py", ["hierarchy", "-p", packages, "--out", str(Path(tmp) / "order.txt"), "--report", str(report)])
        if report.is_file():
            return report.read_text(encoding="utf-8").rstrip() + "\n" + text.splitlines()[-1]
    return text


def ci_lint(packages: str, locale: str = "uk-UA", package: str = "") -> str:
    """CI content: lint - check resources and package content.
    The two content checks of clio-ext on a packages folder: schemas without `resource.<locale>.xml` (`find-missing-loc`) and
    Read Data elements of business processes that read every column of their object (`validate-processes`, `package` limits it
    to one package). Each part ends with its own `exit code`; both 0 when the folder is clean. Read-only."""
    loc = server._ci("clio-ext/clio-ext.py", ["find-missing-loc", "-p", packages, "-l", locale])
    processes = server._ci("clio-ext/clio-ext.py", ["validate-processes", "-p", packages] + (["-k", package.strip()] if package.strip() else []))
    return f"--- missing localization ({locale}) ---\n{loc}\n--- process Read Data elements ---\n{processes}"


def ci_build(packages: str, out: str, package: str = "") -> str:
    """CI artifacts: build - compress packages for deployment.
    The build stage of the CI pipeline (`pipeline.py build`): `clio compress` per package into `out`/<Package>.gz and one
    `out`/Pkg.zip, the artifact the deploy takes; the packages in dependency order (or `package`, comma-separated, in that order).
    Needs clio on the PATH. Writes into `out` only; ends with `exit code` 0/1."""
    return server._ci("pipeline.py", ["build", packages, "--out", out] + _names(package))


def ci_deploy(packages: str, env: str, package: str = "", restart: bool = True, redis: bool = True, compile_all: bool = False, artifact: str = "") -> str:
    """Deploy packages: install - apply CI artifacts to a site.
    The deploy stage of the CI pipeline (`pipeline.py deploy`) on the clio environment `env`: `IsChanged` cleared in
    `SysSchema`, `SysPackageSchemaData` and `SysPackageSqlScript`, `clio push-pkg` per package in dependency order (or `package`,
    comma-separated, in that order; or, with `artifact`, the `.gz` files of a build or backup artifact - a `Pkg.zip` or its
    folder - in its `order.txt` order, which is also the rollback), `compile-configuration` (`compile_all` for a full rebuild),
    `restart-web-app --wait-ready` unless `restart` is false, `clear-redis-db` unless `redis` is false, `healthcheck`. For ONE package with probes of the changed
    items use `push_package`. WRITES to the site; stops at the first failed command; ends with `exit code` 0/1."""
    flags = (["--no-restart"] if not restart else []) + (["--no-redis"] if not redis else []) + (["--all"] if compile_all else [])
    target = ["--artifact", artifact.strip()] if artifact.strip() else [packages]
    return server._ci("pipeline.py", ["deploy", *target, "-e", env] + _names(package) + flags)


def ci_backup(packages: str, env: str, package: str = "", out: str = "Backup") -> str:
    """CI backup: save - pull installed packages before deployment.
    What the site runs now, saved before a deploy (`pipeline.py backup`): `clio pull-pkg` per package of the folder (or
    `package`, comma-separated) into `out/<stamp>/` and `out/Pkg-<stamp>.zip`, the same shape as a build artifact, so the
    rollback is `ci_deploy(artifact=<that zip>)`. A package not on the site is noted and skipped. Writes into `out` only;
    ends with `exit code` 0/1."""
    return server._ci("pipeline.py", ["backup", packages, "-e", env, "--out", out] + _names(package))


def ci_verify(packages: str, env: str, package: str = "") -> str:
    """CI verification: compare - check deployed packages against source.
    After a deploy: is the site running the pushed code (`pipeline.py verify`, the kit's `push.py verify` per package of
    the folder): per schema `same` / `differs` / `not on the site`, a script process `not published` / `compile error`, a client
    schema `not served`; exit 1 on any difference. Read-only. For one package with the details use `verify_pushed`."""
    return server._ci("pipeline.py", ["verify", packages, "-e", env] + _names(package))


def ci_push_all(packages: str, env: str, package: str = "", retry: bool = False, continue_on_error: bool = False) -> str:
    """CI package push: install - push packages in dependency order.
    Only the push of several packages (`clio-ext.py push-all`), one `clio push-pkg` at a time in dependency order (or `package`,
    comma-separated, in that order) after `IsChanged` is cleared; stops at the first failure, or with `continue_on_error` pushes
    the rest. The failed ones go to `error-pkg.txt` next to the packages folder and `retry` pushes exactly that list again.
    One log line per step in `logs/<date>.log` next to the packages folder. No compile, restart or Redis: `ci_deploy` does the
    whole stage. WRITES to the site; ends with `exit code` 0/1."""
    argv = ["push-all", "-p", packages, "-e", env] + _names(package) + (["--continue-on-error"] if continue_on_error else [])
    if retry:
        argv += ["--list", str(Path(packages).resolve().parent / "error-pkg.txt")]
    return server._ci("clio-ext/clio-ext.py", argv)
