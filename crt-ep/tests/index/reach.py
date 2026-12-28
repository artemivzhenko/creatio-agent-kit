"""The one door of the oracle tests to the index and its SQLite store.

No other file under `tests/index/` imports `crt_ep.infrastructure.index` or `crt_ep.infrastructure.legacy`.
T04 moves the index modules and touches only this file.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT.parent / "creatio-knowledge-base" / "no-code" / "tools"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TOOLS) not in sys.path:
    sys.path.append(str(TOOLS))

from crt_ep.infrastructure.index import index, store  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402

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


def _strip_workspace_path(text: str, workspace: Path | None) -> str:
    if not workspace or not text:
        return text
    ws = Path(workspace)
    variants = dict.fromkeys((str(ws), str(ws.resolve()), ws.as_posix(), ws.resolve().as_posix()))
    for raw in sorted(variants, key=len, reverse=True):
        text = text.replace(raw, "<WS>")
    return text


def _strip_ws_value(value, workspace: Path | None):
    if isinstance(value, str):
        return _strip_workspace_path(value, workspace)
    if isinstance(value, list):
        return [_strip_ws_value(item, workspace) for item in value]
    if isinstance(value, dict):
        return {k: _strip_ws_value(v, workspace) for k, v in value.items()}
    return value


def read_store(db: Path, workspace: Path | None = None) -> dict:
    """Read every compared table directly with plain sqlite3, leaving out refreshed_at, built, seconds and the workspace path."""
    db = Path(db)
    empty = {table: [] for table in TABLES} | {"touched": {}}
    if not db.is_file():
        return empty
    try:
        con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.OperationalError:
        con = sqlite3.connect(db)
    try:
        have = {row[0] for row in con.execute("select name from sqlite_master where type in ('table', 'view')")}
        out: dict = {table: [] for table in TABLES}
        touched: dict[str, list[str]] = {}
        if "packages" in have:
            for name, uid, version, depends_on, culture, cultures, unreadable, raw_head in con.execute(
                "select name, uid, version, depends_on, culture, cultures, unreadable, head from packages"
            ):
                head = json.loads(raw_head) if raw_head else {}
                head.pop("built", None)
                head.pop("seconds", None)
                pending = head.pop("touched", [])
                touched[name] = list(pending) if isinstance(pending, list) else []
                head = _strip_ws_value(head, workspace)
                out["packages"].append([
                    name, uid, version, depends_on, culture, cultures, unreadable,
                    json.dumps(head, sort_keys=True, ensure_ascii=False),
                ])
        if "nodes" in have:
            for package, kind, name, uid, caption, summary, parent, raw_entry in con.execute(
                "select package, kind, name, uid, caption, summary, parent, entry from nodes"
            ):
                entry = _strip_ws_value(json.loads(raw_entry), workspace) if raw_entry else {}
                out["nodes"].append([
                    package, kind, name, uid,
                    _strip_workspace_path(caption, workspace) if isinstance(caption, str) else caption,
                    _strip_workspace_path(summary, workspace) if isinstance(summary, str) else summary,
                    parent,
                    json.dumps(entry, sort_keys=True, ensure_ascii=False),
                ])
        if "files" in have:
            out["files"] = [list(row) for row in con.execute("select package, node, path, size, mtime from files")]
        if "edges" in have:
            out["edges"] = [
                list(row)
                for row in con.execute("select package, node, to_kind, to_name, to_uid, via, ref, detail from edges")
            ]
        if "refs" in have:
            out["refs"] = [list(row) for row in con.execute("select package, node, to_name from refs")]
        if "captions" in have:
            out["captions"] = [
                [package, node, kind, key, culture, _strip_workspace_path(text, workspace) if isinstance(text, str) else text]
                for package, node, kind, key, culture, text in con.execute(
                    "select package, node, kind, key, culture, text from captions"
                )
            ]
        out["touched"] = touched
        return out
    finally:
        con.close()


@contextmanager
def _glob_order(folder_suffix: str | None, order: str | None):
    """Order `Path.glob('*.js')` on one folder to reproduce filesystem listing orders."""
    if not folder_suffix or not order:
        yield
        return
    prev = Path.glob
    suffix = folder_suffix.replace("\\", "/").lower()

    def ordered(self, pattern, *args, **kwargs):
        items = list(prev(self, pattern, *args, **kwargs))
        if pattern == "*.js" and self.as_posix().lower().endswith(suffix):
            items.sort(key=lambda p: p.name.lower(), reverse=(order == "desc"))
        return iter(items)

    Path.glob = ordered
    try:
        yield
    finally:
        Path.glob = prev


def refresh_workspace(workspace: Path, *, project: Path | None = None, rebuild: bool = False,
                      glob_folder: str | None = None, glob_order: str | None = None) -> dict:
    """Refresh every package of `workspace` in place."""
    ws_path = Path(workspace)
    with _glob_order(glob_folder, glob_order):
        try:
            if project is not None or rebuild:
                text = index.index_workspace(ws_path, kinds, kinds, rebuild=rebuild,
                                             project=str(project) if project else None)
                return {"ok": True, "text": text}
            ws = index.Indexed(ws_path, kinds)
            if ws.con is not None:
                ws.con.close()
                ws.con = None
            return {"ok": True}
        except FileNotFoundError as exc:
            return {"ok": False, "error": f"FileNotFoundError: {_strip_workspace_path(str(exc), ws_path)}"}


def refresh_package(package: Path, *, rebuild: bool = False, platform: str | None = None,
                    glob_folder: str | None = None, glob_order: str | None = None) -> dict:
    """Refresh one package directly via PackageIndex."""
    pkg = Path(package)
    with _glob_order(glob_folder, glob_order):
        idx = index.PackageIndex(pkg, kinds, platform=platform)
        changes = idx.refresh(rebuild=rebuild)
        return {"ok": True, "changes": changes}


def package_lines(package: Path, kind: str = "") -> list[str]:
    """Read `PackageIndex.lines(kind)` from the store without triggering a refresh."""
    return index.PackageIndex(Path(package), kinds).lines(kind)


def dependents(workspace: Path, name: str) -> list[list]:
    """Ordered `Indexed.dependents(name)` as plain JSON-friendly lists."""
    ws = index.Indexed(Path(workspace), kinds)
    try:
        return [[pkg, kind, node, edge.as_dict()] for pkg, kind, node, edge in ws.dependents(name)]
    finally:
        if ws.con is not None:
            ws.con.close()
            ws.con = None


def find_schema(workspace: Path, name: str) -> str:
    """Call `find_schema` on `workspace`."""
    try:
        return _strip_workspace_path(index.find_schema(Path(workspace), kinds, name), Path(workspace))
    except FileNotFoundError as exc:
        return f"FileNotFoundError: {_strip_workspace_path(str(exc), Path(workspace))}"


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
            platform=req.get("platform"),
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
        self._lock = threading.Lock()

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
        return self

    def __exit__(self, *_) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.stdin:
                self._proc.stdin.write(json.dumps({"op": "quit"}) + "\n")
                self._proc.stdin.flush()
                self._proc.stdin.close()
        except OSError:
            pass
        self._proc.wait(timeout=15)
        self._proc = None

    def rebuild(self, workspace: Path, *, project: bool = False, dependents_of: str | None = None,
                glob_folder: str | None = None, glob_order: str | None = None) -> dict:
        """Copy `workspace` without `.creatio-index` to a fresh path in the worker process, build, read, and return its snapshot."""
        assert self._proc is not None and self._proc.stdin and self._proc.stdout
        req = {
            "op": "rebuild",
            "src": str(Path(workspace).resolve()),
            "project": project,
            "dependents_of": dependents_of,
            "glob_folder": glob_folder,
            "glob_order": glob_order,
        }
        with self._lock:
            self._proc.stdin.write(json.dumps(req) + "\n")
            self._proc.stdin.flush()
            line = self._proc.stdout.readline()
            if not line:
                err = self._proc.stderr.read() if self._proc.stderr else ""
                raise RuntimeError(f"reference worker exited unexpectedly:\n{err}")
        resp = json.loads(line)
        if "exception" in resp:
            raise RuntimeError(f"reference worker error:\n{resp['exception']}")
        return resp


def _run_worker() -> int:
    counter = 0
    with tempfile.TemporaryDirectory(prefix="crt-ep-ref-") as base:
        root = Path(base)
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            req = json.loads(line)
            if req.get("op") == "quit":
                break
            counter += 1
            copy_ws = root / f"ws_{counter}"
            try:
                shutil.copytree(req["src"], copy_ws, ignore=shutil.ignore_patterns(store.INDEX_DIR))
                project_file = copy_ws / "project.json" if req.get("project") and (copy_ws / "project.json").is_file() else None
                res = refresh_workspace(
                    copy_ws,
                    project=project_file,
                    glob_folder=req.get("glob_folder"),
                    glob_order=req.get("glob_order"),
                )
                snap = read_store(store_path(copy_ws), copy_ws)
                out = {"result": res, "snapshot": snap}
                if req.get("dependents_of") and res.get("ok"):
                    out["dependents"] = dependents(copy_ws, req["dependents_of"])
            except Exception as exc:  # noqa: BLE001 - propagate worker errors cleanly
                out = {"exception": f"{type(exc).__name__}: {exc}"}
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def main(argv: list[str]) -> int:
    if argv == ["--worker"]:
        return _run_worker()
    if argv == ["--call"]:
        req = json.loads(sys.stdin.read())
        sys.stdout.write(json.dumps(dispatch(req), ensure_ascii=False))
        return 0
    raise SystemExit(f"usage: {Path(__file__).name} --worker | --call")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
