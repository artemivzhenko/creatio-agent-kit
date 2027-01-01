#!/usr/bin/env python3
"""Both indexes over real workspaces. Only counts and seconds are printed: no name of a schema, a package or a folder.

    python crt-ep/parity/shadow.py <workspace>...             the shadow run; exit 1 when a row differs for no named reason, or a package is not in line, or an item is behind, right after the build
    python crt-ep/parity/shadow.py --measure <workspace>...   the baseline: seconds of three builds and refreshes on each side

The shadow run writes both stores into a temporary folder and looks at the path, size and time of every file of the workspace before and after,
without `.creatio-index`, which a running server may touch, and `.git`, which others write. A package that is not in line on a disk that stood still is a
finding, and so is an item that is behind though its package says otherwise: the look of `crt_ep` does not answer as the disk does, or a file does not open. Its seconds say little: the side that runs first reads the disk. The measurement
changes an object, so it works on a copy of the packages.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

from run import TREES

TABLES = ("packages", "nodes", "files", "edges", "refs", "captions")
SIDES = {"current": ("current",), "new": ("new", "current")}
REASONS = frozenset({"uid", "metadata", "type", "literal", "text"})
REFUSED = ("UTF-16; the platform reads UTF-8", "UnicodeDecodeError")  # what an item says that is an error only here, because the platform does not read a file of it


def side(tree: str, orjson: bool, *arguments: object) -> dict:
    """What one side answers, from a process of its own. A failure names its type and nothing else: a message can hold a name."""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(TREES[name]) for name in SIDES[tree]), PYTHONUTF8="1")
    done = subprocess.run([sys.executable, __file__, "--side", tree, str(int(orjson)), *map(str, arguments)], env=env, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        last = (done.stderr.strip().splitlines() or [""])[-1]
        raise SystemExit(f"the {tree} side failed: {last if re.fullmatch(r'[A-Za-z]+(Error|Exception|Exit)', last) else '?'}")
    return json.loads(done.stdout.splitlines()[-1])


def store_in(folder: Path) -> Path:
    """The file of the store: how it is called is a matter of the side that wrote it."""
    (file,) = folder.glob("*.sqlite")
    return file


def index_of(tree: str, folder: Path):
    """The call that refreshes a workspace into a store in `folder`."""
    if tree == "new":
        from crt_ep.interfaces import index
        return lambda workspace, **given: index.index_workspace(workspace, store_folder=folder, **given)
    from creatio_schemas.describe import index
    index.index_path = lambda package: folder / "store.sqlite"
    return index.index_workspace


# ---------- the shadow run ----------

def _rules_of(module: str):
    """A module of rules of `crt_ep`, which imports nothing of it, loaded without putting `crt_ep` on the current side's import path."""
    spec = spec_from_file_location(f"_{Path(module).stem}", TREES["new"] / "crt_ep/domain" / module)
    sys.modules[spec.name] = found = module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def read_alike() -> None:
    """The current tree finds the types a C# text declares, and what a text names, by the rules of `crt_ep`: so a class or a longer run of digits in a comment does not
    split the shadow run."""
    index = sys.modules["creatio_schemas.describe.index"]
    index.TYPE_NAME_RE = SimpleNamespace(findall=_rules_of("csharp/type_places.py").declared_type_names)
    index.TOKEN_RE = _rules_of("schema/references.py").TOKEN_RE


def built(tree: str, workspace: str, folder: str) -> dict:
    refresh, started = index_of(tree, Path(folder)), time.perf_counter()
    if tree == "current":
        read_alike()
    refresh(workspace)
    seconds, started = time.perf_counter() - started, time.perf_counter()
    refresh(workspace)
    said = {"seconds": seconds, "again": time.perf_counter() - started}
    db = store_in(Path(folder))
    return said if tree == "current" else said | of_itself(db) | {"items": len({node for node, _ in items_behind(Path(workspace), db)})}


def items_behind(workspace: Path, db: Path) -> list:
    """(item, what is another than it was made from), for every item of the new store: worked out here, whatever the store says of itself."""
    from crt_ep.application.index.inputs import Now, behind
    from crt_ep.infrastructure.files.workspace import Workspace
    from crt_ep.infrastructure.index.store import SqliteStore
    files = Workspace(workspace)
    look, store = files.look(), SqliteStore(db, files.packages)
    try:
        now = Now(look, files.schemas(look)[0])
        return [(node, what) for package in files.packages for node, made_from in store.made_from(package).items() for what in behind(node, made_from, now)]
    finally:
        store.close()


def of_itself(db: Path) -> dict[str, int]:
    """What the new store says of itself: packages that are not in line with the disk, and items that any change of anything makes again."""
    connection = sqlite3.connect(db)
    try:
        return {what: connection.execute(f"select count(*) from {rows}").fetchone()[0]
                for what, rows in (("behind", "packages where json_extract(head, '$.seen') = ''"), ("open", "nodes where json_extract(made_from, '$.look') is not null"))}
    finally:
        connection.close()


def rows_of(db: Path) -> dict[str, Counter]:
    connection, found = sqlite3.connect(db), {}
    try:
        for table in TABLES:
            columns = [row[1] for row in connection.execute(f"pragma table_info({table})")]
            found[table] = Counter()
            for values in connection.execute(f"select * from {table}"):
                row = dict(zip(columns, values))
                row.pop("refreshed_at", None)
                for mine in ("collection", "to_key", "made_from"):  # only the new store has them; the parity cases hold the first two against the files and the name
                    row.pop(mine, None)
                if table == "refs" and "reason" in row:
                    assert row.pop("reason") in REASONS, row
                if table == "nodes" and "entry" in row:
                    entry = json.loads(row["entry"])
                    if [entry.pop(mine) for mine in ("identity", "layer", "traits", "records", "lookups", "defaults") if mine in entry]:
                        row["entry"] = json.dumps(entry, ensure_ascii=False)
                    if "reasons" in entry:
                        reasons = entry.pop("reasons")
                        assert list(reasons) == entry.get("refs", []) and set(reasons.values()) <= REASONS, (row, reasons)
                        row["entry"] = json.dumps(entry, ensure_ascii=False)
                if "head" in row:  # a culture without a key counts as none: the current tree reads a UTF-16 file as an empty one, the copy does not read it
                    head = {key: value for key, value in json.loads(row["head"]).items() if key not in ("built", "seconds", "format", "store", "save", "strings", "names", "seen", "descriptor", "uid", "depends_on_uids")}
                    head["cultures"], cultures = ({culture: keys for culture, keys in counts.items() if keys} for counts in (head["cultures"], json.loads(row["cultures"])))
                    row |= {"head": json.dumps(head), "cultures": json.dumps(cultures)}
                found[table][json.dumps(row, sort_keys=True)] += 1
        return found
    finally:
        connection.close()


def raised_apart(row: str) -> str:
    """Without the place in the index that raised: the two trees differ in the file and its lines."""
    return re.sub(r"\(raised at (?:index|build)\.py:\d+\)", "(raised in the index)", row)


def without_itself(row: dict, entries: dict[tuple, dict]) -> dict | None:
    """A row of the current tree as the one rule of names has it: no item refers to itself because another one spells its name otherwise. None: the row goes. What a
    binding fills stays, whatever its name."""
    def is_own(node: str, name: str) -> bool:
        node = node.removeprefix("Data/")
        return node != name and node.lower() == name.lower()

    if "entry" in row:
        entry = json.loads(row["entry"])
        kept = [name for name in entry.get("refs", []) if not is_own(row["name"], name)]
        return row if kept == entry.get("refs", []) else row | {"entry": json.dumps(entry | {"refs": kept}, ensure_ascii=False)}
    return None if is_own(row["node"], row["to_name"]) and entries.get((row["package"], row["node"]), {}).get("schema") != row["to_name"] else row


def compared(current: dict[str, Counter], new: dict[str, Counter]) -> dict[str, tuple[int, int, int, int, int, int]]:
    """{table: (rows, rows that differ for a refused file, for a script beside a schema of its name, for a name in another case, for a class of a source schema, for no named reason)};
    a changed row counts on both sides, except the fourth and fifth. Any extra ref to a `source` schema counts as a class of a source schema, so a false reference to one by its own name would also land there."""
    refused = Counter()  # {package: errors that only the new side has}
    items, entries = set(), {}
    times = Counter((row["package"], row["name"]) for row in map(json.loads, new["nodes"].elements()))
    shared = {item for item, count in times.items() if count > 1}  # the current tree makes one item of the two
    sources = {row["name"] for row in map(json.loads, new["nodes"]) if row.get("kind") == "source"}
    cur_refs = {(row["package"], row["node"], row["to_name"]) for row in map(json.loads, current["refs"])}
    extra_source = {(row["package"], row["node"], row["to_name"]) for row in map(json.loads, new["refs"])
                    if row["to_name"] in sources and (row["package"], row["node"], row["to_name"]) not in cur_refs}
    extra_by_node: dict[tuple[str, str], set[str]] = {}
    for pkg, node, to_name in extra_source:
        extra_by_node.setdefault((pkg, node), set()).add(to_name)
    for row in map(json.loads, current["nodes"]):
        entries[row["package"], row["name"]] = json.loads(row["entry"])
    for row in map(json.loads, new["nodes"]):
        item, error = (row["package"], row["name"]), json.loads(row["entry"]).get("error", "")
        if item in shared:
            refused[row["package"]] += bool(error)
        elif error != entries.get(item, {}).get("error", "") and any(text in error for text in REFUSED):
            items.add(item)
            refused[row["package"]] += "error" not in entries.get(item, {})
    for item in shared:
        refused[item[0]] -= "error" in entries.get(item, {})
    found = {}
    for table in TABLES:
        sides = [Counter({raised_apart(row): count for row, count in rows[table].items()}) for rows in (current, new)]
        named, beside, cased, source, unnamed = 0, 0, 0, 0, 0
        if table in ("nodes", "refs"):
            before, sides[0] = sides[0], Counter()
            for row, count in before.items():
                about = json.loads(row)
                after = without_itself(about, entries)
                cased += count * (after != about)
                if after:
                    sides[0][row if after == about else json.dumps(after, sort_keys=True)] += count
        if table == "refs" and extra_source:
            before, sides[1] = sides[1], Counter()
            for row, count in before.items():
                about = json.loads(row)
                if (about["package"], about["node"], about["to_name"]) in extra_source:
                    source += count
                else:
                    sides[1][row] += count
        if table == "nodes" and extra_by_node:
            before, sides[1] = sides[1], Counter()
            for row, count in before.items():
                about = json.loads(row)
                added = extra_by_node.get((about["package"], about["name"]))
                if added:
                    entry = json.loads(about["entry"])
                    kept = [name for name in entry.get("refs", []) if name not in added]
                    if kept != entry.get("refs", []):
                        source += count
                        about["entry"] = json.dumps(entry | {"refs": kept}, ensure_ascii=False)
                        row = json.dumps(about, sort_keys=True)
                sides[1][row] += count
        if table == "packages":  # the number of errors follows from the items
            sides[0] = Counter(json.dumps(row | {"unreadable": row["unreadable"] + refused[row["name"]]}, sort_keys=True) for row in map(json.loads, sides[0]))
        for row in [*(sides[0] - sides[1]).elements(), *(sides[1] - sides[0]).elements()]:
            about = json.loads(row)
            item = about.get("package"), about.get("node", about.get("name"))
            if item in items:
                named += 1
            elif item in shared:
                beside += 1
            else:
                unnamed += 1
        found[table] = (sum(new[table].values()), named, beside, cased, source, unnamed)
    return found


def files_of(workspace: Path) -> dict[str, tuple[int, int]]:
    found = {}
    for folder, folders, names in os.walk(workspace):
        folders[:] = [name for name in folders if name not in (".creatio-index", ".git")]
        for name in names:
            seen = os.stat(os.path.join(folder, name))
            found[os.path.join(folder, name)] = (seen.st_size, seen.st_mtime_ns)
    return found


def shadow(workspace: Path) -> bool:
    before = files_of(workspace)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        stores = {tree: Path(temp) / tree for tree in SIDES}
        said = {tree: side(tree, False, "built", workspace, folder) for tree, folder in stores.items()}
        tables = compared(*(rows_of(store_in(folder)) for folder in stores.values()))
    for table, (rows, named, beside, cased, source, unnamed) in tables.items():
        print(f"  {table:<9} {rows:>8} rows, differ: {unnamed}" + (f", and {named} for a file the platform refuses" if named else "")
              + (f", and {beside} for a script beside a schema of its name" if beside else "")
              + (f", and {cased} for a name in another case" if cased else "")
              + (f", and {source} for a class of a source schema" if source else ""))
    print("  seconds   " + ", ".join(f"{tree} {one['seconds']:.1f}, again {one['again']:.2f}" for tree, one in said.items()))
    print(f"  packages not in line after the build: {said['new']['behind']}, items behind: {said['new']['items']}, items that any change makes again: {said['new']['open']}")
    untouched = files_of(workspace) == before
    print(f"  the workspace: {len(before)} files, {'unchanged' if untouched else 'CHANGED during the run'}")
    return untouched and not said["new"]["behind"] and not said["new"]["items"] and not any(unnamed for *_, unnamed in tables.values())


# ---------- the baseline ----------

def timed(tree: str, workspace: str, folder: str) -> dict:
    refresh, found = index_of(tree, Path(folder)), {"a full build": [], "nothing changed": [], "one object changed": []}
    refresh(workspace)  # the files are in the memory of the system, for every number alike
    changed = next(path for path in sorted(Path(workspace).glob("packages/*/Schemas/*/metadata.json"))
                   if b"EntitySchemaManager" in path.with_name("descriptor.json").read_bytes())
    for _ in range(3):
        for what, given in (("a full build", {"rebuild": True}), ("nothing changed", {}), ("one object changed", {})):
            if what == "one object changed":
                changed.write_bytes(changed.read_bytes() + b"\n")
            started = time.perf_counter()
            refresh(workspace, **given)
            found[what].append(time.perf_counter() - started)
    return found


def measure(workspace: Path) -> bool:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for tree in SIDES:
            for orjson in (False, True):
                if orjson and not find_spec("orjson"):
                    print(f"  {tree}, with orjson: not measured, this Python has none")
                    continue
                copy = Path(temp) / f"{tree}-{orjson}"
                packages = workspace / "packages"
                shutil.copytree(packages if packages.is_dir() else workspace, copy / "packages", ignore=shutil.ignore_patterns(".git", "bin", "obj", "node_modules"))
                if (workspace / "project.json").is_file():
                    shutil.copy2(workspace / "project.json", copy / "project.json")
                for what, seconds in side(tree, orjson, "timed", copy, copy.with_name(f"{copy.name}-store")).items():
                    print(f"  {tree}, {'with' if orjson else 'without'} orjson, {what}: " + ", ".join(f"{value:.3f}" for value in seconds) + " s", flush=True)
    return True


def main(arguments: list[str]) -> int:
    if arguments[:1] == ["--side"]:
        tree, orjson, what, workspace, folder = arguments[1:]
        if orjson == "0":
            sys.modules["orjson"] = None
        try:
            print(json.dumps({"built": built, "timed": timed}[what](tree, workspace, folder)))
        except Exception as error:  # noqa: BLE001 - its message can hold a name
            print(type(error).__name__, file=sys.stderr)
            return 1
        return 0
    run = measure if arguments[:1] == ["--measure"] else shadow
    workspaces = arguments[run is measure:]
    if not workspaces:
        raise SystemExit(__doc__)
    good = 0
    for number, workspace in enumerate(workspaces, 1):
        print(f"workspace {number} of {len(workspaces)}", flush=True)
        try:
            good += run(Path(workspace).resolve())
        except Exception as error:  # noqa: BLE001 - its message can hold a path
            print(f"  failed: {type(error).__name__}")
    print(f"{'measured' if run is measure else 'equal'}: {good} of {len(workspaces)}")
    return 0 if good == len(workspaces) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
