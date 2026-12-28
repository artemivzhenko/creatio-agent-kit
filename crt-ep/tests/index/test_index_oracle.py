"""The judge of the index: after every change, an incremental refresh equals a full rebuild.

    python crt-ep/tests/index/test_index_oracle.py            run the judge
    python crt-ep/tests/index/test_index_oracle.py --dump     print the lines of known.py (with --write: update known.py)

Every scenario runs in both user process models (`server` = one process, `cli` = a new process per step)
and is compared after every step against a rebuild of a copy of the workspace without a store in one
second process. Only `reach.py` imports the index; the list of known differences lives in `known.py`.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import known as K  # noqa: E402
import reach  # noqa: E402
import workspace as W  # noqa: E402

HEAD_IN_COLUMNS = frozenset({"uid", "version", "depends_on", "culture", "cultures"})
ENTRY_IN_TABLES = frozenset({"kind", "uid", "caption", "summary", "parent", "files", "deps", "refs"})
CAPTION_GROUPS = (("columns", "column"), ("elements", "element"), ("parameters", "parameter"), ("rules", "rule"))
CAPTION_KINDS = frozenset({"object", "page", "process", "dcm", "user-task", "rules", "classic"})


def _expected_captions(pkg: str, name: str, kind: str, culture: str, entry: dict) -> list[tuple]:
    if "error" in entry:
        return []
    out: list[tuple] = []
    if kind in CAPTION_KINDS:
        out.append((pkg, name, kind, "", culture, entry.get("caption") or ""))
    for group, ckind in CAPTION_GROUPS:
        values = entry.get(group)
        if isinstance(values, dict):
            out += [(pkg, name, ckind, key, culture, text if isinstance(text, str) else "") for key, text in values.items()]
        elif isinstance(values, list):
            out += [(pkg, name, ckind, el["name"], culture, el.get("caption") or "") for el in values if isinstance(el, dict)]
    if kind == "data":
        out += [(pkg, name, "lookup", str(k.get("value")), culture, k.get("caption") or "") for k in entry.get("keys") or [] if isinstance(k, dict)]
    return out


def check_store_consistency(snap: dict, side: str, *, packages: set[str] | None = None, step: str = "") -> list[tuple[str, str]]:
    """Verify on one store that every table agrees with `packages.head` and `nodes.entry`."""
    tag = f"{step}: " if step else ""
    issues: list[tuple[str, str]] = []

    def keep(pkg: str) -> bool:
        return packages is None or pkg in packages

    pkg_culture: dict[str, str] = {}
    pkg_unreadable: dict[str, int] = {}
    for name, uid, version, depends_on, culture, cultures, unreadable, raw_head in snap["packages"]:
        if not keep(name):
            continue
        pkg_culture[name] = culture or ""
        pkg_unreadable[name] = unreadable
        head = json.loads(raw_head)
        checks = (
            ("uid", uid, head.get("uid")),
            ("version", version, head.get("version")),
            ("depends_on", json.loads(depends_on), head.get("depends_on") or []),
            ("culture", culture, head.get("culture")),
            ("cultures", json.loads(cultures), head.get("cultures") or {}),
        )
        for col, cval, hval in checks:
            if cval != hval:
                issues.append(("consistency", f"{tag}{side} packages.{name}.{col} != head: col={cval!r} head={hval!r}"))

    exp_files: Counter[tuple] = Counter()
    exp_edges: Counter[tuple] = Counter()
    exp_refs: Counter[tuple] = Counter()
    exp_caps: Counter[tuple] = Counter()
    counted_unreadable: Counter[str] = Counter()

    for pkg, kind, name, uid, caption, summary, parent, raw_entry in snap["nodes"]:
        if not keep(pkg):
            continue
        entry = json.loads(raw_entry)
        is_data = name.startswith("Data/")
        exp_kind = "data" if is_data else entry.get("kind", "?")
        exp_parent = entry.get("schema") if exp_kind == "data" else entry.get("parent")
        if "error" in entry:
            counted_unreadable[pkg] += 1
        for col, cval, eval_ in (
            ("kind", kind, exp_kind),
            ("uid", uid, entry.get("uid")),
            ("caption", caption, entry.get("caption")),
            ("summary", summary, entry.get("summary")),
            ("parent", parent, exp_parent),
        ):
            if cval != eval_:
                issues.append(("consistency", f"{tag}{side} nodes.{pkg}/{name}.{col} != entry: col={cval!r} entry={eval_!r}"))
        for rel, st in (entry.get("files") or {}).items():
            exp_files[(pkg, name, rel, st[0], st[1])] += 1
        for dep in entry.get("deps") or []:
            exp_edges[(
                pkg, name, dep.get("kind"), dep.get("name"), dep.get("uid"),
                dep.get("via"), dep.get("ref"),
                json.dumps(dep["detail"], ensure_ascii=False) if dep.get("detail") else None,
            )] += 1
        ref_targets = set(entry.get("refs") or []) | ({exp_parent} if exp_kind == "data" and exp_parent else set())
        for to_name in sorted(ref_targets):
            exp_refs[(pkg, name, to_name)] += 1
        for cap_row in _expected_captions(pkg, name, exp_kind, pkg_culture.get(pkg, ""), entry):
            exp_caps[cap_row] += 1

    for pkg, stored_n in sorted(pkg_unreadable.items()):
        if stored_n != counted_unreadable[pkg]:
            issues.append(("consistency", f"{tag}{side} packages.{pkg}.unreadable={stored_n} != nodes={counted_unreadable[pkg]}"))

    for tname, expected in (("files", exp_files), ("edges", exp_edges), ("refs", exp_refs), ("captions", exp_caps)):
        actual = Counter(tuple(r) for r in snap[tname] if keep(r[0]))
        for row in sorted((actual - expected).elements(), key=str):
            desc = (row[0], row[1], row[2]) if tname == "files" else row
            issues.append(("consistency", f"{tag}{side} {tname} extra vs entry: {desc}"))
        for row in sorted((expected - actual).elements(), key=str):
            desc = (row[0], row[1], row[2]) if tname == "files" else row
            issues.append(("consistency", f"{tag}{side} {tname} missing vs entry: {desc}"))

    return issues


def _entry_extra_diffs(tag: str, prefix: str, key: str, iv, rv) -> list[tuple[str, str]]:
    """Compare one non-table entry key, emitting one fact per differing element for lists."""
    if isinstance(iv, list) and isinstance(rv, list):
        ic = Counter(json.dumps(x, sort_keys=True, ensure_ascii=False) for x in iv)
        rc = Counter(json.dumps(x, sort_keys=True, ensure_ascii=False) for x in rv)
        if ic == rc:
            return [("nodes", f"{tag}~ {prefix}.entry.{key}: order differs inc={iv!r} ref={rv!r}")]
        out = [("nodes", f"{tag}+ {prefix}.entry.{key}: {item}") for item in sorted((ic - rc).elements())]
        out += [("nodes", f"{tag}- {prefix}.entry.{key}: {item}") for item in sorted((rc - ic).elements())]
        return out
    return [("nodes", f"{tag}~ {prefix}.entry.{key}: inc={iv!r} ref={rv!r}")]


def compare_snapshots(inc: dict, ref: dict, *, packages: set[str] | None = None,
                      check_touched: bool = True, step: str = "") -> list[tuple[str, str]]:
    """Return atomic `(table, fact)` differences between incremental and rebuilt stores, without table/entry twins."""
    tag = f"{step}: " if step else ""
    diffs: list[tuple[str, str]] = []
    diffs.extend(check_store_consistency(inc, "inc", packages=packages, step=step))
    diffs.extend(check_store_consistency(ref, "ref", packages=packages, step=step))

    def keep(pkg: str) -> bool:
        return packages is None or pkg in packages

    # 1. packages (columns + non-column head keys; touched checked separately)
    inc_pkgs = {r[0]: r for r in inc["packages"] if keep(r[0])}
    ref_pkgs = {r[0]: r for r in ref["packages"] if keep(r[0])}
    for pkg in sorted(set(inc_pkgs) - set(ref_pkgs)):
        diffs.append(("packages", f"{tag}+ {pkg}"))
    for pkg in sorted(set(ref_pkgs) - set(inc_pkgs)):
        diffs.append(("packages", f"{tag}- {pkg}"))
    pkg_cols = ("uid", "version", "depends_on", "culture", "cultures", "unreadable")
    for pkg in sorted(set(inc_pkgs) & set(ref_pkgs)):
        ir, rr = inc_pkgs[pkg], ref_pkgs[pkg]
        for idx, col in enumerate(pkg_cols, start=1):
            if ir[idx] != rr[idx]:
                diffs.append(("packages", f"{tag}~ {pkg}.{col}: inc={ir[idx]!r} ref={rr[idx]!r}"))
        ih, rh = json.loads(ir[7]), json.loads(rr[7])
        for key in sorted((set(ih) | set(rh)) - HEAD_IN_COLUMNS):
            if ih.get(key) != rh.get(key):
                diffs.append(("packages", f"{tag}~ {pkg}.head.{key}: inc={ih.get(key)!r} ref={rh.get(key)!r}"))
    if check_touched:
        for pkg, pending in sorted(inc.get("touched", {}).items()):
            if keep(pkg) and pending:
                diffs.append(("packages", f"{tag}+ {pkg}.touched={pending!r}"))

    # 2. nodes (columns + non-table entry fields such as error, resources, rows)
    inc_nodes = {(r[0], r[2]): r for r in inc["nodes"] if keep(r[0])}
    ref_nodes = {(r[0], r[2]): r for r in ref["nodes"] if keep(r[0])}
    for key in sorted(set(inc_nodes) - set(ref_nodes)):
        diffs.append(("nodes", f"{tag}+ {key[0]}/{key[1]} ({inc_nodes[key][1]})"))
    for key in sorted(set(ref_nodes) - set(inc_nodes)):
        diffs.append(("nodes", f"{tag}- {key[0]}/{key[1]} ({ref_nodes[key][1]})"))
    node_cols = ("kind", "uid", "caption", "summary", "parent")
    col_indices = (1, 3, 4, 5, 6)
    for key in sorted(set(inc_nodes) & set(ref_nodes)):
        ir, rr = inc_nodes[key], ref_nodes[key]
        prefix = f"{key[0]}/{key[1]}"
        for col, ci in zip(node_cols, col_indices):
            if ir[ci] != rr[ci]:
                diffs.append(("nodes", f"{tag}~ {prefix}.{col}: inc={ir[ci]!r} ref={rr[ci]!r}"))
        ie, re_ = json.loads(ir[7]), json.loads(rr[7])
        skip_keys = ENTRY_IN_TABLES | ({"schema"} if ir[1] == "data" and rr[1] == "data" else set())
        if "error" not in ie and "error" not in re_:
            skip_keys |= {g for g, _ in CAPTION_GROUPS if isinstance(ie.get(g), dict) and isinstance(re_.get(g), dict)}
        for ek in sorted((set(ie) | set(re_)) - skip_keys):
            if ie.get(ek) != re_.get(ek):
                diffs.extend(_entry_extra_diffs(tag, prefix, ek, ie.get(ek), re_.get(ek)))

    # 3. files (exact size + mtime comparison; fact names path and kind of mismatch without raw timestamps)
    inc_files = Counter((r[0], r[1], r[2]) for r in inc["files"] if keep(r[0]))
    ref_files = Counter((r[0], r[1], r[2]) for r in ref["files"] if keep(r[0]))
    for pkg, node, path in sorted((inc_files - ref_files).elements()):
        diffs.append(("files", f"{tag}+ {pkg}/{node}: {path}"))
    for pkg, node, path in sorted((ref_files - inc_files).elements()):
        diffs.append(("files", f"{tag}- {pkg}/{node}: {path}"))
    inc_fstat: dict[tuple, list[tuple[int, int]]] = {}
    ref_fstat: dict[tuple, list[tuple[int, int]]] = {}
    for r in inc["files"]:
        if keep(r[0]):
            inc_fstat.setdefault((r[0], r[1], r[2]), []).append((r[3], r[4]))
    for r in ref["files"]:
        if keep(r[0]):
            ref_fstat.setdefault((r[0], r[1], r[2]), []).append((r[3], r[4]))
    for key in sorted(set(inc_fstat) & set(ref_fstat)):
        if sorted(inc_fstat[key]) != sorted(ref_fstat[key]):
            inc_sizes = sorted(s for s, _ in inc_fstat[key])
            ref_sizes = sorted(s for s, _ in ref_fstat[key])
            why = "size" if inc_sizes != ref_sizes else "mtime"
            diffs.append(("files", f"{tag}~ {key[0]}/{key[1]}: {key[2]} ({why} differs)"))

    # 4. edges (multiset)
    inc_edges = Counter(tuple(r) for r in inc["edges"] if keep(r[0]))
    ref_edges = Counter(tuple(r) for r in ref["edges"] if keep(r[0]))
    for pkg, node, tk, tn, tu, via, ref_kind, detail in sorted((inc_edges - ref_edges).elements(), key=str):
        diffs.append(("edges", f"{tag}+ {pkg}/{node} -> {tk} {tn} uid={tu} via={via} ref={ref_kind} detail={detail}"))
    for pkg, node, tk, tn, tu, via, ref_kind, detail in sorted((ref_edges - inc_edges).elements(), key=str):
        diffs.append(("edges", f"{tag}- {pkg}/{node} -> {tk} {tn} uid={tu} via={via} ref={ref_kind} detail={detail}"))

    # 5. refs (multiset)
    inc_refs = Counter(tuple(r) for r in inc["refs"] if keep(r[0]))
    ref_refs = Counter(tuple(r) for r in ref["refs"] if keep(r[0]))
    for pkg, node, to_name in sorted((inc_refs - ref_refs).elements()):
        diffs.append(("refs", f"{tag}+ {pkg}/{node} -> {to_name}"))
    for pkg, node, to_name in sorted((ref_refs - inc_refs).elements()):
        diffs.append(("refs", f"{tag}- {pkg}/{node} -> {to_name}"))

    # 6. captions (multiset)
    inc_caps = Counter(tuple(r) for r in inc["captions"] if keep(r[0]))
    ref_caps = Counter(tuple(r) for r in ref["captions"] if keep(r[0]))
    for pkg, node, kind, key, culture, text in sorted((inc_caps - ref_caps).elements(), key=str):
        diffs.append(("captions", f"{tag}+ {pkg}/{node} [{kind} {key} {culture}] = {text!r}"))
    for pkg, node, kind, key, culture, text in sorted((ref_caps - inc_caps).elements(), key=str):
        diffs.append(("captions", f"{tag}- {pkg}/{node} [{kind} {key} {culture}] = {text!r}"))

    return diffs


class OracleContext:
    """Runs steps in either `server` (one process) or `cli` (new process per step) and compares with `RefWorker`."""

    def __init__(self, mode: str, scenario: str, template: Path, template_indexed: Path, ref_worker: reach.RefWorker, temp_root: Path) -> None:
        self.mode = mode
        self.scenario = scenario
        self.template = template
        self.template_indexed = template_indexed
        self.ref_worker = ref_worker
        self.temp_root = temp_root / mode / scenario
        self.temp_root.mkdir(parents=True, exist_ok=True)
        self._counter = 0
        self.findings: list[tuple[str, str]] = []

    def clone(self, label: str = "ws") -> Path:
        self._counter += 1
        dst = self.temp_root / f"{label}_{self._counter}"
        shutil.copytree(self.template, dst, ignore=shutil.ignore_patterns(".creatio-index"))
        return dst

    def clone_indexed(self, label: str = "ws") -> Path:
        """Clone the pre-indexed unmodified template (avoiding redundant full builds of identical initial state)."""
        self._counter += 1
        dst = self.temp_root / f"{label}_{self._counter}"
        shutil.copytree(self.template_indexed, dst)
        if self.mode == "server":
            self.init_ws(dst)
        return dst

    def call(self, req: dict) -> dict:
        if self.mode == "cli":
            return reach.cli_call(req)
        return reach.dispatch(req)

    def init_ws(self, ws: Path, *, project: bool = False) -> dict:
        req: dict = {"op": "refresh_workspace", "workspace": str(ws)}
        if project:
            req["project"] = str(ws / "project.json")
        return self.call(req)

    def step_workspace(self, ws: Path, step: str, *, project: bool = False, rebuild: bool = False,
                       glob_folder: str | None = None, glob_order: str | None = None,
                       ref_glob_order: str | None = None, dependents_of: str | None = None) -> tuple[dict, dict]:
        req: dict = {"op": "refresh_workspace", "workspace": str(ws), "rebuild": rebuild}
        if project:
            req["project"] = str(ws / "project.json")
        if glob_folder and glob_order:
            req["glob_folder"], req["glob_order"] = glob_folder, glob_order
        res = self.call(req)
        inc_snap = reach.read_store(reach.store_path(ws), ws)
        ref_out = self.ref_worker.rebuild(
            ws,
            project=project,
            dependents_of=dependents_of,
            glob_folder=glob_folder,
            glob_order=ref_glob_order,
        )
        self.findings.extend(compare_snapshots(inc_snap, ref_out["snapshot"], check_touched=True, step=step))
        return {"result": res, "snapshot": inc_snap}, ref_out

    def step_one_package(self, ws: Path, pkg_name: str, step: str) -> tuple[dict, dict]:
        """Refresh one package through the public workspace/package door (as a user calls it with a package path)."""
        pkg = ws / "packages" / pkg_name
        res = self.call({"op": "refresh_workspace", "workspace": str(pkg)})
        inc_snap = reach.read_store(reach.store_path(ws), ws)
        ref_out = self.ref_worker.rebuild(ws)
        self.findings.extend(
            compare_snapshots(inc_snap, ref_out["snapshot"], packages={pkg_name}, check_touched=False, step=step)
        )
        return {"result": res, "snapshot": inc_snap}, ref_out

    def step_package_direct(self, ws: Path, pkg_name: str, step: str, *, rebuild: bool = False) -> tuple[dict, dict]:
        """Refresh one package directly via PackageIndex (only scenario 21 keeps this door)."""
        pkg = ws / "packages" / pkg_name
        res = self.call({"op": "refresh_package", "package": str(pkg), "rebuild": rebuild})
        inc_snap = reach.read_store(reach.store_path(ws), ws)
        ref_out = self.ref_worker.rebuild(ws)
        self.findings.extend(
            compare_snapshots(inc_snap, ref_out["snapshot"], packages={pkg_name}, check_touched=False, step=step)
        )
        return {"result": res, "snapshot": inc_snap}, ref_out

    def lines(self, pkg: Path, kind: str = "") -> list[str]:
        return self.call({"op": "package_lines", "package": str(pkg), "kind": kind})["lines"]

    def dependents(self, ws: Path, name: str) -> list[list]:
        return self.call({"op": "dependents", "workspace": str(ws), "name": name})["dependents"]

    def find_schema(self, ws: Path, name: str) -> str:
        return self.call({"op": "find_schema", "workspace": str(ws), "name": name})["text"]

    def hand(self, step: str, ok: bool, detail: str) -> None:
        if not ok:
            self.findings.append(("hand", f"{step}: {detail}"))


# ---------- the 35 named scenarios ----------

def s01_add_object_named_by_csharp(ctx: OracleContext) -> None:
    """1. An object is added that a C# text already names; the same in another package."""
    for step, pkg_name in (("same_pkg", "UsrThird"), ("other_pkg", "UsrBase")):
        ws = ctx.clone_indexed(step)
        W.create_object(ws / "packages" / pkg_name, "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        ctx.step_workspace(ws, step)


def s02_delete_and_restore_object_same_uid(ctx: OracleContext) -> None:
    """2. An object that lookups and SQL name is deleted; it comes back with the same UId."""
    ws = ctx.clone_indexed()
    base = ws / "packages" / "UsrBase"
    backup = ctx.temp_root / f"s02_bak_{ctx._counter}"
    shutil.copytree(base / "Schemas" / "UsrStatus", backup / "Schemas" / "UsrStatus")
    shutil.copytree(base / "Resources" / "UsrStatus.Entity", backup / "Resources" / "UsrStatus.Entity")
    W.delete_schema(base, "UsrStatus")
    ctx.step_workspace(ws, "delete")
    shutil.copytree(backup / "Schemas" / "UsrStatus", base / "Schemas" / "UsrStatus")
    shutil.copytree(backup / "Resources" / "UsrStatus.Entity", base / "Resources" / "UsrStatus.Entity")
    for f in (base / "Schemas" / "UsrStatus").rglob("*"):
        if f.is_file():
            W.bump_mtime(f)
    ctx.step_workspace(ws, "restore")


def s03_delete_base_with_child_and_layer(ctx: OracleContext) -> None:
    """3. A base object with a child and a layer is deleted."""
    ws = ctx.clone_indexed()
    W.delete_schema(ws / "packages" / "UsrBase", "UsrOrder")
    ctx.step_workspace(ws, "delete_base")


def s04_delete_replacing_layer(ctx: OracleContext) -> None:
    """4. A replacing layer is deleted."""
    ws = ctx.clone_indexed()
    W.delete_schema(ws / "packages" / "UsrNext", "UsrOrder")
    ctx.step_workspace(ws, "delete_layer")


def s05_rename_object_uid_kept(ctx: OracleContext) -> None:
    """5. An object is renamed, UId kept, the texts untouched; the same with every text changed."""
    ws1 = ctx.clone_indexed("untouched")
    W.move_schema(ws1 / "packages" / "UsrBase", "UsrStatus", ws1 / "packages" / "UsrBase", "UsrStatusRenamed")
    ctx.step_workspace(ws1, "texts_untouched")

    ws2 = ctx.clone_indexed("rewritten")
    W.move_schema(ws2 / "packages" / "UsrBase", "UsrStatus", ws2 / "packages" / "UsrBase", "UsrStatusRenamed")
    W.sub_raw(ws2 / "packages" / "UsrNext" / "SqlScripts" / "UsrOrderViewSql" / "UsrOrderViewSql.sql", '"UsrStatus"', '"UsrStatusRenamed"')
    W.sub_raw(ws2 / "packages" / "UsrThird" / "Data" / "UsrStatusData" / "descriptor.json", '"UsrStatus"', '"UsrStatusRenamed"')
    ctx.step_workspace(ws2, "texts_changed")


def s06_rename_base_layer_keeps_old_name(ctx: OracleContext) -> None:
    """6. A base object is renamed, its layer in another package keeps the old name."""
    ws = ctx.clone_indexed()
    W.move_schema(ws / "packages" / "UsrBase", "UsrOrder", ws / "packages" / "UsrBase", "UsrOrderRoot")
    ctx.step_workspace(ws, "rename_base")


def s07_move_object_and_move_base_behind_layer(ctx: OracleContext) -> None:
    """7. An object moves to another package, UId kept; a base object moves behind its layer."""
    ws1 = ctx.clone_indexed("move_pkg")
    W.move_schema(ws1 / "packages" / "UsrBase", "UsrStatus", ws1 / "packages" / "UsrThird")
    ctx.step_workspace(ws1, "move_pkg")

    ws2 = ctx.clone_indexed("behind_layer")
    W.move_schema(ws2 / "packages" / "UsrBase", "UsrOrder", ws2 / "packages" / "UsrThird")
    ctx.step_workspace(ws2, "move_behind_layer")


def s08_three_package_chain_last_renamed(ctx: OracleContext) -> None:
    """8. A chain over three packages, the last object is renamed."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    nxt = ws / "packages" / "UsrNext"
    third = ws / "packages" / "UsrThird"
    c1 = W.create_object(base, "UsrChainA", "Chain A", columns=[("UsrChainCol", W.SHORT_TEXT_UID)])
    c2 = W.create_object(nxt, "UsrChainB", "Chain B", parent_name="UsrChainA", parent_uid=c1, columns=[("UsrMidCol", W.SHORT_TEXT_UID)])
    W.create_object(third, "UsrChainC", "Chain C", parent_name="UsrChainB", parent_uid=c2, columns=[("UsrEndCol", W.SHORT_TEXT_UID)])
    W.write_text_raw(
        base / "Files" / "cs" / "UsrChainReader.cs",
        'namespace Usr { public class UsrChainReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrChainCol").Column("UsrEndCol").From("UsrChainC"); } } }\n',
    )
    ctx.init_ws(ws)
    W.move_schema(third, "UsrChainC", third, "UsrChainCRenamed")
    ctx.step_workspace(ws, "rename_leaf")
    W.move_schema(base, "UsrChainA", base, "UsrChainARenamed")
    ctx.step_workspace(ws, "rename_root")


def s09_new_uid_same_name(ctx: OracleContext) -> None:
    """9. An object gets a new UId, name kept."""
    ws = ctx.clone()
    ctx.init_ws(ws)
    W.change_uid(ws / "packages" / "UsrBase", "UsrStatus", W.uid("new-uid:UsrStatus"))
    ctx.step_workspace(ws, "new_uid")


def s10_object_gets_another_parent(ctx: OracleContext) -> None:
    """10. An object gets another parent."""
    ws = ctx.clone_indexed()
    nxt = ws / "packages" / "UsrNext"
    old_uid = json.loads(W.read_text_raw(nxt / "Schemas" / "UsrOrderChild" / "descriptor.json"))["Descriptor"]["UId"]
    W.delete_schema(nxt, "UsrOrderChild")
    W.create_object(
        nxt, "UsrOrderChild", "Order child",
        parent_name="BaseEntity", parent_uid=W.BASE_ENTITY_UID,
        columns=[("UsrChildCol", W.SHORT_TEXT_UID)],
        schema_uid=old_uid,
    )
    for f in (nxt / "Schemas" / "UsrOrderChild").rglob("*"):
        if f.is_file():
            W.bump_mtime(f)
    ctx.step_workspace(ws, "new_parent")


def s11_base_column_renamed_through_child(ctx: OracleContext) -> None:
    """11. A column of a base is renamed that a query reads through the child."""
    ws = ctx.clone_indexed()
    meta = ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json"

    W.sub_raw(meta, '"UsrCode"', '"UsrCodeRenamed"')
    inc1, _ = ctx.step_workspace(ws, "rename_col")
    reader_edges1 = [e for e in inc1["snapshot"]["edges"] if e[0] == "UsrThird" and e[1] == "Files/cs/UsrThirdReader.cs" and e[3] == "UsrOrderChild"]
    ctx.hand("rename_col", any("UsrCode?" in (e[7] or "") for e in reader_edges1), f"lost column not named as missing: {reader_edges1}")

    inc2, _ = ctx.step_workspace(ws, "second_refresh")
    ctx.hand("second_refresh", inc2["snapshot"] == inc1["snapshot"], "second refresh changed the store")

    W.sub_raw(meta, '"UsrCodeRenamed"', '"UsrCode"')
    inc3, _ = ctx.step_workspace(ws, "restore_col")
    reader_edges3 = [e for e in inc3["snapshot"]["edges"] if e[0] == "UsrThird" and e[1] == "Files/cs/UsrThirdReader.cs" and e[3] == "UsrOrderChild"]
    ctx.hand("restore_col", any('"UsrCode"' in (e[7] or "") and "UsrCode?" not in (e[7] or "") for e in reader_edges3), f"restored column still missing: {reader_edges3}")


def s12_layer_column_renamed_and_type_changed(ctx: OracleContext) -> None:
    """12. A column of a layer is renamed; the type of a column changes."""
    ws1 = ctx.clone_indexed("layer_col")
    W.sub_raw(ws1 / "packages" / "UsrNext" / "Schemas" / "UsrOrder" / "metadata.json", '"UsrLayered"', '"UsrLayeredRenamed"')
    ctx.step_workspace(ws1, "layer_col_rename")

    ws2 = ctx.clone_indexed("col_type")
    W.sub_raw(ws2 / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json", W.SHORT_TEXT_UID, W.MEDIUM_TEXT_UID, 1)
    ctx.step_workspace(ws2, "col_type_change")


def s13_query_switches_columns_and_back(ctx: OracleContext) -> None:
    """13. A query changes from column A to B and back; then only B changes, then only A; column B is deleted and comes back."""
    ws = ctx.clone_indexed()
    reader = ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrThirdReader.cs"
    meta = ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json"

    W.sub_raw(reader, '.Column("UsrCode").Column("UsrChildCol")', '.Column("UsrNote").Column("UsrChildCol")', 1)
    ctx.step_workspace(ws, "a_to_b")

    W.sub_raw(reader, '.Column("UsrNote").Column("UsrChildCol")', '.Column("UsrCode").Column("UsrChildCol")', 1)
    ctx.step_workspace(ws, "b_to_a")

    W.sub_raw(meta, '"UsrNote"', '"UsrNoteChanged"')
    ctx.step_workspace(ws, "only_b_changes")

    W.sub_raw(meta, '"UsrCode"', '"UsrCodeChanged"')
    ctx.step_workspace(ws, "only_a_changes")

    W.sub_raw(meta, '"UsrNoteChanged"', '"UsrNote"')
    orig_meta = W.read_text_raw(meta)
    parts = orig_meta.split("\n+ MetaData.Schema.D2 ")
    without_b = "\n+ MetaData.Schema.D2 ".join(p for p in parts if '"A2": "UsrNote"' not in p)
    W.write_text_raw(meta, without_b)
    W.bump_mtime(meta)
    ctx.step_workspace(ws, "b_deleted")

    W.write_text_raw(meta, orig_meta)
    W.bump_mtime(meta)
    ctx.step_workspace(ws, "b_restored")


def s14_text_drops_object_reference(ctx: OracleContext) -> None:
    """14. A text no longer names an object."""
    ws = ctx.clone_indexed()
    reader = ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrThirdReader.cs"
    W.sub_raw(reader, 'var b = new Select(uc).Column("UsrCode").Column("UsrLeafCol").From("UsrOrderLeaf") as Select;', "// dropped")
    ctx.step_workspace(ws, "drop_ref")


def s15_dependency_set_changes_same_result_then_new_dep_changes(ctx: OracleContext) -> None:
    """15. The set of what an item depends on changes and its result does not; later the new dependency changes."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    nxt = ws / "packages" / "UsrNext"
    alt_uid = W.create_object(base, "UsrAltBase", "Alt base", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    ctx.init_ws(ws)

    child_uid = json.loads(W.read_text_raw(nxt / "Schemas" / "UsrOrderChild" / "descriptor.json"))["Descriptor"]["UId"]
    W.delete_schema(nxt, "UsrOrderChild")
    W.create_object(
        nxt, "UsrOrderChild", "Order child",
        parent_name="UsrAltBase", parent_uid=alt_uid,
        columns=[("UsrChildCol", W.SHORT_TEXT_UID)],
        schema_uid=child_uid,
    )
    for f in (nxt / "Schemas" / "UsrOrderChild").rglob("*"):
        if f.is_file():
            W.bump_mtime(f)
    inc1, _ = ctx.step_workspace(ws, "switch_parent")
    edges1 = [e for e in inc1["snapshot"]["edges"] if e[0] == "UsrThird" and e[1] == "Files/cs/UsrThirdReader.cs" and e[3] == "UsrOrderChild"]
    ctx.hand("switch_parent", any('"UsrCode"' in (e[7] or "") and "UsrCode?" not in (e[7] or "") for e in edges1), f"unexpected change in step 1: {edges1}")

    W.sub_raw(base / "Schemas" / "UsrAltBase" / "metadata.json", '"UsrCode"', '"UsrCodeGone"')
    inc2, _ = ctx.step_workspace(ws, "new_dep_changes")
    edges2 = [e for e in inc2["snapshot"]["edges"] if e[0] == "UsrThird" and e[1] == "Files/cs/UsrThirdReader.cs" and e[3] == "UsrOrderChild"]
    ctx.hand("new_dep_changes", any("UsrCode?" in (e[7] or "") for e in edges2), f"item was not read again after new dependency changed: {edges2}")


def s16_page_attribute_rebound_and_base_page_changed(ctx: OracleContext) -> None:
    """16. A page attribute is bound to another column that a rule of the page reads; a page is changed that another extends."""
    ws1 = ctx.clone_indexed("attr")
    W.sub_raw(ws1 / "packages" / "UsrBase" / "Schemas" / "UsrOrder_BasePage" / "UsrOrder_BasePage.js", '"path": "PDS.UsrCode"', '"path": "PDS.UsrNote"')
    ctx.step_workspace(ws1, "attr_rebound")

    ws2 = ctx.clone_indexed("base_page")
    W.sub_raw(ws2 / "packages" / "UsrBase" / "Schemas" / "UsrOrder_BasePage" / "UsrOrder_BasePage.js", '"entitySchemaName": "UsrOrder"', '"entitySchemaName": "UsrStatus"')
    ctx.step_workspace(ws2, "base_page_changed")


def s17_two_page_scripts_both_listing_orders(ctx: OracleContext) -> None:
    """17. Two script files of one page give one attribute two columns, the folder listed in both orders.

    Runs outside the thread pool because it temporarily wraps `Path.glob` process-wide.
    """
    ws = ctx.clone()
    page_dir = ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder_BasePage"
    W.write_text_raw(
        page_dir / "UsrOrder_BasePageExtra.js",
        'define("UsrOrder_BasePage", /**SCHEMA_DEPS*/[]/**SCHEMA_DEPS*/, function() {\n'
        '\treturn {\n\t\tviewModelConfig: /**SCHEMA_VIEW_MODEL_CONFIG*/{"attributes": {"UsrCode": {"modelConfig": {"path": "PDS.UsrNote"}}}}/**SCHEMA_VIEW_MODEL_CONFIG*/\n\t};\n});\n',
    )
    ctx.init_ws(ws)
    rule_meta = ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder_BasePageBusinessRule" / "metadata.json"
    folder_suffix = "Schemas/UsrOrder_BasePage"

    W.bump_mtime(rule_meta)
    ctx.step_workspace(ws, "order_asc", glob_folder=folder_suffix, glob_order="asc", ref_glob_order="asc")

    W.bump_mtime(rule_meta)
    ctx.step_workspace(ws, "order_desc", glob_folder=folder_suffix, glob_order="desc", ref_glob_order="asc")


def s18_csharp_type_arrives_new_and_existing_file(ctx: OracleContext) -> None:
    """18. A C# type others name arrives in a new file; in a file that is there."""
    ws1 = ctx.clone_indexed("new_file")
    W.write_text_raw(
        ws1 / "packages" / "UsrBase" / "Files" / "cs" / "UsrLate.cs",
        "namespace Usr { public class UsrLateType { public int Go() { return 1; } } }\n",
    )
    ctx.step_workspace(ws1, "new_file")

    ws2 = ctx.clone_indexed("existing_file")
    W.sub_raw(
        ws2 / "packages" / "UsrNext" / "Files" / "cs" / "UsrHelperB.cs",
        "public class UsrHelperB",
        "public class UsrLateType { public int Go() { return 1; } }\n\tpublic class UsrHelperB",
    )
    ctx.step_workspace(ws2, "existing_file")


def s19_two_csharp_types_swap_files(ctx: OracleContext) -> None:
    """19. Two C# types change places between two files."""
    ws = ctx.clone_indexed()
    fa = ws / "packages" / "UsrBase" / "Files" / "cs" / "UsrHelperA.cs"
    fb = ws / "packages" / "UsrNext" / "Files" / "cs" / "UsrHelperB.cs"
    ta, tb = W.read_text_raw(fa), W.read_text_raw(fb)
    W.write_text_raw(fa, tb)
    W.bump_mtime(fa)
    W.write_text_raw(fb, ta)
    W.bump_mtime(fb)
    ctx.step_workspace(ws, "swap_types")


def s20_object_and_sql_same_name_new_uid(ctx: OracleContext) -> None:
    """20. An object and a SQL script of one name; the object gets a new UId."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    W.create_sql(base, "UsrOrder", 'select "Id" from "UsrStatus";\n')
    ctx.init_ws(ws)
    W.change_uid(base, "UsrOrder", W.uid("s20:new-uid:UsrOrder"))
    ctx.step_workspace(ws, "obj_new_uid")


def s21_direct_package_refresh_after_new_uid_then_workspace(ctx: OracleContext) -> None:
    """21. One package is refreshed directly after its object got a new UId, then the workspace."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    status_uid = json.loads(W.read_text_raw(base / "Schemas" / "UsrStatus" / "descriptor.json"))["Descriptor"]["UId"]
    W.create_binding(base, "UsrStatusLocal", "UsrStatus", status_uid)
    ctx.init_ws(ws)
    W.change_uid(base, "UsrStatus", W.uid("s21:new-uid:UsrStatus"))
    ctx.step_package_direct(ws, "UsrBase", "direct_pkg")
    ctx.step_workspace(ws, "workspace")


def s22_direct_package_refresh_base_changed_then_workspace(ctx: OracleContext) -> None:
    """22. One package is refreshed alone (public refresh on package path) after its base object changed, then the workspace."""
    ws = ctx.clone_indexed()
    W.sub_raw(ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json", '"UsrCode"', '"UsrCodeChanged"')
    ctx.step_one_package(ws, "UsrBase", "one_pkg")
    ctx.step_workspace(ws, "workspace")


def s23_object_arrives_beside_same_name_binding(ctx: OracleContext) -> None:
    """23. An object arrives beside a binding of the same name that is bound to it."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    W.create_binding(base, "UsrLateObj", "UsrLateObj")
    ctx.init_ws(ws)
    W.create_object(base, "UsrLateObj", "Late object")
    ctx.step_workspace(ws, "add_object")


def s24_parent_named_by_uid_alone_deleted(ctx: OracleContext) -> None:
    """24. A parent that is named by its UId alone is deleted."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    nxt = ws / "packages" / "UsrNext"
    third = ws / "packages" / "UsrThird"
    solo_uid = W.create_object(base, "UsrSoloBase", "Solo base", columns=[("UsrSoloCol", W.SHORT_TEXT_UID)])
    W.create_object(
        nxt, "UsrSoloChild", "Solo child",
        parent_name="", parent_uid=solo_uid,
        columns=[("UsrSoloOwn", W.SHORT_TEXT_UID)],
    )
    W.write_text_raw(
        third / "Files" / "cs" / "UsrSoloReader.cs",
        'namespace Usr { public class UsrSoloReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrSoloCol").From("UsrSoloChild"); } } }\n',
    )
    ctx.init_ws(ws)
    W.delete_schema(base, "UsrSoloBase")
    ctx.step_workspace(ws, "delete_parent")


def s25_package_arrives_and_goes_including_last(ctx: OracleContext) -> None:
    """25. A package arrives with the object a binding elsewhere names; a package goes, also the last one."""
    ws = ctx.clone("arrive_and_go")
    W.create_binding(ws / "packages" / "UsrThird", "UsrFourthBind", "UsrFourthObj")
    ctx.init_ws(ws)

    fourth = W.create_package(ws, "UsrFourth")
    W.create_object(fourth, "UsrFourthObj", "Fourth object")
    ctx.step_workspace(ws, "pkg_arrives")

    shutil.rmtree(fourth)
    inc2, _ = ctx.step_workspace(ws, "pkg_goes")
    gone_rows = sum(1 for t in reach.TABLES for r in inc2["snapshot"][t] if r[0] == "UsrFourth")
    ctx.hand("pkg_goes", gone_rows == 0, f"store still has rows of gone package UsrFourth ({gone_rows})")
    ans2 = ctx.find_schema(ws, "UsrFourthObj")
    ctx.hand("pkg_goes", ans2.startswith("no schema named UsrFourthObj") and "in UsrFourth" not in ans2, f"find_schema still answers for UsrFourth: {ans2}")

    ws_last = ctx.temp_root / "last_pkg"
    solo = W.create_package(ws_last, "UsrSolo")
    W.create_object(solo, "UsrSoloObj", "Solo object")
    ctx.init_ws(ws_last)
    shutil.rmtree(solo)
    inc3, _ = ctx.step_workspace(ws_last, "last_pkg_goes")
    left_rows = sum(len(inc3["snapshot"][t]) for t in reach.TABLES)
    ctx.hand("last_pkg_goes", left_rows == 0, f"store still has rows after last package went ({left_rows})")
    ans3 = ctx.find_schema(ws_last, "UsrSoloObj")
    ctx.hand("last_pkg_goes", "object in UsrSolo" not in ans3, f"find_schema still answers for gone package: {ans3}")


def s26_culture_changes(ctx: OracleContext) -> None:
    """26. The culture of the project changes (tie in a package with texts); another culture of one package becomes primary."""
    ws1 = ctx.clone("proj_culture")
    tie = W.create_package(ws1, "UsrTie")
    W.create_object(
        tie, "UsrTieObj", "TieEn",
        columns=[("UsrTieCol", W.SHORT_TEXT_UID)],
        extra_cultures={"uk-UA": {"Caption": "TieUk", "Columns.UsrTieCol.Caption": "ColUk"}},
    )
    W.write_text_raw(ws1 / "project.json", json.dumps({"culture": "en-US"}))
    ctx.init_ws(ws1)
    W.write_text_raw(ws1 / "project.json", json.dumps({"culture": "uk-UA"}))
    W.bump_mtime(ws1 / "project.json")
    ctx.step_workspace(ws1, "project_culture")

    ws2 = ctx.clone_indexed("pkg_culture")
    base = ws2 / "packages" / "UsrBase"
    filler = {f"Columns.UsrF{i}.Caption": f"F{i}" for i in range(40)}
    W.write_text_raw(base / "Resources" / "UsrOrder.Entity" / "resource.uk-UA.xml", W.resource_xml("uk-UA", {"Caption": "Zamovlennya"} | filler))
    W.write_text_raw(base / "Resources" / "UsrStatus.Entity" / "resource.uk-UA.xml", W.resource_xml("uk-UA", {"Caption": "StatusUk"}))
    ctx.step_workspace(ws2, "pkg_primary_culture")

    ws3 = ctx.clone_indexed("pkg_culture_and_obj")
    base3 = ws3 / "packages" / "UsrBase"
    W.write_text_raw(base3 / "Resources" / "UsrOrder.Entity" / "resource.uk-UA.xml", W.resource_xml("uk-UA", {"Caption": "Zamovlennya"} | filler))
    W.create_object(base3, "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    ctx.step_workspace(ws3, "pkg_culture_and_new_obj")


def s27_empty_pkg_version_depends_on_and_empty_resource(ctx: OracleContext) -> None:
    """27. An empty package gets a new version; DependsOn changes and nothing else; an empty resource folder appears."""
    ws1 = ctx.clone("empty_ver")
    empty = W.create_package(ws1, "UsrEmpty", version="1.0.0")
    ctx.init_ws(ws1)
    W.set_pkg_descriptor(empty, PackageVersion="2.0.0")
    ctx.step_workspace(ws1, "empty_pkg_version")
    ctx.step_workspace(ws1, "empty_pkg_forced_rebuild", rebuild=True)

    ws2 = ctx.clone_indexed("depends_only")
    nxt = ws2 / "packages" / "UsrNext"
    W.set_pkg_descriptor(nxt, DependsOn=[
        {"UId": W.uid("pkg:UsrBase"), "Name": "UsrBase", "PackageVersion": "8.2.3"},
        {"UId": W.uid("pkg:UsrThird"), "Name": "UsrThird", "PackageVersion": "8.2.3"},
    ])
    ctx.step_workspace(ws2, "depends_on_only")

    ws3 = ctx.clone("empty_res")
    base = ws3 / "packages" / "UsrBase"
    shutil.rmtree(base / "Resources" / "UsrStatus.Entity")
    ctx.init_ws(ws3)
    (base / "Resources" / "UsrStatus.Entity").mkdir(parents=True)
    ctx.step_workspace(ws3, "empty_resource_folder")


def s28_descriptorless_binding_and_unrelated_binding(ctx: OracleContext) -> None:
    """28. A binding without a descriptor that names a C# class, then an unrelated binding is added."""
    ws = ctx.clone()
    base = ws / "packages" / "UsrBase"
    W.write_text_raw(base / "Data" / "UsrBrokenBind" / "data.json", '{"PackageData": [{"Name": "UsrHelperA"}]}')
    ctx.init_ws(ws)
    W.create_binding(base, "UsrOtherBind", "UsrStatus")
    ctx.step_workspace(ws, "add_unrelated_binding")


def s29_fetched_base_written_changed_and_deleted(ctx: OracleContext) -> None:
    """29. A base is fetched into .creatio-bases; it is written again without a column; it goes."""
    acc_src = W.TOOLS / "objects" / "tests" / "fixtures" / "UsrPkg"

    def setup_replacing_account(ws: Path) -> Path:
        base = ws / "packages" / "UsrBase"
        shutil.copytree(acc_src / "Schemas" / "Account", base / "Schemas" / "Account")
        if (acc_src / "Resources" / "Account.Entity").is_dir():
            shutil.copytree(acc_src / "Resources" / "Account.Entity", base / "Resources" / "Account.Entity")
        W.write_text_raw(
            base / "Files" / "cs" / "UsrAccountReader.cs",
            'namespace Usr { public class UsrAccountReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrFetched").From("Account"); } } }\n',
        )
        return ws / ".creatio-bases" / "UsrBase" / "Account.json"

    with_col = json.dumps({"object": "Account", "schema": {"D2": [{"A2": "UsrFetched", "UId": W.uid("fetched:UsrFetched")}]}})
    without_col = json.dumps({"object": "Account", "schema": {"D2": []}})

    ws1 = ctx.clone("fetch")
    cache1 = setup_replacing_account(ws1)
    ctx.init_ws(ws1)
    W.write_text_raw(cache1, with_col)
    ctx.step_workspace(ws1, "fetch_base")

    ws2 = ctx.clone("drop_col")
    cache2 = setup_replacing_account(ws2)
    W.write_text_raw(cache2, with_col)
    ctx.init_ws(ws2)
    W.write_text_raw(cache2, without_col)
    W.bump_mtime(cache2)
    ctx.step_workspace(ws2, "drop_col_from_base")

    ws3 = ctx.clone("remove")
    cache3 = setup_replacing_account(ws3)
    W.write_text_raw(cache3, with_col)
    ctx.init_ws(ws3)
    cache3.unlink()
    ctx.step_workspace(ws3, "remove_base")


def s30_pull_same_bytes_new_times(ctx: OracleContext) -> None:
    """30. A package is written again with the same bytes and new times (a pull)."""
    ws = ctx.clone_indexed()
    for f in sorted((ws / "packages" / "UsrBase").rglob("*")):
        if f.is_file():
            f.write_bytes(f.read_bytes())
            W.bump_mtime(f)
    ctx.step_workspace(ws, "pull")


def s31_edit_keeping_size_and_time(ctx: OracleContext) -> None:
    """31. An edit that keeps size and time."""
    ws = ctx.clone_indexed()
    reader = ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrThirdReader.cs"
    st = reader.stat()
    raw = reader.read_bytes()
    assert b'"UsrGhost"' in raw
    reader.write_bytes(raw.replace(b'"UsrGhost"', b'"UsrOrder"'))
    os.utime(reader, ns=(st.st_atime_ns, st.st_mtime_ns))
    ctx.step_workspace(ws, "same_size_and_time")


def s32_process_column_broken_mended_deleted(ctx: OracleContext) -> None:
    """32. An object and a process that uses its column: the process reads another column, is broken, mended, deleted."""
    ws = ctx.clone_indexed()
    nxt = ws / "packages" / "UsrNext"
    meta = nxt / "Schemas" / "UsrOrder_Process" / "metadata.json"

    W.sub_raw(meta, W.uid("col:UsrOrder:UsrCode"), W.uid("col:UsrOrder:UsrNote"))
    W.sub_raw(meta, 'Column(\\"UsrCode\\")', 'Column(\\"UsrNote\\")')
    ctx.step_workspace(ws, "other_col")

    good_bytes = meta.read_bytes()
    meta.write_bytes(good_bytes[:120])
    W.bump_mtime(meta)
    ctx.step_workspace(ws, "broken")
    err_lines = ctx.lines(nxt, "error")
    ctx.hand("broken", any("UsrOrder_Process" in line for line in err_lines), f"lines('error') did not name broken process: {err_lines}")

    meta.write_bytes(good_bytes)
    W.bump_mtime(meta)
    inc_mended, _ = ctx.step_workspace(ws, "mended")
    err_after = ctx.lines(nxt, "error")
    ctx.hand("mended", not any("UsrOrder_Process" in line for line in err_after), f"lines('error') still names mended process: {err_after}")
    proc_edges = [e for e in inc_mended["snapshot"]["edges"] if e[0] == "UsrNext" and e[1] == "UsrOrder_Process" and e[3] == "UsrOrder"]
    ctx.hand("mended", len(proc_edges) >= 2, f"mended process did not recover its edges without rebuild: {proc_edges}")

    W.delete_schema(nxt, "UsrOrder_Process")
    ctx.step_workspace(ws, "deleted")


def s33_platform_version_changes(ctx: OracleContext) -> None:
    """33. Another version of the platform is set: links to stock objects are resolved again."""
    ws = ctx.clone()
    W.write_text_raw(
        ws / "packages" / "UsrThird" / "Files" / "cs" / "UsrStockReader.cs",
        'namespace Usr { public class UsrStockReader { void Run(UserConnection uc) { var s = new Select(uc).Column("Id").From("AIInsight"); } } }\n',
    )
    W.write_text_raw(ws / "project.json", json.dumps({"environment": {"platformVersion": "8.2.3"}}))
    ctx.init_ws(ws, project=True)

    W.write_text_raw(ws / "project.json", json.dumps({"environment": {"platformVersion": "8.3.2"}}))
    W.bump_mtime(ws / "project.json")
    inc1, _ = ctx.step_workspace(ws, "to_832", project=True)
    ai_edges1 = [e for e in inc1["snapshot"]["edges"] if e[1] == "Files/cs/UsrStockReader.cs" and e[3] == "AIInsight"]
    ctx.hand("to_832", any(e[4] is not None for e in ai_edges1), f"AIInsight was not resolved under 8.3.2: {ai_edges1}")

    W.write_text_raw(ws / "project.json", json.dumps({"environment": {"platformVersion": "8.2.3"}}))
    W.bump_mtime(ws / "project.json")
    inc2, _ = ctx.step_workspace(ws, "to_823", project=True)
    ai_edges2 = [e for e in inc2["snapshot"]["edges"] if e[1] == "Files/cs/UsrStockReader.cs" and e[3] == "AIInsight"]
    ctx.hand("to_823", any(e[4] is None for e in ai_edges2), f"AIInsight kept 8.3.2 UId under 8.2.3: {ai_edges2}")


def s34_two_copies_of_workspace_in_turns(ctx: OracleContext) -> None:
    """34. Two copies of one workspace used in turns in one process, each edited apart.

    Tests shared in-process scan caches in `server` mode; proves nothing extra in `cli` mode where every step is a new process.
    """
    ws_a = ctx.clone("copy_a")
    ws_b = ctx.clone("copy_b")
    ctx.init_ws(ws_a)
    ctx.init_ws(ws_b)

    W.sub_raw(ws_a / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json", '"UsrCode"', '"UsrCodeA"')
    ctx.step_workspace(ws_a, "edit_a")

    W.create_object(ws_b / "packages" / "UsrThird", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    ctx.step_workspace(ws_b, "edit_b")

    W.sub_raw(ws_a / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json", '"UsrCodeA"', '"UsrCode"')
    ctx.step_workspace(ws_a, "edit_a_again")


def s35_first_of_two_edges_rewritten_dependents_order(ctx: OracleContext) -> None:
    """35. The first of two edges is written again. By hand: dependents keeps its order."""
    ws = ctx.clone()
    third = ws / "packages" / "UsrThird"
    status_uid = json.loads(W.read_text_raw(ws / "packages" / "UsrBase" / "Schemas" / "UsrStatus" / "descriptor.json"))["Descriptor"]["UId"]
    W.create_binding(third, "UsrStatusA", "UsrStatus", status_uid)
    W.create_binding(third, "UsrStatusB", "UsrStatus", status_uid)
    ctx.init_ws(ws)
    before = ctx.dependents(ws, "UsrStatus")

    data_a = third / "Data" / "UsrStatusA" / "data.json"
    W.sub_raw(data_a, '"New"', '"NewUpdated"')
    _, ref_out = ctx.step_workspace(ws, "rewrite_first", dependents_of="UsrStatus")
    after = ctx.dependents(ws, "UsrStatus")
    ctx.hand("rewrite_first", after == before == ref_out["dependents"], f"dependents order changed: before={before} after={after} ref={ref_out['dependents']}")


SCENARIOS = [
    s01_add_object_named_by_csharp,
    s02_delete_and_restore_object_same_uid,
    s03_delete_base_with_child_and_layer,
    s04_delete_replacing_layer,
    s05_rename_object_uid_kept,
    s06_rename_base_layer_keeps_old_name,
    s07_move_object_and_move_base_behind_layer,
    s08_three_package_chain_last_renamed,
    s09_new_uid_same_name,
    s10_object_gets_another_parent,
    s11_base_column_renamed_through_child,
    s12_layer_column_renamed_and_type_changed,
    s13_query_switches_columns_and_back,
    s14_text_drops_object_reference,
    s15_dependency_set_changes_same_result_then_new_dep_changes,
    s16_page_attribute_rebound_and_base_page_changed,
    s17_two_page_scripts_both_listing_orders,
    s18_csharp_type_arrives_new_and_existing_file,
    s19_two_csharp_types_swap_files,
    s20_object_and_sql_same_name_new_uid,
    s21_direct_package_refresh_after_new_uid_then_workspace,
    s22_direct_package_refresh_base_changed_then_workspace,
    s23_object_arrives_beside_same_name_binding,
    s24_parent_named_by_uid_alone_deleted,
    s25_package_arrives_and_goes_including_last,
    s26_culture_changes,
    s27_empty_pkg_version_depends_on_and_empty_resource,
    s28_descriptorless_binding_and_unrelated_binding,
    s29_fetched_base_written_changed_and_deleted,
    s30_pull_same_bytes_new_times,
    s31_edit_keeping_size_and_time,
    s32_process_column_broken_mended_deleted,
    s33_platform_version_changes,
    s34_two_copies_of_workspace_in_turns,
    s35_first_of_two_edges_rewritten_dependents_order,
]
ISOLATED = {s17_two_page_scripts_both_listing_orders}


def _expand_known() -> tuple[Counter[tuple[str, str, str, str]], Counter[str]]:
    expected: Counter[tuple[str, str, str, str]] = Counter()
    by_cause: Counter[str] = Counter()
    for scenario, proc, table, fact, card, cause in K.KNOWN:
        if cause != "?":
            assert cause in K.CAUSES, f"unknown cause {cause!r} in known.py"
            assert card == K.CAUSES[cause][0], f"card mismatch for {cause!r}: {card!r} != {K.CAUSES[cause][0]!r}"
        procs = ("server", "cli") if proc == "both" else (proc,)
        for p in procs:
            expected[(scenario, p, table, fact)] += 1
            by_cause[cause] += 1
    return expected, by_cause


def _merge_actual(actual: Counter[tuple[str, str, str, str]]) -> list[tuple[str, str, str, str, str, str]]:
    old_meta: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    old_fallback: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    for sc, proc, tbl, fact, card, cause in K.KNOWN:
        old_meta[(sc, proc, tbl, fact)] = (card, cause)
        if proc == "both":
            old_fallback[(sc, "server", tbl, fact)] = (card, cause)
            old_fallback[(sc, "cli", tbl, fact)] = (card, cause)

    by_fact: dict[tuple[str, str, str], Counter[str]] = {}
    for (sc, proc, tbl, fact), count in actual.items():
        by_fact.setdefault((sc, tbl, fact), Counter())[proc] += count

    rows: list[tuple[str, str, str, str, str, str]] = []
    for (sc, tbl, fact), procs in sorted(by_fact.items()):
        both_n = min(procs["server"], procs["cli"])
        for _ in range(both_n):
            card, cause = old_meta.get((sc, "both", tbl, fact), ("?", "?"))
            rows.append((sc, "both", tbl, fact, card, cause))
        for proc in ("server", "cli"):
            for _ in range(procs[proc] - both_n):
                card, cause = old_meta.get((sc, proc, tbl, fact)) or old_fallback.get((sc, proc, tbl, fact)) or ("?", "?")
                rows.append((sc, proc, tbl, fact, card, cause))
    return rows


def render_known_py(actual: Counter[tuple[str, str, str, str]]) -> str:
    """Render the exact content of `known.py` from observed findings, keeping header/CAUSES and matching card+cause."""
    src = (HERE / "known.py").read_text(encoding="utf-8")
    marker = "\nKNOWN: list[tuple[str, str, str, str, str, str]] = ["
    head = src.split(marker, 1)[0]
    rows = _merge_actual(actual)
    body = [marker.lstrip("\n")] + [f"    {row!r}," for row in rows] + ["]"]
    return head + "\n" + "\n".join(body) + "\n"


def _prepare_templates(root: Path) -> tuple[Path, Path]:
    template = W.build_small_workspace(root / "template")
    template_indexed = root / "template_indexed"
    shutil.copytree(template, template_indexed)
    reach.cli_call({"op": "refresh_workspace", "workspace": str(template_indexed)})
    reach.checkpoint(reach.store_path(template_indexed))
    return template, template_indexed


def run_oracle() -> tuple[Counter[tuple[str, str, str, str]], float]:
    """Run all 35 scenarios in both processes against one persistent reference worker."""
    started = time.perf_counter()
    actual: Counter[tuple[str, str, str, str]] = Counter()
    parallel_scenarios = [fn for fn in SCENARIOS if fn not in ISOLATED]
    isolated_scenarios = [fn for fn in SCENARIOS if fn in ISOLATED]
    with tempfile.TemporaryDirectory(prefix="crt-ep-oracle-") as td:
        root = Path(td)
        template, template_indexed = _prepare_templates(root)
        with reach.RefWorker() as worker:
            def run_cli(fn):
                ctx = OracleContext("cli", fn.__name__, template, template_indexed, worker, root)
                fn(ctx)
                return fn.__name__, ctx.findings

            with ThreadPoolExecutor(max_workers=4) as pool:
                cli_futures = [pool.submit(run_cli, fn) for fn in parallel_scenarios]
                for fn in parallel_scenarios:
                    ctx = OracleContext("server", fn.__name__, template, template_indexed, worker, root)
                    fn(ctx)
                    for table, fact in ctx.findings:
                        actual[(fn.__name__, "server", table, fact)] += 1
                for fut in cli_futures:
                    sc_name, findings = fut.result()
                    for table, fact in findings:
                        actual[(sc_name, "cli", table, fact)] += 1

            # Process-global patches (s17) run alone, never beside other scenarios or threads.
            for fn in isolated_scenarios:
                for mode in ("server", "cli"):
                    ctx = OracleContext(mode, fn.__name__, template, template_indexed, worker, root)
                    fn(ctx)
                    for table, fact in ctx.findings:
                        actual[(fn.__name__, mode, table, fact)] += 1
    return actual, time.perf_counter() - started


def test_judge_can_fail_and_copy_keeps_times() -> None:
    """Permanent self-check: a skipped refresh fails the judge, consistency catches table/entry drift, and copying keeps mtimes."""
    class SkipRefreshContext(OracleContext):
        def call(self, req: dict) -> dict:
            if req["op"] == "refresh_workspace":
                return {"ok": True}
            return super().call(req)

    with tempfile.TemporaryDirectory(prefix="crt-ep-canary-") as td:
        root = Path(td)
        template, template_indexed = _prepare_templates(root)

        # 1. A copy of template_indexed keeps exact mtimes: nothing is read again.
        copied = root / "copied"
        shutil.copytree(template_indexed, copied)
        for pkg_name in ("UsrBase", "UsrNext", "UsrThird"):
            ch = reach.refresh_package(copied / "packages" / pkg_name)["changes"]
            assert ch == {"added": [], "changed": [], "removed": []}, f"copy lost timestamps in {pkg_name}: {ch}"

        # 2. Entry-vs-table consistency check catches deliberate drift.
        snap = reach.read_store(reach.store_path(copied), copied)
        assert not check_store_consistency(snap, "inc"), "clean store reported inconsistency"
        drifted = {**snap, "edges": snap["edges"][1:]}
        assert check_store_consistency(drifted, "inc"), "consistency check missed dropped edge row"

        # 3. Running a scenario through a door that skips refresh produces at least one finding.
        with reach.RefWorker() as worker:
            ctx = SkipRefreshContext("server", "canary", template, template_indexed, worker, root)
            s01_add_object_named_by_csharp(ctx)
            assert ctx.findings, "judge reported no findings when refresh was skipped"
    print("ok test_judge_can_fail_and_copy_keeps_times")


def test_index_oracle() -> None:
    actual, elapsed = run_oracle()
    expected, by_cause = _expand_known()
    unexpected = actual - expected
    resolved = expected - actual
    lines = []
    if unexpected:
        lines.append(f"unexpected differences ({sum(unexpected.values())}):")
        for (sc, proc, table, fact), count in sorted(unexpected.items()):
            suffix = f" (x{count})" if count > 1 else ""
            lines.append(f"  + {sc} [{proc}] {table}: {fact}{suffix}")
    if resolved:
        lines.append(f"known entries that no longer appear ({sum(resolved.values())}):")
        for (sc, proc, table, fact), count in sorted(resolved.items()):
            suffix = f" (x{count})" if count > 1 else ""
            lines.append(f"  - {sc} [{proc}] {table}: {fact}{suffix}")
    assert not lines, "\n".join(lines)
    summary = ", ".join(f"{cause}={n}" for cause, n in sorted(by_cause.items()))
    print(f"ok test_index_oracle ({len(SCENARIOS)} scenarios x 2 processes, {sum(actual.values())} known facts, {elapsed:.1f}s)")
    print(f"  causes: {summary}")


if __name__ == "__main__":
    if "--dump" in sys.argv:
        observed, _ = run_oracle()
        rendered = render_known_py(observed)
        if "--write" in sys.argv:
            (HERE / "known.py").write_bytes(rendered.encode("utf-8"))
        else:
            sys.stdout.buffer.write(rendered.encode("utf-8"))
    else:
        test_judge_can_fail_and_copy_keeps_times()
        test_index_oracle()
