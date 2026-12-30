"""The one door of the oracle tests to the index and its SQLite store.

No other file under `tests/index/` imports `crt_ep.infrastructure.index` or `crt_ep.infrastructure.legacy`.
T04 moves the index modules and touches only this file.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT.parent / "creatio-knowledge-base" / "no-code" / "tools"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TOOLS) not in sys.path:
    sys.path.append(str(TOOLS))

from crt_ep.application.index import plan  # noqa: E402
from crt_ep.domain.schema.identity import NodeId, key_of  # noqa: E402
from crt_ep.infrastructure.index import store  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402
from crt_ep.interfaces import index as door  # noqa: E402

TABLES = ("packages", "nodes", "files", "edges", "refs", "captions")
_THIS = Path(__file__).resolve()


def store_path(workspace: Path) -> Path:
    """Where the workspace's SQLite store lives."""
    return Path(workspace) / store.INDEX_DIR / store.STORE_NAME


def checkpoint(db: Path) -> None:
    """Flush WAL pages into the main SQLite file so a copy of the folder is self-contained."""
    con = sqlite3.connect(db)
    try:
        con.execute("pragma wal_checkpoint(truncate)")
        con.execute("pragma journal_mode = delete")
    finally:
        con.close()


def _path_variants(workspace: Path | None) -> tuple[str, ...]:
    if not workspace:
        return ()
    ws = Path(workspace)
    resolved = ws.resolve()
    return tuple(sorted(dict.fromkeys((str(ws), str(resolved), ws.as_posix(), resolved.as_posix())), key=len, reverse=True))


def _strip_workspace_path(text: str, workspace: Path | None, variants: tuple[str, ...] | None = None) -> str:
    if not text:
        return text
    if variants is None:
        variants = _path_variants(workspace)
    for raw in variants:
        if raw in text:
            text = text.replace(raw, "<WS>")
    return text


def _strip_ws_value(value, variants: tuple[str, ...]):
    if not variants:
        return value
    if isinstance(value, str):
        for raw in variants:
            if raw in value:
                value = value.replace(raw, "<WS>")
        return value
    if isinstance(value, list):
        return [_strip_ws_value(item, variants) for item in value]
    if isinstance(value, dict):
        return {k: _strip_ws_value(v, variants) for k, v in value.items()}
    return value


def read_store(db: Path, workspace: Path | None = None) -> dict:
    """Read every compared table directly with plain sqlite3, leaving out what is of one save: refreshed_at, built, seconds, the format of the store and the workspace path.
    A script beside a schema of its name is called `SqlScripts/<name>` in every table."""
    db = Path(db)
    empty = {table: [] for table in TABLES} | {"marks": {}}
    if not db.is_file():
        return empty
    variants = _path_variants(workspace)
    try:
        con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
    except sqlite3.OperationalError:
        con = sqlite3.connect(db, isolation_level=None)
    try:
        con.execute("begin")
        have = {row[0] for row in con.execute("select name from sqlite_master where type in ('table', 'view')")}
        out: dict = {table: [] for table in TABLES}
        marks: dict[str, dict[str, str]] = {}  # what a package says of itself: the names it was matched with, the look it is in line with
        if "packages" in have:
            for name, uid, version, depends_on, culture, cultures, unreadable, raw_head in con.execute(
                "select name, uid, version, depends_on, culture, cultures, unreadable, head from packages"
            ):
                head = json.loads(raw_head) if raw_head else {}
                head.pop("built", None)
                head.pop("seconds", None)
                head.pop("store", None)
                for own in ("save", "strings", "descriptor"):  # of one save, and of the times of the files
                    head.pop(own, None)
                marks[name] = {mark: head.pop(mark, "") for mark in ("names", "seen")}
                head = _strip_ws_value(head, variants)
                out["packages"].append([
                    name, uid, version, depends_on, culture, cultures, unreadable,
                    json.dumps(head, sort_keys=True, ensure_ascii=False),
                ])
        shared = set(con.execute("select package, name from nodes group by package, name having count(*) > 1")) if "nodes" in have else set()

        def label(package: str, collection: str, name: str) -> str:
            return f"SqlScripts/{name}" if collection == "SqlScripts" and (package, name) in shared else name

        def named(rows) -> list[list]:
            return [[package, label(package, collection, node), *rest] for package, collection, node, *rest in rows]

        if "nodes" in have:
            for package, collection, kind, name, uid, caption, summary, parent, raw_entry in con.execute(
                "select package, collection, kind, name, uid, caption, summary, parent, entry from nodes"
            ):
                entry = _strip_ws_value(json.loads(raw_entry), variants) if raw_entry else {}
                out["nodes"].append([
                    package, kind, label(package, collection, name), uid,
                    _strip_workspace_path(caption, None, variants) if isinstance(caption, str) else caption,
                    _strip_workspace_path(summary, None, variants) if isinstance(summary, str) else summary,
                    parent,
                    json.dumps(entry, sort_keys=True, ensure_ascii=False),
                ])
        if "files" in have:
            out["files"] = named(con.execute("select package, collection, node, path, size, mtime from files"))
        if "edges" in have:
            out["edges"] = named(con.execute("select package, collection, node, to_kind, to_name, to_uid, via, ref, detail from edges"))
        if "refs" in have:
            out["refs"] = named(con.execute("select package, collection, node, to_name from refs"))
        if "captions" in have:
            out["captions"] = [
                [package, node, kind, key, culture, _strip_workspace_path(text, None, variants) if isinstance(text, str) else text]
                for package, node, kind, key, culture, text in named(con.execute(
                    "select package, collection, node, kind, key, culture, text from captions"
                ))
            ]
        out["marks"] = marks
        return out
    finally:
        try:
            con.execute("commit")
        except sqlite3.OperationalError:
            pass
        con.close()


@contextmanager
def _glob_order(folder_suffix: str | None, order: str | None):
    """Order what `*.js` finds in one folder, as another file system would. It is put in below the bridge, which has the last word."""
    if not folder_suffix or not order:
        yield
        return
    prev, suffix = kinds._written_down, folder_suffix.replace("\\", "/").lower()

    def ordered(recorder, folder: Path, pattern: str, found: list[Path]):
        if pattern == "*.js" and folder.as_posix().lower().endswith(suffix):
            found = sorted(found, key=lambda p: p.name.lower(), reverse=(order == "desc"))
        return prev(recorder, folder, pattern, found)

    kinds._written_down = ordered
    try:
        yield
    finally:
        kinds._written_down = prev


def refresh_workspace(workspace: Path, *, project: Path | None = None, rebuild: bool = False,
                      glob_folder: str | None = None, glob_order: str | None = None) -> dict:
    """Refresh every package of `workspace` in place."""
    ws_path = Path(workspace)
    with _glob_order(glob_folder, glob_order):
        try:
            if project is not None or rebuild:
                text = door.index_workspace(ws_path, rebuild=rebuild, project=str(project) if project else None)
                return {"ok": True, "text": text}
            with door.refreshed(ws_path) as (_, done, _):
                return {"ok": True, "stale": [done.stale] if done.stale else []}
        except FileNotFoundError as exc:
            return {"ok": False, "error": f"FileNotFoundError: {_strip_workspace_path(str(exc), ws_path)}"}


def _refresh_alone(package: Path, rebuild: bool = False) -> dict:
    """What changed in one package, the first twenty names of each sort. It is a workspace of one: there is no other way in. A store that refuses is an
    error here."""
    said = door.index_workspace(package, rebuild=rebuild).splitlines()
    named = {title: names.partition(" ... +")[0].split(", ") for title, colon, names in (line.strip().partition(": ") for line in said if line.startswith("    "))}
    return {title: named.get(title, []) for title in ("added", "changed", "removed")}


def refresh_package(package: Path, *, rebuild: bool = False, glob_folder: str | None = None, glob_order: str | None = None) -> dict:
    """Refresh one package alone."""
    with _glob_order(glob_folder, glob_order):
        return {"ok": True, "changes": _refresh_alone(Path(package), rebuild)}


def package_lines(package: Path, kind: str = "") -> list[str]:
    """The lines of a package."""
    return door.package_lines(package, kind).splitlines()


def dependents(workspace: Path, name: str) -> list[list]:
    """The ordered dependents of `name` as plain JSON-friendly lists."""
    with door.refreshed(Path(workspace)) as (_, done, _):
        return [[user.node.package, user.kind, key_of(user.node), user.edge.as_dict()] for user in done.store.dependents(NodeId("", "Schemas", name))]


def find_schema(workspace: Path, name: str) -> str:
    """Call `find_schema` on `workspace`."""
    try:
        return _strip_workspace_path(door.find_schema(Path(workspace), name), Path(workspace))
    except FileNotFoundError as exc:
        return f"FileNotFoundError: {_strip_workspace_path(str(exc), Path(workspace))}"


def index_format() -> int:
    """Current `INDEX_FORMAT` integer."""
    return plan.INDEX_FORMAT


def _sha256_lf(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def versioned_sources() -> dict[str, dict[str, str]]:
    """Normalized SHA-256 digests of every watched extractor, resolution, and stock catalogue source."""
    repo = ROOT.parent
    cs = TOOLS / "creatio_schemas"
    ep = ROOT / "crt_ep"
    groups: dict[str, list[Path]] = {
        "extractors": sorted([
            cs / "__init__.py",
            cs / "classicui" / "__init__.py",
            cs / "classicui" / "schema.py",
            cs / "csharp" / "__init__.py",
            cs / "csharp" / "source.py",
            cs / "data" / "__init__.py",
            cs / "data" / "binding.py",
            cs / "dcm" / "__init__.py",
            cs / "dcm" / "schema.py",
            cs / "describe" / "__init__.py",
            cs / "describe" / "body.py",
            cs / "describe" / "columns_resolve.py",
            cs / "describe" / "core.py",
            cs / "describe" / "deps.py",
            cs / "describe" / "index.py",
            cs / "describe" / "merge.py",  # deps.py reads the modules of a Classic page with its js_string_list
            cs / "describe" / "queries.py",
            cs / "describe" / "registry.py",
            cs / "diff.py",
            cs / "expressions" / "__init__.py",
            cs / "expressions" / "conditions.py",
            cs / "expressions" / "metapath.py",
            cs / "expressions" / "render.py",
            cs / "files.py",
            cs / "filters.py",
            cs / "page" / "__init__.py",
            cs / "page" / "schema.py",
            cs / "process" / "__init__.py",
            cs / "process" / "catalog.py",
            cs / "process" / "expressions.py",
            cs / "process" / "schema.py",
            cs / "resources.py",
            cs / "rules" / "__init__.py",
            cs / "rules" / "actions.py",
            cs / "rules" / "builder.py",
            cs / "rules" / "cases.py",
            cs / "rules" / "engine.py",
            cs / "rules" / "merge.py",
            cs / "rules" / "model.py",
            cs / "rules" / "schema.py",
            cs / "rules" / "storage.py",
            cs / "schema.py",
            cs / "sqlscript.py",
            cs / "text.py",
            cs / "usertask" / "__init__.py",
            cs / "usertask" / "schema.py",
            ep / "application" / "index" / "build.py",
            ep / "application" / "ports" / "files.py",
            ep / "application" / "ports" / "kinds.py",
            ep / "application" / "ports" / "store.py",
            ep / "domain" / "csharp" / "outline.py",
            ep / "domain" / "schema" / "references.py",
            ep / "infrastructure" / "files" / "csharp.py",
            ep / "infrastructure" / "files" / "files.py",
            ep / "infrastructure" / "legacy" / "kinds.py",
            ep / "shared" / "text.py",
        ]),
        "resolution": sorted([
            cs / "entity" / "__init__.py",
            cs / "entity" / "hierarchy.py",
            cs / "entity" / "schema.py",
            cs / "workspace.py",
            ep / "application" / "index" / "coordinator.py",
            ep / "application" / "index" / "inputs.py",
            ep / "application" / "index" / "plan.py",
            ep / "application" / "index" / "symbols.py",
            ep / "domain" / "package" / "model.py",
            ep / "domain" / "schema" / "identity.py",
            ep / "domain" / "schema" / "model.py",
            ep / "domain" / "schema" / "names.py",  # the rule names are compared by
            ep / "infrastructure" / "files" / "formats.py",
            ep / "infrastructure" / "files" / "project.py",
            ep / "infrastructure" / "files" / "look.py",
            ep / "infrastructure" / "files" / "scan.py",
            ep / "infrastructure" / "files" / "store.py",
            ep / "infrastructure" / "files" / "workspace.py",
            ep / "infrastructure" / "index" / "store.py",
            ep / "infrastructure" / "index" / "tables.py",
            ep / "infrastructure" / "site" / "installation.py",
            ep / "interfaces" / "index.py",  # it hands in the culture of the project
        ]),
        "stock_catalogue": sorted([
            cs / "entity" / "catalog.py",
            *(cs / "entity" / "assets").glob("*.json"),
        ]),
    }
    return {
        group: {path.relative_to(repo).as_posix(): _sha256_lf(path) for path in paths}
        for group, paths in groups.items()
    }


def loaded_index_modules(workspace: Path) -> set[str]:
    """Build `workspace` (with `project.json` when present) and return repo-relative paths of all loaded `creatio_schemas` / `crt_ep` modules."""
    repo = ROOT.parent
    ws = Path(workspace)
    pjson = ws / "project.json"
    refresh_workspace(ws, project=pjson if pjson.is_file() else None)
    out: set[str] = set()
    for name, mod in list(sys.modules.items()):
        if not (name == "creatio_schemas" or name.startswith("creatio_schemas.") or name == "crt_ep" or name.startswith("crt_ep.")):
            continue
        mfile = getattr(mod, "__file__", None)
        if not mfile:
            continue
        try:
            rel = Path(mfile).resolve().relative_to(repo).as_posix()
        except ValueError:
            continue
        out.add(rel)
    return out


# ---------- fault injection & concurrency doors (Run 2 stops) ----------

class InjectedStopError(Exception):
    """Dedicated exception raised by stop hooks so an unrelated RuntimeError can never pass as an injected stop."""


SAVE_WRITE_BOUNDARIES: tuple[str, ...] = (
    "delete from nodes",
    "delete from files",
    "delete from edges",
    "delete from captions",
    "delete from refs",
    "insert or replace into packages",
    "insert into nodes",
    "insert into files",
    "insert into edges",
    "insert into captions",
    "insert into refs",
    "before_commit",
)


class _ConnProxy:
    """Thin proxy around sqlite3.Connection so tests can intercept every statement and the pre-commit boundary."""

    def __init__(self, real: sqlite3.Connection, *, on_boundary: Callable[[str], None] | None = None):
        self._real = real
        self._on_boundary = on_boundary
        self._in_tx = False

    def __enter__(self):
        self._in_tx = True
        self._real.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._in_tx = False
        if exc_type is None and self._on_boundary is not None:
            try:
                self._on_boundary("before_commit")
            except BaseException as err:
                self._real.__exit__(type(err), err, err.__traceback__)
                raise
        return self._real.__exit__(exc_type, exc, tb)

    def execute(self, sql, *args, **kwargs):
        if self._in_tx and self._on_boundary is not None and isinstance(sql, str):
            self._on_boundary(sql.strip().lower())
        return self._real.execute(sql, *args, **kwargs)

    def executemany(self, sql, *args, **kwargs):
        if self._in_tx and self._on_boundary is not None and isinstance(sql, str):
            self._on_boundary(sql.strip().lower())
        return self._real.executemany(sql, *args, **kwargs)

    def commit(self):
        return self._real.commit()

    def close(self):
        return self._real.close()


@contextmanager
def patch_mid_write_crash(boundary: str = "before_commit"):
    """Crash the first write transaction inside `save` when it reaches `boundary` (statement prefix or `before_commit`)."""
    real_connect = store.connect
    state = {"fired": 0, "boundary": boundary}

    def hooked(path: Path, write: bool = True):
        con = real_connect(path, write=write)
        if not write:
            return con

        def on_boundary(kind: str) -> None:
            if not state["fired"] and (kind == boundary or kind.startswith(boundary)):
                state["fired"] += 1
                raise InjectedStopError(f"injected mid-write crash at {boundary}")

        return _ConnProxy(con, on_boundary=on_boundary)

    store.connect = hooked
    try:
        yield state
    finally:
        store.connect = real_connect


@contextmanager
def patch_between_packages_crash(after_saves: int = 1):
    """Allow `after_saves` calls to `save`, then raise `InjectedStopError` before saving the next package."""
    real_save = store.SqliteStore.save
    state = {"saves": 0, "crashed": False}

    def hooked(self, package: str, *given) -> None:
        if state["saves"] >= after_saves:
            state["crashed"] = True
            raise InjectedStopError(f"injected crash before saving {package}")
        real_save(self, package, *given)
        state["saves"] += 1

    store.SqliteStore.save = hooked
    try:
        yield state
    finally:
        store.SqliteStore.save = real_save


@contextmanager
def patch_save_locked(main_db: Path, message: str = "database is locked"):
    """Fail saves to `main_db` with `sqlite3.OperationalError`, counting refusals and letting scratch-store saves proceed."""
    real_save = store.SqliteStore.save
    target = Path(main_db).resolve()
    state = {"refused": 0}

    def hooked(self, *given) -> None:
        if self.path.resolve() == target:
            state["refused"] += 1
            raise sqlite3.OperationalError(message)
        real_save(self, *given)

    store.SqliteStore.save = hooked
    try:
        yield state
    finally:
        store.SqliteStore.save = real_save


@contextmanager
def patch_before(name: str, callback: Callable[[], None], when: Callable[..., bool] = lambda *given: True):
    """Run `callback` once, right before the store does `name` for the first time that `when` says yes to its arguments."""
    real = getattr(store.SqliteStore, name)
    state = {"fired": 0}

    def hooked(self, *given):
        if not state["fired"] and when(*given):
            state["fired"] += 1
            callback()
        return real(self, *given)

    setattr(store.SqliteStore, name, hooked)
    try:
        yield state
    finally:
        setattr(store.SqliteStore, name, real)


@contextmanager
def patch_on_build_item(target_name: str, callback: Callable[[], None]):
    """Run `callback` once right before `kinds.build_item` reads `target_name`."""
    real_build = kinds.CurrentReaders.build_item
    state = {"fired": 0}

    def hooked(self, node: NodeId, *args, **kwargs):
        if not state["fired"] and node.name == target_name:
            state["fired"] += 1
            callback()
        return real_build(self, node, *args, **kwargs)

    kinds.CurrentReaders.build_item = hooked
    try:
        yield state
    finally:
        kinds.CurrentReaders.build_item = real_build


@contextmanager
def patch_mid_write_pause(boundary: str, started: threading.Event, release: threading.Event):
    """Pause the writer inside `save` at `boundary` until `release` is set; records wait result."""
    real_connect = store.connect
    state = {"fired": 0, "released": False}

    def hooked(path: Path, write: bool = True):
        con = real_connect(path, write=write)
        if not write:
            return con

        def on_boundary(kind: str) -> None:
            if not state["fired"] and (kind == boundary or kind.startswith(boundary)):
                state["fired"] += 1
                started.set()
                state["released"] = release.wait(timeout=15)

        return _ConnProxy(con, on_boundary=on_boundary)

    store.connect = hooked
    try:
        yield state
    finally:
        store.connect = real_connect


class PackageHandle:
    """One package, so that a test can refresh it again after a refusal. Nothing of a refused refresh is kept any more."""

    def __init__(self, package: Path):
        self._package = Path(package)

    def refresh(self, rebuild: bool = False) -> dict:
        return _refresh_alone(self._package, rebuild=rebuild)


def open_package_handle(package: Path) -> PackageHandle:
    """Create a persistent `PackageHandle` for `package`."""
    return PackageHandle(package)


def run_killed_mid_write(workspace: Path, boundary: str = "before_commit", *, inject: bool = True) -> dict:
    """Spawn a child process that enters `save`, acknowledges `boundary`, and hard-exits via `os._exit(99)`."""
    cmd = [sys.executable, str(_THIS), "--kill-mid-write", str(Path(workspace).resolve()), boundary, "1" if inject else "0"]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=_subprocess_env(), timeout=30)
    return {
        "returncode": done.returncode,
        "reached": "at_boundary" in done.stdout.splitlines(),
        "stdout": done.stdout.strip(),
        "stderr": done.stderr.strip(),
    }


def is_wal_pragma(sql: str | None) -> bool:
    """True when `sql` sets `pragma journal_mode = wal`, ignoring case and spacing."""
    return isinstance(sql, str) and "".join(sql.lower().split()) == "pragmajournal_mode=wal"


def run_locked_new_store(workspace: Path, pkg_name: str, *, hold_lock: bool = True) -> dict:
    """Deterministically hold a RESERVED lock (`BEGIN IMMEDIATE`) right before `pragma journal_mode = wal` on a brand-new
    store during a refresh. Proves the lock was held at the WAL pragma even when nothing fails, and binds
    `failed_sql` strictly to the escaping exception."""
    db = store_path(workspace)
    holder: list[sqlite3.Connection] = []
    real_sqlite3 = store.sqlite3
    exc_sql: dict[int, str] = {}
    info: dict = {"error": None, "failed_sql": None, "wal_seen": False, "lock_held_at_wal": False}

    class _TracingConn:
        def __init__(self, real: sqlite3.Connection):
            self._real = real

        def __enter__(self):
            self._real.__enter__()
            return self

        def __exit__(self, exc_type, exc, tb):
            return self._real.__exit__(exc_type, exc, tb)

        def create_function(self, *args, **kwargs):
            return self._real.create_function(*args, **kwargs)

        def execute(self, sql, *args, **kwargs):
            if isinstance(sql, str) and is_wal_pragma(sql):
                info["wal_seen"] = True
                if hold_lock and not holder:
                    h = real_sqlite3.connect(db, isolation_level=None)
                    h.execute("begin immediate")
                    holder.append(h)
                    info["lock_held_at_wal"] = True
            try:
                return self._real.execute(sql, *args, **kwargs)
            except sqlite3.OperationalError as exc:
                if isinstance(sql, str):
                    exc_sql[id(exc)] = " ".join(sql.strip().lower().split())
                raise

        def executemany(self, sql, *args, **kwargs):
            return self._real.executemany(sql, *args, **kwargs)

        def commit(self):
            return self._real.commit()

        def close(self):
            return self._real.close()

    class _SqliteProxy:
        def __getattr__(self, name: str):
            return getattr(real_sqlite3, name)

        def connect(self, *args, **kwargs):
            return _TracingConn(real_sqlite3.connect(*args, **kwargs))

    store.sqlite3 = _SqliteProxy()
    try:
        try:
            _refresh_alone(Path(workspace) / "packages" / pkg_name)
        except Exception as exc:  # noqa: BLE001 - capture exact escaping error and its own SQL statement
            info["error"] = f"{type(exc).__name__}: {exc}"
            info["failed_sql"] = exc_sql.get(id(exc))
    finally:
        store.sqlite3 = real_sqlite3
        for h in holder:
            try:
                h.execute("rollback")
            except sqlite3.OperationalError:
                pass
            h.close()
    return info


def spawn_barrier_refresh(workspace: Path, *, inject: bool = True) -> tuple[subprocess.Popen, bool]:
    """Start a child process that pauses INSIDE a refresh (at `save`) and emits `inside` before waiting for `go`."""
    proc = subprocess.Popen(
        [sys.executable, str(_THIS), "--barrier", str(Path(workspace).resolve()), "1" if inject else "0"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=_subprocess_env(),
    )
    assert proc.stdout is not None
    signal = proc.stdout.readline().strip()
    return proc, signal == "inside"


def dispatch(req: dict) -> dict:
    """Run one request in this process."""
    op = req["op"]
    if op == "refresh_workspace":
        project = Path(req["project"]) if req.get("project") else None
        return refresh_workspace(
            Path(req["workspace"]),
            project=project,
            rebuild=bool(req.get("rebuild")),
            glob_folder=req.get("glob_folder"),
            glob_order=req.get("glob_order"),
        )
    if op == "refresh_package":
        return refresh_package(
            Path(req["package"]),
            rebuild=bool(req.get("rebuild")),
            glob_folder=req.get("glob_folder"),
            glob_order=req.get("glob_order"),
        )
    if op == "package_lines":
        return {"lines": package_lines(Path(req["package"]), req.get("kind", ""))}
    if op == "dependents":
        return {"dependents": dependents(Path(req["workspace"]), req["name"])}
    if op == "find_schema":
        return {"text": find_schema(Path(req["workspace"]), req["name"])}
    raise ValueError(f"unknown op: {op}")


def _subprocess_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(TOOLS)])
    env["PYTHONUTF8"] = "1"
    return env


def cli_call(req: dict) -> dict:
    """Execute one operation in a brand-new Python process (the command-line user model)."""
    done = subprocess.run(
        [sys.executable, str(_THIS), "--call"],
        input=json.dumps(req),
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=_subprocess_env(),
    )
    if done.returncode != 0:
        raise RuntimeError(f"cli_call({req['op']}) failed:\n{done.stderr}")
    return json.loads(done.stdout)


class RefWorker:
    """One persistent second process that rebuilds copies of workspaces without a store."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._write_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[int, Future] = {}
        self._next_id = 0
        self._reader: threading.Thread | None = None

    def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            for line in self._proc.stdout:
                line = line.strip()
                if not line:
                    continue
                resp = json.loads(line)
                req_id = resp.pop("id")
                with self._pending_lock:
                    fut = self._pending.pop(req_id, None)
                if fut is not None and not fut.done():
                    fut.set_result(resp)
        finally:
            err = ""
            if self._proc is not None and self._proc.stderr is not None:
                try:
                    err = self._proc.stderr.read()
                except OSError:
                    err = ""
            with self._pending_lock:
                leftover = list(self._pending.values())
                self._pending.clear()
            for fut in leftover:
                if not fut.done():
                    fut.set_exception(RuntimeError(f"reference worker exited unexpectedly:\n{err}"))

    def __enter__(self) -> RefWorker:
        self._proc = subprocess.Popen(
            [sys.executable, str(_THIS), "--worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=_subprocess_env(),
        )
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        return self

    def __exit__(self, *_) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin:
                with self._write_lock:
                    self._proc.stdin.write(json.dumps({"op": "quit"}) + "\n")
                    self._proc.stdin.flush()
                    self._proc.stdin.close()
        except OSError:
            pass
        if self._reader is not None:
            self._reader.join(timeout=15)
            self._reader = None
        self._proc.wait(timeout=15)
        self._proc = None

    def rebuild(self, workspace: Path, *, project: bool = False, dependents_of: str | None = None,
                glob_folder: str | None = None, glob_order: str | None = None) -> dict:
        """Copy `workspace` without `.creatio-index` to a fresh path in the worker process, build, read, and return its snapshot."""
        assert self._proc is not None and self._proc.stdin and self._proc.stdout
        fut: Future = Future()
        with self._pending_lock:
            self._next_id += 1
            req_id = self._next_id
            self._pending[req_id] = fut
        req = {
            "id": req_id,
            "op": "rebuild",
            "src": str(Path(workspace).resolve()),
            "project": project,
            "dependents_of": dependents_of,
            "glob_folder": glob_folder,
            "glob_order": glob_order,
        }
        with self._write_lock:
            self._proc.stdin.write(json.dumps(req) + "\n")
            self._proc.stdin.flush()
        resp = fut.result()
        if "exception" in resp:
            raise RuntimeError(f"reference worker error:\n{resp['exception']}")
        return resp


def _hardlink_or_copy(src: str, dst: str) -> str:
    try:
        os.link(src, dst)
        return dst
    except OSError:
        return shutil.copy2(src, dst)


def _handle_rebuild(root: Path, slot: int, req: dict, write_lock: threading.Lock) -> None:
    copy_ws = root / f"ws_{slot}"
    try:
        shutil.copytree(req["src"], copy_ws, ignore=shutil.ignore_patterns(store.INDEX_DIR), copy_function=_hardlink_or_copy)
        project_file = copy_ws / "project.json" if req.get("project") and (copy_ws / "project.json").is_file() else None
        res = refresh_workspace(
            copy_ws,
            project=project_file,
            glob_folder=req.get("glob_folder"),
            glob_order=req.get("glob_order"),
        )
        snap = read_store(store_path(copy_ws), copy_ws)
        out: dict = {"id": req["id"], "result": res, "snapshot": snap}
        if req.get("dependents_of") and res.get("ok"):
            out["dependents"] = dependents(copy_ws, req["dependents_of"])
    except Exception as exc:  # noqa: BLE001 - propagate worker errors cleanly
        out = {"id": req["id"], "exception": f"{type(exc).__name__}: {exc}"}
    with write_lock:
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def _run_worker() -> int:
    counter = 0
    write_lock = threading.Lock()
    in_flight: list[Future] = []
    with tempfile.TemporaryDirectory(prefix="crt-ep-ref-", ignore_cleanup_errors=True) as base:
        root = Path(base)
        with ThreadPoolExecutor(max_workers=2) as pool:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                req = json.loads(line)
                if req.get("op") == "quit":
                    break
                counter += 1
                in_flight = [f for f in in_flight if not f.done()]
                if req.get("glob_folder"):
                    for f in in_flight:
                        f.result()
                    in_flight.clear()
                    _handle_rebuild(root, counter, req, write_lock)
                else:
                    in_flight.append(pool.submit(_handle_rebuild, root, counter, req, write_lock))
            for f in in_flight:
                f.result()
    return 0


def main(argv: list[str]) -> int:
    if argv == ["--worker"]:
        return _run_worker()
    if argv == ["--call"]:
        req = json.loads(sys.stdin.read())
        sys.stdout.write(json.dumps(dispatch(req), ensure_ascii=False))
        return 0
    if len(argv) == 3 and argv[0] == "--barrier":
        ws = Path(argv[1])
        inject = argv[2] == "1"
        if inject:
            real_save = store.SqliteStore.save
            paused = False

            def pause_inside(self, *given) -> None:
                nonlocal paused
                if not paused:
                    paused = True
                    sys.stdout.write("inside\n")
                    sys.stdout.flush()
                    sys.stdin.readline()
                real_save(self, *given)

            store.SqliteStore.save = pause_inside
            try:
                res = refresh_workspace(ws)
            finally:
                store.SqliteStore.save = real_save
        else:
            res = refresh_workspace(ws)
        sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return 0
    if len(argv) == 4 and argv[0] == "--kill-mid-write":
        ws = Path(argv[1])
        boundary = argv[2]
        inject = argv[3] == "1"
        if inject:
            real_connect = store.connect
            fired = False

            def kill_connect(path: Path, write: bool = True):
                con = real_connect(path, write=write)
                if not write:
                    return con

                def on_boundary(kind: str) -> None:
                    nonlocal fired
                    if not fired and (kind == boundary or kind.startswith(boundary)):
                        fired = True
                        sys.stdout.write("at_boundary\n")
                        sys.stdout.flush()
                        os._exit(99)

                return _ConnProxy(con, on_boundary=on_boundary)

            store.connect = kill_connect
            try:
                refresh_workspace(ws)
            finally:
                store.connect = real_connect
        else:
            refresh_workspace(ws)
        return 0
    raise SystemExit(f"usage: {Path(__file__).name} --worker | --call | --barrier <ws> <0|1> | --kill-mid-write <ws> <boundary> <0|1>")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
