"""The application manifest (S69-T03): `application.toon` in a task folder ties the application, its packages per level,
the requirements with their AC ids, the spec files with the package each one writes, the contracts and the test cases.
The S60 file style (`toon.py`): a block per blank-line group, its head row names the block, positional rows follow.

    application,<Name>,<Caption>,<workplace>,<Package>   one row: <Package> carries Files/app-descriptor.json

    packages
    <Package>,<level 1-5>,<depends on: package names, space separated>

    requirements
    <id>,<text>,<AC ids, space separated>

    spec
    <file>,<Package>,<requirement ids>          a dev DSL file (objects, *.rules.toon, *.process.toon) or a *.pages script

    contracts
    <kind>,<name>,<package>,<endpoint>,<in>,<out>,<reads>,<writes>,<calledBy>,<ac>

    tests
    <file>,<AC ids>

A path is relative to the task folder, else to project.json's folder, else to the workspace. `validate` runs every spec
row in a scratch copy of the workspace and reports; `apply` runs them there, stops at the first stop and copies the changed
files back only when none stopped; `scaffold` writes the workspace, `architecture.json`, the packages and the application
descriptor. The package files stay the source of truth: the manifest describes a change set."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from .files import new_uid, write_text
from .schema import Descriptor
from .toon import ToonError, read_blocks
from .workspace import Workspace

BLOCKS = {"application": 5, "packages": 3, "requirements": 3, "spec": 3, "contracts": 10, "tests": 2}
CONTRACT_KINDS = {"service", "listener", "js-module", "sql-script"}
SERVICE_ENDPOINT = re.compile(r"/rest/([A-Za-z_][A-Za-z_0-9]*)/([A-Za-z_][A-Za-z_0-9]*)")
LISTENER_EVENTS = {"OnSaving", "OnSaved", "OnInserting", "OnInserted", "OnUpdating", "OnUpdated", "OnDeleting", "OnDeleted"}
KIND_LEVELS = {"objects": {1}, "rules": {4}, "processes": {3, 4}, "pages": {4}}  # creatio-architecture's table, per spec kind
NO_TEST_TIERS = {"unit", "probe"}  # an AC of these tiers needs no case file
TOOLS = Path(__file__).resolve().parent.parent


class Row(NamedTuple):
    line: int
    cells: list[str]

    def cell(self, n: int) -> str:
        return self.cells[n] if n < len(self.cells) else ""

    def ids(self, n: int) -> list[str]:
        return self.cell(n).split()

    @property
    def ledger_key(self) -> str:
        return f"{self.cell(0)}|{self.cell(1)}"


class Contract(NamedTuple):
    line: int
    kind: str
    name: str
    package: str
    endpoint: str
    inputs: list[str]
    outputs: list[str]
    reads: list[str]
    writes: list[str]
    called_by: list[str]
    ac: list[str]


class Manifest:
    """The blocks of `application.toon`; `application` is its one row or None."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.application: Row | None = None
        self.blocks: dict[str, list[Row]] = {name: [] for name in BLOCKS if name != "application"}
        block: str | None = None
        for number, line in enumerate(self.path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip():
                block = None
                continue
            if line.lstrip().startswith("#"):
                continue
            if line[:1].isspace():
                raise ToonError(f"line {number}: a manifest row is never indented")
            cells = read_blocks(line)[0][0]
            if block is None:
                block = cells[0]
                if block not in BLOCKS:
                    raise ToonError(f"line {number}: unknown block {block!r}; known: {', '.join(BLOCKS)}")
                if block == "application":
                    if len(cells) > BLOCKS[block]:
                        raise ToonError(f"line {number}: application has {BLOCKS[block] - 1} cells after its name")
                    self.application = Row(number, cells[1:])
                elif len(cells) > 1:
                    raise ToonError(f"line {number}: the head row of {block} is the block name alone")
                continue
            if block == "application":
                raise ToonError(f"line {number}: application is one row")
            if BLOCKS[block] and len(cells) > BLOCKS[block]:
                raise ToonError(f"line {number}: {len(cells)} cells, at most {BLOCKS[block]}; quote a cell that holds a comma")
            self.blocks[block].append(Row(number, cells))

    @property
    def contracts(self) -> list[Contract]:
        return [Contract(row.line, *(row.cell(i) for i in range(4)),
                         *([part.strip() for part in row.cell(i).split(",")] if row.cell(i) else [] for i in (4, 5)),
                         *(row.ids(i) for i in range(6, 10))) for row in self.blocks["contracts"]]

    def __getattr__(self, name: str) -> list[Row]:
        try:
            return self.__dict__["blocks"][name]
        except KeyError:
            raise AttributeError(name) from None


def ac_tiers(task: Path) -> dict[str, str]:
    """{AC id: tier} from the markdown tables of the task's plan.md whose header has an `AC` and a `Tier` cell."""
    plan = Path(task) / "plan.md"
    tiers: dict[str, str] = {}
    if not plan.is_file():
        return tiers
    column = None
    for line in plan.read_text(encoding="utf-8-sig").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.lstrip().startswith("|") else None
        if cells is None:
            column = None
        elif cells[0] == "AC" and "Tier" in cells:
            column = cells.index("Tier")
        elif column is not None and len(cells) > column and re.fullmatch(r"AC-\w+", cells[0]):
            tiers[cells[0]] = cells[column].lower()
    return tiers


class Context:
    """The task folder, its manifest and the project around it."""

    def __init__(self, task: Path | str, project: Path | str | None = None):
        self.task = Path(task).resolve()
        found = [p / "project.json" for p in (self.task, *self.task.parents) if (p / "project.json").is_file()]
        self.project = Path(project).resolve() if project else (found[0] if found else None)
        if self.project is None:
            raise FileNotFoundError(f"no project.json in {self.task} or above it; give --project")
        self.data = json.loads(self.project.read_text(encoding="utf-8-sig"))
        ws = (self.data.get("package") or {}).get("workspace")
        if not ws:
            raise ValueError(f"{self.project}: no package.workspace")
        self.ws = self.project.parent / ws  # an absolute workspace wins in the join
        arch = (self.data.get("paths") or {}).get("architecture")
        self.arch = (self.project.parent / arch) if arch else self.ws / "architecture.json"
        self.manifest = Manifest(self.task / "application.toon")

    @property
    def ledger_path(self) -> Path:
        return self.task / "spec-applied.json"

    def ledger(self) -> dict[str, list[str]]:
        """What earlier applies ran of each `.pages` script (row key -> line keys); the files stay the source of truth, this only
        keeps a repeat of a non-idempotent pages.py command from running again."""
        return json.loads(self.ledger_path.read_text(encoding="utf-8")) if self.ledger_path.is_file() else {}

    def locate(self, name: str) -> Path:
        """The file a row names: under the task folder, else beside project.json, else in the workspace."""
        bases = (self.task, self.project.parent, self.ws)
        return next((b / name for b in bases if (b / name).is_file()), self.task / name)

    def label(self, path: Path) -> str:
        for base in (self.task, self.project.parent, self.ws):
            try:
                return path.resolve().relative_to(base.resolve()).as_posix()
            except ValueError:
                continue
        return path.as_posix()


def spec_kind(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".pages"):
        return "pages"
    return "rules" if name.endswith(".rules.toon") else "processes" if name.endswith(".process.toon") else "objects"


def named_schemas(kind: str, path: Path) -> list[str]:
    """The schemas a spec file names: an objects or process block's head, a rules file's `<Target>BusinessRule`, a pages
    script's page argument."""
    if kind == "pages":
        return list(dict.fromkeys(a[1] for a in (shlex.split(line, posix=False) for line in path.read_text(encoding="utf-8-sig").splitlines()
                                                 if line.strip() and not line.lstrip().startswith("#")) if len(a) > 1))
    try:
        heads = [b[0][0] for b in read_blocks(path.read_text(encoding="utf-8-sig")) if b and b[0]]
    except ToonError:
        return []
    return [h + "BusinessRule" for h in heads[:1]] if kind == "rules" else heads


def _stop_line(path: Path, text: str) -> int:
    """The line of a spec file a stop that names no `row N` is about: the row text it quotes, else the row of the `Object.column`
    or `object Name` it names; 0 when none is found."""
    rows = [(n, raw.strip()) for n, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1) if raw.strip()]
    quoted = re.search(r"\((['\"])(.+?)\1\)", text)
    if quoted:
        for n, raw in rows:
            if raw == quoted.group(2):
                return n
    named = re.match(r"(?:object )?(\w+)(?:\.(\w+))?[ :(]", text)
    if named:
        code = named.group(2) or named.group(1)
        return next((n for n, raw in rows if raw.split(",")[0] == code), 0)
    return 0


def _snapshot(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def _bare_package(packages: Path, name: str, depends: list[str]) -> None:
    """A descriptor-only package for the scratch copy: what the DSL dry run needs before `scaffold` wrote the real one."""
    entries = []
    for dep in depends:
        desc = packages / dep / "descriptor.json"
        uid = Descriptor(desc).data["UId"] if desc.is_file() else ""
        entries.append({"UId": uid, "PackageVersion": "7.8.0", "Name": dep})
    (packages / name / "Schemas").mkdir(parents=True)
    d = Descriptor.new(packages / name / "descriptor.json", {"UId": new_uid(), "PackageVersion": "7.8.0", "Name": name,
                                                             "ModifiedOnUtc": "", "Maintainer": "Customer", "DependsOn": entries})
    write_text(d.path, d.text, True)


def _line_key(line: str, seen: dict[str, int]) -> str:
    """The ledger key of a script line: its text and which time it appears in the script."""
    digest = hashlib.sha1(line.strip().encode("utf-8")).hexdigest()
    seen[digest] = seen.get(digest, 0) + 1
    return f"{seen[digest]}:{digest}"


def _run_row(kind: str, package: Path, path: Path, ws: Path, ctx: Context, env: str | None,
             done: set[str], fresh: list[str]) -> list[str]:
    """One spec row through its toolkit, in place; the toolkit's lines (a `stop:` line is a stop). A `.pages` line whose key
    is in `done` (the ledger) is kept, so a second apply runs only the new or edited lines; the keys it ran go to `fresh`."""
    from .platform_version import stamp
    project = ctx.project if ctx.arch.is_file() else None  # the DSL applies load paths.architecture; before scaffold there is none
    if kind == "objects":
        from .entity.apply import apply_file
        return apply_file(package, path, version=stamp(None, ctx.project), project=project)
    if kind == "rules":
        from .rules.apply import apply_file
        return apply_file(package, path, workspace=ws, dry_run=False, env=env, project=project)
    if kind == "processes":
        from .process.apply import apply_file
        return apply_file(package, path, dry_run=False, env=env, project=project)
    lines, seen = [], {}
    for n, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        args = shlex.split(line, posix=False)
        key = _line_key(line, seen)
        if key in done or (args[0] == "new" and len(args) > 1 and (package / "Schemas" / args[1]).is_dir()):
            lines.append(f"pages {' '.join(args[:2])}: " + ("exists, kept" if args[0] == "new" else "applied before, kept"))
            fresh.append(key)
            continue
        run =subprocess.run([sys.executable, str(TOOLS / "pages" / "pages.py"), args[0], str(package), *args[1:]],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (run.stdout + run.stderr).strip().splitlines()
        lines.append(f"pages {' '.join(args[:2])}: " + (out[-1] if out else f"exit {run.returncode}"))
        if run.returncode:
            return lines + [f"stop: row {n}: pages.py {args[0]} exit {run.returncode}: {out[-1] if out else ''}"]
        fresh.append(key)
    return lines


class Run(NamedTuple):
    lines: list[str]                    # one per row and its toolkit's lines
    stops: list[tuple[Row, str]]        # (spec row, the stop text)
    written: dict[tuple[str, str], list[Row]]  # (package, schema) -> the rows that changed it
    changed: list[str]                  # paths under packages/ that differ from the workspace
    applied: dict[str, list[str]]       # ledger key of a pages row -> the line keys it has applied (this run included)


def run_rows(ctx: Context, env: str | None = None, *, first_stop: bool, keep: Path | None = None) -> Run:
    """Every spec row in a scratch copy of `<ws>/packages`: a package the manifest names and the workspace lacks is a bare
    descriptor there. `keep`: the scratch copy is left at that folder (for `apply` to copy from)."""
    real = ctx.ws / "packages"
    tmp = Path(tempfile.mkdtemp(prefix="spec-"))
    work_ws = tmp / ctx.ws.name
    work = work_ws / "packages"
    lines, stops, written, applied = [], [], {}, {}
    ledger = ctx.ledger()
    try:
        if real.is_dir():
            shutil.copytree(real, work, ignore=lambda where, names: [n for n in names if n in ("Files", "Assemblies", ".git")]
                            if Path(where).parent == real else [])
        else:
            work.mkdir(parents=True)
        if (ctx.ws / ".creatio-bases").is_dir():
            shutil.copytree(ctx.ws / ".creatio-bases", work_ws / ".creatio-bases")
        for row in ctx.manifest.packages:
            if not (work / row.cell(0) / "descriptor.json").is_file():
                _bare_package(work, row.cell(0), row.ids(2))
        before = _snapshot(work)
        for row in ctx.manifest.spec:
            path, package = ctx.locate(row.cell(0)), work / row.cell(1)
            kind = spec_kind(path)
            lines.append(f"{row.cell(0)} -> {row.cell(1)} ({kind})")
            if not path.is_file() or not (package / "descriptor.json").is_file():
                continue  # validate's missing-file and manifest findings name it
            start = _snapshot(work)
            fresh: list[str] = []
            try:
                out = "\n".join(_run_row(kind, package, path, work_ws, ctx, env, set(ledger.get(row.ledger_key, [])), fresh)).splitlines()
            except (ToonError, ValueError, KeyError, LookupError, OSError, RuntimeError) as exc:
                out = [f"stop: {exc.args[0] if exc.args else exc}"]
            if kind == "pages":
                applied[row.ledger_key] = sorted(set(ledger.get(row.ledger_key, [])) | set(fresh))
            lines += [f"  {line}" for line in out if not line.startswith(("stop:", "note: files stay written"))]
            stops += [(row, line.removeprefix("stop: ")) for line in out if line.startswith("stop:")]
            end = _snapshot(work)
            touched = [tuple(rel.split("/")[0:3:2]) for rel in sorted(k for k in end.keys() | start.keys() if end.get(k) != start.get(k))
                       if rel.count("/") > 2 and rel.split("/")[1] == "Schemas"]
            for key in touched + [(row.cell(1), name) for name in named_schemas(kind, path)]:  # named: a second apply changes nothing
                owners = written.setdefault(key, [])
                if row not in owners:
                    owners.append(row)
            if stops and first_stop:
                break
        after = _snapshot(work)
        changed = sorted(k for k in after.keys() | before.keys() if after.get(k) != before.get(k))
        if keep is not None:
            shutil.copytree(work, keep, dirs_exist_ok=True)
        return Run(lines, stops, written, changed, applied)
    finally:
        Workspace.forget(work)
        shutil.rmtree(tmp, ignore_errors=True)


def _architecture(ctx: Context):
    """architecture.json when it exists, else the levels of the manifest's packages block."""
    from .describe.architecture import Config
    if ctx.arch.is_file():
        return Config.load(ctx.arch)
    levels: dict[int, list[Row]] = {}
    for row in ctx.manifest.packages:
        levels.setdefault(int(row.cell(1)), []).append(row)
    data = [{"level": n, "package": rows[0].cell(0), "dependsOn": rows[0].ids(2)} if n == 1 else {"level": n, "packages": [r.cell(0) for r in rows]}
            for n, rows in sorted(levels.items())]
    return Config({"levels": data, "rules": [{"id": "prefix", "kind": "prefix", "prefix": ctx.data.get("package", {}).get("prefix") or "Usr"}]})


def _contract_findings(ctx: Context, scratch: Path, levels: dict[str, int]):
    """Yield each contract row and its validation findings."""
    from .describe.index import Indexed

    manifest = ctx.manifest
    schemas: dict[str, set[str]] = {}
    for row in manifest.spec:
        path = ctx.locate(row.cell(0))
        if path.is_file():
            kind = spec_kind(path)
            schemas.setdefault(kind, set()).update(s.lower() for s in named_schemas(kind, path))
    callers = schemas.get("pages", set()) | schemas.get("processes", set())
    objects = schemas.get("objects", set()).copy()
    names = set().union(*schemas.values())
    if any(scratch.glob("*/descriptor.json")):
        for index in Indexed(scratch).indexes:
            for schema, entry in index.schemas.items():
                names.add(schema.lower())
                if entry.get("kind") == "object":
                    objects.add(schema.lower())
    for contract in manifest.contracts:
        def finding(message: str):
            return contract.line, f"{contract.name or '(unnamed)'}: {message}"

        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", contract.name):
            yield finding("expected a component name")
        if contract.name.lower() in names:
            yield finding("name already used by a contract or schema")
        names.add(contract.name.lower())
        if contract.package not in levels:
            yield finding(f"package {contract.package!r} is not in packages")
        for field, values in (("reads", contract.reads), ("writes", contract.writes), ("calledBy", contract.called_by)):
            known = callers if field == "calledBy" else objects
            for value in values:
                if value.lower() not in known:
                    yield finding(f"{field} {value} is not a known {'spec page or process' if field == 'calledBy' else 'object'}")
        for field, values in (("in", contract.inputs), ("out", contract.outputs)):
            if any(not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*:\s*\S.*", value) for value in values):
                yield finding(f"{field} must be a comma-separated list of name:type")
        if contract.kind not in CONTRACT_KINDS:
            yield finding(f"unknown kind {contract.kind!r}")
        elif contract.kind == "service":
            endpoint = SERVICE_ENDPOINT.fullmatch(contract.endpoint)
            if endpoint is None or endpoint[1] != contract.name:
                yield finding("expected endpoint /rest/<Service>/<Method> for this service")
            if not contract.inputs or not contract.outputs:
                yield finding("service requires in and out")
        elif contract.kind == "listener":
            target, _, event = contract.endpoint.partition(".")
            if target.lower() not in objects:
                yield finding(f"listener object {target!r} is not a known object")
            if event not in LISTENER_EVENTS:
                yield finding(f"unknown listener event {event!r}")
        elif contract.kind == "js-module" and not contract.endpoint:
            yield finding("expected a module name in endpoint")


def validate(task: Path | str, project: Path | str | None = None, env: str | None = None) -> tuple[list[str], int]:
    """(lines, exit code): one `<file>:<row> <kind> <text>` line per finding and exit 1, or `ok: N files, M schemas, K tests`."""
    ctx = Context(task, project)
    m, name = ctx.manifest, "application.toon"
    found: list[str] = []

    def finding(file: str, line: int, kind: str, text: str) -> None:
        found.append(f"{file}:{line} {kind} {text}")

    levels: dict[str, int] = {}
    for row in m.packages:
        if not re.fullmatch(r"[1-5]", row.cell(1)):
            finding(name, row.line, "manifest", f"{row.cell(0)}: level {row.cell(1)!r} is not 1-5")
            continue
        levels[row.cell(0)] = int(row.cell(1))
    if not m.application:
        finding(name, 0, "manifest", "no application row")
    elif m.application.cell(3) not in levels:
        finding(name, m.application.line, "manifest", f"the application's package {m.application.cell(3)!r} is not in packages")
    for row in m.packages:
        for dep in row.ids(2):
            if dep in levels and row.cell(0) in levels and levels[dep] > levels[row.cell(0)]:
                finding(name, row.line, "arch", f"{row.cell(0)} (level {levels[row.cell(0)]}) depends on {dep} (level {levels[dep]}): upward")
    # (a) every named file
    for block in ("spec", "tests"):
        for row in getattr(m, block):
            if not ctx.locate(row.cell(0)).is_file():
                finding(name, row.line, "missing", f"{block} file {row.cell(0)} not found")
    for row in m.spec:
        if row.cell(1) not in levels:
            finding(name, row.line, "manifest", f"{row.cell(0)}: package {row.cell(1)!r} is not in packages")
        elif levels[row.cell(1)] not in KIND_LEVELS[spec_kind(ctx.locate(row.cell(0)))]:
            kind = spec_kind(ctx.locate(row.cell(0)))
            finding(name, row.line, "level", f"{row.cell(0)}: {kind} go to level {'/'.join(map(str, sorted(KIND_LEVELS[kind])))}, "
                                             f"{row.cell(1)} is level {levels[row.cell(1)]}")
    # (b) every DSL file dry-run, in order, in a scratch copy; (c) the layer gate over its result
    with tempfile.TemporaryDirectory() as tmp:
        run = run_rows(ctx, env, first_stop=False, keep=Path(tmp) / "packages")
        for row, text in run.stops:
            at = re.search(r"\brow (\d+)", text)
            finding(row.cell(0), int(at.group(1)) if at else _stop_line(ctx.locate(row.cell(0)), text), "dry-run", text)
        try:
            from .describe.architecture import arch_report
            cfg = _architecture(ctx)
            for row in m.packages:
                if row.cell(0) in levels and cfg.level_of.get(row.cell(0)) not in (None, levels[row.cell(0)]):
                    finding(name, row.line, "level", f"{row.cell(0)} is level {levels[row.cell(0)]} here and {cfg.level_of[row.cell(0)]} in {ctx.arch.name}")
            for line in arch_report(Path(tmp) / "packages", cfg)["lines"]:
                if line.startswith(("object ", "columns ", "rule ")):
                    finding(ctx.arch.name if ctx.arch.is_file() else name, 0, "arch", line)
        except (OSError, ValueError, KeyError) as exc:
            finding(ctx.arch.name, 0, "arch", str(exc))
        if m.contracts:
            for line, message in _contract_findings(ctx, Path(tmp) / "packages", levels):
                finding(name, line, "contract", message)
    # (d) the schemas.json locks
    from .tasks import active_locks
    held, _ = active_locks(ctx.task.parent, ctx.task.name)
    own = ctx.task / "schemas.json"
    mine = {s.lower() for s in json.loads(own.read_text(encoding="utf-8-sig")).get("schemas") or []} if own.is_file() else None
    for (pkg, schema), rows in sorted(run.written.items()):
        if schema.lower() in held:
            finding(name, rows[0].line, "lock", f"{pkg}/{schema} is locked by task {held[schema.lower()]}")
        if mine is not None and schema.lower() not in mine:
            finding(name, rows[0].line, "lock", f"{pkg}/{schema} is written and not in the task's schemas.json")
    # (e) requirements -> AC ids -> tests
    tiers = ac_tiers(ctx.task)
    tested = {ac for row in m.tests for ac in row.ids(1)}
    acs = {}
    for row in m.requirements:
        if not row.ids(2):
            finding(name, row.line, "coverage", f"requirement {row.cell(0)} has no AC id")
        for ac in row.ids(2):
            acs.setdefault(ac, row)
    for ac, row in acs.items():
        if ac not in tested and tiers.get(ac) not in NO_TEST_TIERS:
            finding(name, row.line, "coverage", f"{ac} has no test row" + (f" (tier {tiers[ac]})" if ac in tiers else " and no tier in plan.md"))
    for row in m.tests:
        for ac in row.ids(1):
            if ac not in acs:
                finding(name, row.line, "coverage", f"{ac} of {row.cell(0)} is in no requirement")
    ids = {row.cell(0) for row in m.requirements}
    for row in m.spec:
        for req in row.ids(2):
            if req not in ids:
                finding(name, row.line, "coverage", f"{row.cell(0)}: requirement {req} is not in requirements")
    # (f) ownership
    seen: dict[str, Row] = {}
    for row in m.spec + m.tests:
        key = ctx.locate(row.cell(0)).resolve().as_posix().lower()
        if key in seen:
            finding(name, row.line, "ownership", f"{row.cell(0)} is named by line {seen[key].line} too")
        seen.setdefault(key, row)
    for (pkg, schema), rows in sorted(run.written.items()):
        if len(rows) > 1:
            finding(name, rows[1].line, "ownership", f"{pkg}/{schema} is written by {' and '.join(r.cell(0) for r in rows)}")
    if found:
        return found, 1
    return [f"ok: {len(m.spec) + len(m.tests)} files, {len(run.written)} schemas, {len(m.tests)} tests"], 0


def apply(task: Path | str, project: Path | str | None = None, env: str | None = None, dry_run: bool = False) -> tuple[list[str], int]:
    """The spec rows in order through their toolkits, stopping at the first stop; the files reach the workspace only when no
    row stopped and not `dry_run` (which prints the plan and the files that would change)."""
    ctx = Context(task, project)
    missing = [row.cell(0) for row in ctx.manifest.packages if not (ctx.ws / "packages" / row.cell(0) / "descriptor.json").is_file()]
    if missing:
        return [f"stop: no package folder for {', '.join(missing)}: run `spec.py scaffold` first"], 1
    with tempfile.TemporaryDirectory() as tmp:
        keep = Path(tmp) / "packages"
        run = run_rows(ctx, env, first_stop=True, keep=keep)
        lines = list(run.lines)
        if run.stops:
            row, text = run.stops[0]
            return lines + [f"stop: {row.cell(0)}: {text}", "stopped: nothing written"], 1
        if dry_run:
            return lines + [f"dry run: nothing written; {len(run.changed)} file(s) would change in "
                            + (", ".join(sorted({c.split('/')[0] for c in run.changed})) or "none")], 0
        for rel in run.changed:
            src, dst = keep / rel, ctx.ws / "packages" / rel
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        if run.applied:
            ctx.ledger_path.write_text(json.dumps({**ctx.ledger(), **run.applied}, indent=2) + "\n", encoding="utf-8")
        return lines + [f"written: {len(run.changed)} file(s) in " + (", ".join(sorted({c.split('/')[0] for c in run.changed})) or "none")], 0


def app_descriptor(ctx: Context, uids: dict[str, str]) -> dict:
    """Files/app-descriptor.json of the application package, in the shape `clio add-package --as-app` writes: push-pkg of
    that package registers the application (SysInstalledApp) over every package it lists - only when each of them is on the
    site already (a listed package missing: no application, no error; S69-T03, site a, 8.3.2). So it lists the application
    package and the manifest packages it depends on, which the project push installs before it; a package above it (level 5)
    stays out of the application."""
    app = ctx.manifest.application
    depends = {row.cell(0): row.ids(2) for row in ctx.manifest.packages}
    listed, todo = set(), [app.cell(3)]
    while todo:
        name = todo.pop()
        if name in depends and name not in listed:
            listed.add(name)
            todo += depends[name]
    return {"Name": app.cell(1) or app.cell(0), "Description": "", "Maintainer": ctx.data.get("package", {}).get("maintainer") or "Customer",
            "Icon": "", "IconName": "", "Color": "#FFAC07", "Version": "0.1.0",
            "RequiredPlatformVersion": (ctx.data.get("environment") or {}).get("platformVersion") or "", "MarketplaceLink": "",
            "HelpLink": "", "OrderLink": "", "SupportEmail": "", "Code": app.cell(0),
            "Packages": [{"UId": uids[row.cell(0)], "Name": row.cell(0)} for row in ctx.manifest.packages if row.cell(0) in listed]}


def scaffold(task: Path | str, project: Path | str | None = None, env: str | None = None, dry_run: bool = False,
             rows_of=None, run=None) -> tuple[list[str], int]:
    """The workspace (clio create-workspace --empty when `.clio/workspaceSettings.json` is missing: .build-props, .solution,
    the solutions), architecture.json from the packages block when missing, every package in level order (level 3 an
    assembly package, the others plain), workspaceSettings Packages, and the application package's Files/app-descriptor.json.
    `rows_of(sql)`: a site select for a platform dependency's UId (environment.clioName's when None)."""
    from project import clio_call, read_json  # the tools folder is on sys.path for the CLI and the MCP server
    from scaffold.scaffold import create_package
    ctx = Context(task, project)
    m, lines = ctx.manifest, []
    if not m.application or not m.packages:
        return ["stop: the manifest needs an application row and a packages block"], 1
    run = run or subprocess.run
    settings = ctx.ws / ".clio" / "workspaceSettings.json"
    if settings.is_file():
        lines.append("workspace: exists")
    else:
        if not dry_run:
            ctx.ws.parent.mkdir(parents=True, exist_ok=True)
            clio_call(run, ["create-workspace", ctx.ws.name, "--empty", "--directory", str(ctx.ws.parent), "--force"], ctx.ws.parent)
        lines.append(f"workspace: {'would create' if dry_run else 'created'} (clio create-workspace --empty: .build-props, .solution)")
    if ctx.arch.is_file():
        lines.append(f"{ctx.arch.name}: exists")
    else:
        cfg = _architecture(ctx)
        if not dry_run:
            ctx.arch.write_text(json.dumps({"levels": cfg.data["levels"], "rules": cfg.data["rules"]}, indent=2) + "\n", encoding="utf-8")
        lines.append(f"{ctx.arch.name}: {'would write' if dry_run else 'wrote'} {len(cfg.data['levels'])} level(s) from the packages block")
    if dry_run:  # no site call in a dry run: a platform dependency's UId is not needed to list the paths
        rows_of = lambda sql: [{"Name": n, "UId": "", "Version": ""} for n in re.findall(r"'([^']+)'", sql)]  # noqa: E731
    elif rows_of is None:
        clio_name = (ctx.data.get("environment") or {}).get("clioName")
        if env or clio_name:
            from .clio import Clio
            rows_of = Clio(env or clio_name).execute_sql_rows
    maintainer = ctx.data.get("package", {}).get("maintainer") or "Customer"
    for row in sorted(m.packages, key=lambda r: (r.cell(1), r.line)):
        pkg = ctx.ws / "packages" / row.cell(0)
        if (pkg / "descriptor.json").is_file():
            lines.append(f"{row.cell(0)}: exists")
            continue
        try:
            paths = create_package(ctx.ws, row.cell(0), maintainer, row.ids(2), rows_of, run, dry_run, assembly=row.cell(1) == "3")
        except (ValueError, FileExistsError) as exc:
            return lines + [str(exc) if str(exc).startswith("stop:") else f"stop: {exc}"], 1
        lines.append(f"{row.cell(0)}: {'would write' if dry_run else 'wrote'} level {row.cell(1)}"
                     + (" assembly package" if row.cell(1) == "3" else " package") + f" ({len(paths)} paths)")
    if settings.is_file() and not dry_run:
        data = read_json(settings)
        names = list(dict.fromkeys([*(data.get("Packages") or []), *(r.cell(0) for r in m.packages)]))
        if names != data.get("Packages"):
            data["Packages"] = names
            settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            lines.append(f"workspace settings: Packages {', '.join(names)}")
    target = ctx.ws / "packages" / m.application.cell(3) / "Files" / "app-descriptor.json"
    if dry_run:
        lines.append(f"application {m.application.cell(0)}: would write {m.application.cell(3)}/Files/app-descriptor.json")
        return lines, 0
    uids = {row.cell(0): Descriptor(ctx.ws / "packages" / row.cell(0) / "descriptor.json").data["UId"] for row in m.packages}
    text = json.dumps(app_descriptor(ctx, uids), indent=2) + "\n"
    if target.is_file() and target.read_text(encoding="utf-8-sig") == text:
        lines.append(f"application {m.application.cell(0)}: exists")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        lines.append(f"application {m.application.cell(0)}: wrote {m.application.cell(3)}/Files/app-descriptor.json ({len(json.loads(text)['Packages'])} packages)")
    return lines, 0
