"""The judge of the index: after every change, an incremental refresh equals a full rebuild.

    python crt-ep/tests/index/test_index_oracle.py            run the judge
    python crt-ep/tests/index/test_index_oracle.py --dump     print the lines of known.py (with --write: update known.py)

Every scenario runs in both user process models (`server` = one process, `cli` = a new process per step)
and is compared after every step against a rebuild of a copy of the workspace without a store in one
second process. Only `reach.py` imports the index; the list of known differences lives in `known.py`.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import generator as G  # noqa: E402
import known as K  # noqa: E402
import reach  # noqa: E402
import workspace as W  # noqa: E402

CAPTION_GROUPS = (("columns", "column"), ("elements", "element"), ("parameters", "parameter"), ("rules", "rule"))
CAPTION_KINDS = frozenset({"object", "page", "process", "dcm", "user-task", "rules", "classic"})
_MISSING = object()


def _canon(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _strip_stamp_mtime(stamp):
    """Replace only the `mtime` slot (index 1) of a file stamp list, keeping `size` and any 3rd+ elements."""
    if isinstance(stamp, list) and len(stamp) >= 2:
        return [stamp[0], "<mtime>", *stamp[2:]]
    return stamp


def _strip_files_mtimes(files):
    if not isinstance(files, dict):
        return files
    return {rel: _strip_stamp_mtime(st) for rel, st in files.items()}


def _strip_entry_mtimes(entry: dict) -> dict:
    """Keep every field of `entry` (including file sizes and 3rd+ stamp elements) while stripping only `mtime`."""
    if "files" not in entry or not isinstance(entry["files"], dict):
        return entry
    return {**entry, "files": _strip_files_mtimes(entry["files"])}


def _fmt_val(value) -> str:
    return "<missing>" if value is _MISSING else repr(value)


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


def _eq_strict(a, b) -> bool:
    return type(a) is type(b) and a == b


def check_store_consistency(snap: dict, side: str, *, packages: set[str] | None = None, step: str = "") -> list[tuple[str, str]]:
    """Verify on one store that every table (every column, both file stamps, row multiplicity, foreign rows, and
    head absent-vs-null projections) agrees exactly with `packages.head` and `nodes.entry`."""
    tag = f"{step}: " if step else ""
    issues: list[tuple[str, str]] = []

    def keep(pkg: str) -> bool:
        return packages is None or pkg in packages

    pkg_counts: Counter[str] = Counter()
    pkg_culture: dict[str, str] = {}
    pkg_unreadable: dict[str, int] = {}
    known_pkgs: set[str] = set()
    for name, uid, version, depends_on, culture, cultures, unreadable, raw_head in snap["packages"]:
        if not keep(name):
            continue
        pkg_counts[name] += 1
        if pkg_counts[name] > 1:
            issues.append(("consistency", f"{tag}{side} packages duplicate row for {name}"))
            continue
        known_pkgs.add(name)
        pkg_culture[name] = culture or ""
        pkg_unreadable[name] = unreadable
        head = json.loads(raw_head)
        # Check scalar columns (value + exact type) and JSON columns (exact projected value + absent-vs-null type check).
        for col, cval, hval in (
            ("uid", uid, None),  # the head has it, and nobody asks the column
            ("version", version, head.get("version")),
            ("culture", culture, head.get("culture")),
        ):
            if not _eq_strict(cval, hval):
                issues.append(("consistency", f"{tag}{side} packages.{name}.{col} != head: col={cval!r} head={hval!r}"))
        for col, raw_col, empty_val, expected_type in (
            ("depends_on", depends_on, [], list),
            ("cultures", cultures, {}, dict),
        ):
            try:
                parsed_col = json.loads(raw_col) if isinstance(raw_col, str) else raw_col
            except ValueError:
                issues.append(("consistency", f"{tag}{side} packages.{name}.{col} invalid JSON: {raw_col!r}"))
                continue
            hraw = head.get(col, _MISSING)
            if hraw is not _MISSING and hraw is not None and not isinstance(hraw, expected_type):
                issues.append(("consistency", f"{tag}{side} packages.{name}.head.{col} bad type: {hraw!r}"))
            hproj = empty_val if (hraw is _MISSING or hraw is None) else hraw
            if not _eq_strict(parsed_col, hproj):
                issues.append(("consistency", f"{tag}{side} packages.{name}.{col} != head: col={parsed_col!r} head={hproj!r}"))
            elif hraw is None:
                issues.append(("consistency", f"{tag}{side} packages.{name}.head.{col} is null while column holds {parsed_col!r}"))

    node_counts: Counter[tuple[str, str]] = Counter()
    known_nodes: set[tuple[str, str]] = set()
    exp_files: Counter[tuple] = Counter()
    exp_edges: Counter[tuple] = Counter()
    exp_refs: Counter[tuple] = Counter()
    exp_caps: Counter[tuple] = Counter()
    counted_unreadable: Counter[str] = Counter()

    for pkg, kind, name, uid, caption, summary, parent, raw_entry in snap["nodes"]:
        if not keep(pkg):
            continue
        if pkg not in known_pkgs:
            issues.append(("consistency", f"{tag}{side} nodes foreign package {pkg}/{name}"))
        node_counts[(pkg, name)] += 1
        if node_counts[(pkg, name)] > 1:
            issues.append(("consistency", f"{tag}{side} nodes duplicate row for {pkg}/{name}"))
            continue
        known_nodes.add((pkg, name))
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
            if not _eq_strict(cval, eval_):
                issues.append(("consistency", f"{tag}{side} nodes.{pkg}/{name}.{col} != entry: col={cval!r} entry={eval_!r}"))
        files_map = entry.get("files")
        if files_map is not None:
            if not isinstance(files_map, dict):
                issues.append(("consistency", f"{tag}{side} nodes.{pkg}/{name}.files is not a dict"))
            else:
                for rel, st in files_map.items():
                    if not isinstance(st, list) or len(st) < 2:
                        issues.append(("consistency", f"{tag}{side} nodes.{pkg}/{name}.files.{rel} malformed stamp"))
                    else:
                        exp_files[(pkg, name, rel, st[0], st[1])] += 1
        for dep in entry.get("deps") or []:
            exp_edges[(
                pkg, name, dep.get("kind"), dep.get("name"), dep.get("uid"),
                dep.get("via"), dep.get("ref"),
                json.dumps(dep["detail"], ensure_ascii=False) if dep.get("detail") else None,
            )] += 1
        reasons = entry.get("reasons") or {}
        binding_target = exp_parent if exp_kind == "data" and exp_parent else None
        ref_targets = set(entry.get("refs") or []) | ({binding_target} if binding_target else set())
        for to_name in sorted(ref_targets):
            reason = reasons.get(to_name)
            if to_name == binding_target:
                reason = "uid" if reason == "uid" else "metadata"
            exp_refs[(pkg, name, to_name, reason or "text")] += 1
        for cap_row in _expected_captions(pkg, name, exp_kind, pkg_culture.get(pkg, ""), entry):
            exp_caps[cap_row] += 1

    for pkg, stored_n in sorted(pkg_unreadable.items()):
        if not _eq_strict(stored_n, counted_unreadable[pkg]):
            issues.append(("consistency", f"{tag}{side} packages.{pkg}.unreadable={stored_n} != nodes={counted_unreadable[pkg]}"))

    for tname, expected in (("files", exp_files), ("edges", exp_edges), ("refs", exp_refs), ("captions", exp_caps)):
        actual = Counter(tuple(r) for r in snap[tname] if keep(r[0]))
        extra = actual - expected
        missing = expected - actual
        if tname == "files":
            # Detect pure-mtime mismatches without printing raw timestamps.
            extra_no_mt = Counter((r[0], r[1], r[2], r[3]) for r in extra.elements())
            miss_no_mt = Counter((r[0], r[1], r[2], r[3]) for r in missing.elements())
            mtime_only = extra_no_mt & miss_no_mt
            for key in sorted(mtime_only.elements()):
                issues.append(("consistency", f"{tag}{side} files mtime differs vs entry: {key}"))
            for key in sorted((extra_no_mt - mtime_only).elements()):
                foreign = " (foreign)" if (key[0], key[1]) not in known_nodes else ""
                issues.append(("consistency", f"{tag}{side} files extra vs entry{foreign}: {key}"))
            for key in sorted((miss_no_mt - mtime_only).elements()):
                issues.append(("consistency", f"{tag}{side} files missing vs entry: {key}"))
        else:
            for row in sorted(extra.elements(), key=str):
                foreign = " (foreign)" if (row[0], row[1]) not in known_nodes else ""
                issues.append(("consistency", f"{tag}{side} {tname} extra vs entry{foreign}: {row}"))
            for row in sorted(missing.elements(), key=str):
                issues.append(("consistency", f"{tag}{side} {tname} missing vs entry: {row}"))

    return issues


def _diff_file_stamp(tag: str, table: str, path: str, iv, rv) -> list[tuple[str, str]]:
    """Compare one file stamp `[size, mtime, *rest]`, comparing every element while never emitting a raw timestamp."""
    if isinstance(iv, list) and isinstance(rv, list) and len(iv) >= 2 and len(rv) >= 2:
        out: list[tuple[str, str]] = []
        out.extend(_diff_values(tag, table, f"{path}[0]", iv[0], rv[0]))
        if not _eq_strict(iv[1], rv[1]):
            out.append((table, f"{tag}~ {path}[1]: mtime differs"))
        if iv[2:] or rv[2:]:
            out.extend(_diff_values(tag, table, f"{path}[2:]", iv[2:], rv[2:]))
        return out
    sv_i = _MISSING if iv is _MISSING else _strip_stamp_mtime(iv)
    sv_r = _MISSING if rv is _MISSING else _strip_stamp_mtime(rv)
    return [(table, f"{tag}~ {path}: inc={_fmt_val(sv_i)} ref={_fmt_val(sv_r)}")]


def _expected_list_order(ic: Counter[str], rv_canon: list[str]) -> list[str]:
    """Deterministic canonical order for multiset `ic` relative to `rv_canon` (independent of `iv`'s order).
    At most one permutation of `ic` matches this order; every other permutation triggers an `order differs` fact,
    making list comparison mathematically injective (lossless) for fixed `rv`."""
    if rv_canon == sorted(rv_canon):
        return sorted(ic.elements())
    rc = Counter(rv_canon)
    rem_common = ic & rc
    added = sorted((ic - rc).elements())
    add_i = 0
    out: list[str] = []
    for item in rv_canon:
        if rem_common[item] > 0:
            rem_common[item] -= 1
            out.append(item)
        elif add_i < len(added):
            out.append(added[add_i])
            add_i += 1
    out.extend(added[add_i:])
    return out


def _diff_values(tag: str, table: str, path: str, iv, rv, *, is_files_map: bool = False) -> list[tuple[str, str]]:
    """General recursive JSON comparison: preserves absent-vs-null, exact type, list order (including mixed
    content+order changes), multiplicity, and every element of file stamps without ever emitting raw timestamps."""
    if iv is _MISSING and rv is _MISSING:
        return []
    if is_files_map:
        if isinstance(iv, dict) and isinstance(rv, dict):
            out: list[tuple[str, str]] = []
            for rel in sorted(set(iv) | set(rv)):
                out.extend(_diff_file_stamp(tag, table, f"{path}.{rel}", iv.get(rel, _MISSING), rv.get(rel, _MISSING)))
            return out
        sv_i = _MISSING if iv is _MISSING else _strip_files_mtimes(iv)
        sv_r = _MISSING if rv is _MISSING else _strip_files_mtimes(rv)
        return [(table, f"{tag}~ {path}: inc={_fmt_val(sv_i)} ref={_fmt_val(sv_r)}")]
    if iv is _MISSING or rv is _MISSING or type(iv) is not type(rv):
        return [(table, f"{tag}~ {path}: inc={_fmt_val(iv)} ref={_fmt_val(rv)}")]
    if isinstance(iv, dict):
        out = []
        for k in sorted(set(iv) | set(rv)):
            child_files = (table == "nodes" and k == "files" and "." not in path)
            out.extend(_diff_values(tag, table, f"{path}.{k}", iv.get(k, _MISSING), rv.get(k, _MISSING), is_files_map=child_files))
        return out
    if isinstance(iv, list):
        iv_canon = [_canon(x) for x in iv]
        rv_canon = [_canon(x) for x in rv]
        if iv_canon == rv_canon:
            return []
        ic = Counter(iv_canon)
        rc = Counter(rv_canon)
        out = [(table, f"{tag}+ {path}: {item}") for item in sorted((ic - rc).elements())]
        out += [(table, f"{tag}- {path}: {item}") for item in sorted((rc - ic).elements())]
        if ic == rc or iv_canon != _expected_list_order(ic, rv_canon):
            out.append((table, f"{tag}~ {path}: order differs inc={_canon(iv)} ref={_canon(rv)}"))
        return out
    if iv != rv:
        return [(table, f"{tag}~ {path}: inc={iv!r} ref={rv!r}")]
    return []


def _number_occurrences(diffs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Preserve within-step multiplicity by tagging repeated identical facts with `[#2]`, `[#3]`, ..."""
    seen: Counter[tuple[str, str]] = Counter()
    out: list[tuple[str, str]] = []
    for table, fact in diffs:
        seen[(table, fact)] += 1
        occ = seen[(table, fact)]
        out.append((table, fact if occ == 1 else f"{fact} [#{occ}]"))
    return out


def compare_snapshots(inc: dict, ref: dict, *, packages: set[str] | None = None,
                      check_marks: bool = True, step: str = "") -> list[tuple[str, str]]:
    """Compare two stores by proving each side's tables consistent with its heads/entries and comparing ONLY
    heads and entries whole via `_diff_values` (plus, when checked, whether every package says of itself that it is in line)."""
    tag = f"{step}: " if step else ""
    diffs: list[tuple[str, str]] = []
    diffs.extend(check_store_consistency(inc, "inc", packages=packages, step=step))
    diffs.extend(check_store_consistency(ref, "ref", packages=packages, step=step))

    def keep(pkg: str) -> bool:
        return packages is None or pkg in packages

    # 1. packages heads (whole JSON after volatile fields and workspace path)
    inc_pkgs = {r[0]: json.loads(r[7]) for r in inc["packages"] if keep(r[0])}
    ref_pkgs = {r[0]: json.loads(r[7]) for r in ref["packages"] if keep(r[0])}
    for pkg in sorted(set(inc_pkgs) - set(ref_pkgs)):
        diffs.append(("packages", f"{tag}+ {pkg} {_canon(inc_pkgs[pkg])}"))
    for pkg in sorted(set(ref_pkgs) - set(inc_pkgs)):
        diffs.append(("packages", f"{tag}- {pkg} {_canon(ref_pkgs[pkg])}"))
    for pkg in sorted(set(inc_pkgs) & set(ref_pkgs)):
        diffs.extend(_diff_values(tag, "packages", pkg, inc_pkgs[pkg], ref_pkgs[pkg]))
    for pkg in sorted(set(inc_pkgs) & set(ref_pkgs)) if check_marks else ():
        if not inc["marks"][pkg]["seen"]:
            diffs.append(("packages", f"{tag}~ {pkg} is not in line with the disk"))
        if inc["marks"][pkg]["names"] != ref["marks"][pkg]["names"]:
            diffs.append(("packages", f"{tag}~ {pkg} was matched with other names"))

    # 2. nodes entries (whole JSON after workspace path; mtime never printed)
    inc_nodes = {(r[0], r[2]): json.loads(r[7]) for r in inc["nodes"] if keep(r[0])}
    ref_nodes = {(r[0], r[2]): json.loads(r[7]) for r in ref["nodes"] if keep(r[0])}
    for key in sorted(set(inc_nodes) - set(ref_nodes)):
        diffs.append(("nodes", f"{tag}+ {key[0]}/{key[1]} {_canon(_strip_entry_mtimes(inc_nodes[key]))}"))
    for key in sorted(set(ref_nodes) - set(inc_nodes)):
        diffs.append(("nodes", f"{tag}- {key[0]}/{key[1]} {_canon(_strip_entry_mtimes(ref_nodes[key]))}"))
    for key in sorted(set(inc_nodes) & set(ref_nodes)):
        diffs.extend(_diff_values(tag, "nodes", f"{key[0]}/{key[1]}", inc_nodes[key], ref_nodes[key]))

    return _number_occurrences(diffs)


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
        self.findings.extend(compare_snapshots(inc_snap, ref_out["snapshot"], check_marks=True, step=step))
        return {"result": res, "snapshot": inc_snap}, ref_out

    def step_one_package(self, ws: Path, pkg_name: str, step: str) -> tuple[dict, dict]:
        """Refresh one package through the public workspace/package door (as a user calls it with a package path)."""
        pkg = ws / "packages" / pkg_name
        res = self.call({"op": "refresh_workspace", "workspace": str(pkg)})
        inc_snap = reach.read_store(reach.store_path(ws), ws)
        ref_out = self.ref_worker.rebuild(ws)
        self.findings.extend(
            compare_snapshots(inc_snap, ref_out["snapshot"], packages={pkg_name}, check_marks=False, step=step)
        )
        return {"result": res, "snapshot": inc_snap}, ref_out

    def step_package_direct(self, ws: Path, pkg_name: str, step: str, *, rebuild: bool = False) -> tuple[dict, dict]:
        """Refresh one package directly via PackageIndex (only scenario 21 keeps this door)."""
        pkg = ws / "packages" / pkg_name
        res = self.call({"op": "refresh_package", "package": str(pkg), "rebuild": rebuild})
        inc_snap = reach.read_store(reach.store_path(ws), ws)
        ref_out = self.ref_worker.rebuild(ws)
        self.findings.extend(
            compare_snapshots(inc_snap, ref_out["snapshot"], packages={pkg_name}, check_marks=False, step=step)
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

    Runs outside the thread pool because it changes what the bridge hears, for the whole process.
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
        "namespace Usr\n{\n\tpublic class UsrLateType { public int Go() { return 1; } }\n}\n",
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


def s36_one_package_alone_after_its_base_changed(ctx: OracleContext) -> None:
    """36. A column of a base goes; the package of a child in another package is refreshed alone, then the workspace."""
    ws = ctx.clone_indexed()
    W.sub_raw(ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder" / "metadata.json", '"UsrCode"', '"UsrCodeChanged"')
    ctx.step_one_package(ws, "UsrThird", "alone")
    ctx.step_workspace(ws, "workspace")


def s37_two_schemas_exchange_their_uids(ctx: OracleContext) -> None:
    """37. Two pages exchange their UIds; C# in another package names one by its UId."""
    ws = ctx.clone()
    base, folder = ws / "packages" / "UsrBase", ws / "packages" / "UsrThird" / "Files" / "cs"
    body = 'define("x", [], function() { return {}; });'
    uids = [W.create_page(base, name, name, parent_name="BasePage", parent_uid=W.uid("s37:base"), js_body=body) for name in ("UsrOnePage", "UsrTwoPage")]
    W.write_text_raw(folder / "UsrUidReader.cs", f"namespace Usr {{ public class UsrUidReader {{ /* {uids[0]} */ }} }}\n")
    ctx.init_ws(ws)
    for name, uid in zip(("UsrOnePage", "UsrTwoPage"), reversed(uids)):
        W.change_uid(base, name, uid)
    ctx.step_workspace(ws, "exchanged")


def s38_a_descriptor_comes_back(ctx: OracleContext) -> None:
    """38. A schema folder that lost its descriptor gets it back; C# in another package names the schema."""
    ws = ctx.clone()
    path = ws / "packages" / "UsrBase" / "Schemas" / "UsrGhost" / "descriptor.json"
    W.create_object(ws / "packages" / "UsrBase", "UsrGhost", "Ghost", columns=[("UsrCode", W.SHORT_TEXT_UID)])
    kept = W.read_text_raw(path)
    path.unlink()
    ctx.init_ws(ws)
    W.write_text_raw(path, kept)
    ctx.step_workspace(ws, "back")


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
    s36_one_package_alone_after_its_base_changed,
    s37_two_schemas_exchange_their_uids,
    s38_a_descriptor_comes_back,
]
ISOLATED = {s17_two_page_scripts_both_listing_orders}
DEFAULT_SEEDS = tuple(range(20))
DEFAULT_STEPS = 12
EXPECTED_PLANS_DIGEST = "626e05ccc180ef00ffb3b827812df7578c1cdfea5efd79270657978bf894f3a9"
VALID_PROCS = frozenset({"server", "cli", "both"})


def _has_platform_setting(ws: Path) -> bool:
    pjson = ws / "project.json"
    if not pjson.is_file():
        return False
    try:
        return bool((json.loads(W.read_text_raw(pjson)).get("environment") or {}).get("platformVersion"))
    except ValueError:
        return False


def _play_sequence(
    seq: tuple[tuple[str, tuple], ...],
    mode: str,
    label: str,
    template: Path,
    template_indexed: Path,
    worker: reach.RefWorker,
    root: Path,
) -> tuple[list[tuple[tuple[tuple[str, tuple], ...], str, str]], set[tuple[str, str]]]:
    """Play `seq` step by step, returning newly-appearing `(prefix, table, fact)` events and the final step's facts."""
    ctx = OracleContext(mode, label, template, template_indexed, worker, root)
    ws = ctx.clone_indexed("seq")
    prev: set[tuple[str, str]] = set()
    events: list[tuple[tuple[tuple[str, tuple], ...], str, str]] = []
    cur: set[tuple[str, str]] = set()
    for idx, step in enumerate(seq):
        G.apply_step(ws, step, template)
        before_len = len(ctx.findings)
        ctx.step_workspace(ws, step="", project=_has_platform_setting(ws))
        cur = set(ctx.findings[before_len:])
        prefix = seq[:idx + 1]
        for tbl, fact in sorted(cur - prev):
            events.append((prefix, tbl, fact))
        prev = cur
    return events, cur


def _replay_final_only(
    seq: tuple[tuple[str, tuple], ...],
    mode: str,
    label: str,
    template: Path,
    template_indexed: Path,
    worker: reach.RefWorker,
    root: Path,
) -> set[tuple[str, str]]:
    """Play `seq` refreshing incrementally on every step, comparing against rebuild on the final step only (used during shrinking)."""
    ctx = OracleContext(mode, label, template, template_indexed, worker, root)
    ws = ctx.clone_indexed("seq")
    for idx, step in enumerate(seq):
        G.apply_step(ws, step, template)
        use_project = _has_platform_setting(ws)
        if idx + 1 < len(seq):
            ctx.init_ws(ws, project=use_project)
        else:
            ctx.step_workspace(ws, step="", project=use_project)
    return set(ctx.findings)


def record_seed_events(
    seen: dict[tuple[str, str, str], list[tuple]],
    mode: str,
    events: list[tuple[tuple, str, str]],
) -> None:
    """Keep the first prefix from each seed where `(mode, table, fact)` appeared so shrinking sees every incomparable prefix."""
    first_in_seed: dict[tuple[str, str, str], tuple] = {}
    for prefix, tbl, fact in events:
        key = (mode, tbl, fact)
        if key not in first_in_seed:
            first_in_seed[key] = prefix
    for key, prefix in first_in_seed.items():
        bucket = seen.setdefault(key, [])
        if prefix not in bucket:
            bucket.append(prefix)


def shrink_prefixes(
    prefixes: list[tuple],
    is_valid,
    reproduces,
) -> tuple:
    """Shrink every recorded prefix for one fact and return the shortest witness (stable tie break)."""
    best: tuple | None = None
    for prefix in sorted(prefixes, key=lambda p: (len(p), p)):
        cand = G.shrink(prefix, is_valid, reproduces)
        if best is None or (len(cand), cand) < (len(best), best):
            best = cand
    assert best is not None
    return best


def _shrink_findings(
    targets: dict[tuple[str, str, str], list[tuple]],
    template: Path,
    template_indexed: Path,
    worker: reach.RefWorker,
    root: Path,
) -> dict[tuple[str, str, str], tuple[tuple[str, tuple], ...]]:
    """Shrink every kept prefix of each `(mode, table, fact)` and pick the shortest valid witness."""
    lock = threading.Lock()
    replay_cache: dict[tuple[str, tuple], Future] = {}
    valid_cache: dict[tuple, bool] = {}
    counter = 0

    def next_id() -> int:
        nonlocal counter
        with lock:
            counter += 1
            return counter

    def is_valid(sub: tuple) -> bool:
        with lock:
            if sub in valid_cache:
                return valid_cache[sub]
        if len(sub) > 1 and not is_valid(sub[:-1]):
            with lock:
                valid_cache[sub] = False
            return False
        ok = G.is_sequence_valid(sub, template, root / f"valid_{next_id()}")
        with lock:
            valid_cache[sub] = ok
        return ok

    def replay(mode: str, sub: tuple) -> set[tuple[str, str]]:
        ckey = (mode, sub)
        with lock:
            fut = replay_cache.get(ckey)
            if fut is None:
                fut = Future()
                replay_cache[ckey] = fut
                owner = True
            else:
                owner = False
        if not owner:
            return fut.result()
        try:
            res = _replay_final_only(sub, mode, f"shrink_{next_id()}", template, template_indexed, worker, root)
        except Exception as exc:
            fut.set_exception(exc)
            raise
        fut.set_result(res)
        return res

    def shrink_one(mode: str, tbl: str, fact: str, prefixes: list[tuple]) -> tuple[tuple[str, str, str], tuple]:
        def reproduces(sub: tuple) -> bool:
            return (tbl, fact) in replay(mode, sub)

        return (mode, tbl, fact), shrink_prefixes(prefixes, is_valid, reproduces)

    server_items = [(m, t, f, ps) for (m, t, f), ps in sorted(targets.items()) if m == "server"]
    cli_items = [(m, t, f, ps) for (m, t, f), ps in sorted(targets.items()) if m == "cli"]
    shrunk: dict[tuple[str, str, str], tuple[tuple[str, tuple], ...]] = {}

    with ThreadPoolExecutor(max_workers=6) as pool:
        cli_futs = [pool.submit(shrink_one, m, t, f, ps) for m, t, f, ps in cli_items]
        for m, t, f, ps in server_items:
            key, seq = shrink_one(m, t, f, ps)
            shrunk[key] = seq
        for fut in cli_futs:
            key, seq = fut.result()
            shrunk[key] = seq
    return shrunk


def _validate_proc(proc: str, where: str) -> tuple[str, ...]:
    assert proc in VALID_PROCS, f"invalid process mode {proc!r} in {where} (expected one of {sorted(VALID_PROCS)})"
    return ("server", "cli") if proc == "both" else (proc,)


def _expand_known() -> tuple[Counter[tuple[str, str, str, str]], Counter[str]]:
    expected: Counter[tuple[str, str, str, str]] = Counter()
    by_cause: Counter[str] = Counter()
    for scenario, proc, table, fact, card, cause in K.KNOWN:
        procs = _validate_proc(proc, "KNOWN")
        if cause != "?":
            assert cause in K.CAUSES, f"unknown cause {cause!r} in known.py"
            assert card == K.CAUSES[cause][0], f"card mismatch for {cause!r}: {card!r} != {K.CAUSES[cause][0]!r}"
        for p in procs:
            key = (scenario, p, table, fact)
            assert key not in expected, f"duplicate declaration in KNOWN: {key!r}"
            expected[key] += 1
            by_cause[cause] += 1
    return expected, by_cause


def record_path_events(
    seen: dict[tuple[str, str, str], list[tuple]],
    mode: str,
    events: list[tuple[tuple, str, str]],
) -> None:
    """Keep every per-path first prefix `(prefix, table, fact)` without discarding sibling branches."""
    for prefix, tbl, fact in events:
        bucket = seen.setdefault((mode, tbl, fact), [])
        if prefix not in bucket:
            bucket.append(prefix)


def _expand_generated_known() -> tuple[set[tuple[str, str, str]], Counter[str], dict[str, dict[tuple, list[tuple[str, str]]]]]:
    """Validate `GENERATED_KNOWN` (non-empty sequences, valid modes, causes, no duplicates) and return expected keys,
    cause counts, and replay groups per mode."""
    expected: set[tuple[str, str, str]] = set()
    by_cause: Counter[str] = Counter()
    replays: dict[str, dict[tuple, list[tuple[str, str]]]] = {"server": {}, "cli": {}}
    for seq, proc, table, fact, card, cause in K.GENERATED_KNOWN:
        assert isinstance(seq, tuple) and len(seq) > 0, f"empty sequence in GENERATED_KNOWN for {(proc, table, fact)!r}"
        modes = _validate_proc(proc, "GENERATED_KNOWN")
        if cause != "?":
            assert cause in K.CAUSES, f"unknown cause {cause!r} in GENERATED_KNOWN"
            assert card == K.CAUSES[cause][0], f"card mismatch for {cause!r}: {card!r} != {K.CAUSES[cause][0]!r}"
        for mode in modes:
            key = (mode, table, fact)
            assert key not in expected, f"duplicate declaration in GENERATED_KNOWN: {key!r}"
            expected.add(key)
            by_cause[cause] += 1
            replays[mode].setdefault(seq, []).append((table, fact))
    return expected, by_cause, replays


def _maximal_sequences(by_seq: dict[tuple, list[tuple[str, str]]]) -> list[tuple]:
    """Return sequences not a strict prefix of another sequence in `by_seq` (for uninterrupted single-path server replay)."""
    seqs = sorted(by_seq)
    out: list[tuple] = []
    for s in seqs:
        if not any(len(other) > len(s) and other[:len(s)] == s for other in seqs):
            out.append(s)
    return out


def _play_server_replay(
    seq: tuple,
    by_seq: dict[tuple, list[tuple[str, str]]],
    allowed_facts: set[tuple[str, str]],
    template: Path,
    template_indexed: Path,
    worker: reach.RefWorker,
    root: Path,
    replay_id: int,
) -> tuple[list[tuple[tuple, str, str, str]], list[tuple[tuple, str, str]], set[tuple[tuple, str, str, str]]]:
    """Play one server sequence from the indexed template on ONE path from start to end (no mid-sequence store copy)."""
    missing: list[tuple[tuple, str, str, str]] = []
    unlisted: list[tuple[tuple, str, str]] = []
    visited: set[tuple[tuple, str, str, str]] = set()
    seen_on_path: set[tuple[str, str]] = set()
    ctx = OracleContext("server", f"srv_replay_{replay_id}", template, template_indexed, worker, root)
    ws = ctx.clone_indexed("path")
    for idx, step in enumerate(seq):
        prefix = seq[:idx + 1]
        if not G.step_possible(ws, step):
            for s, facts in by_seq.items():
                if len(s) >= len(prefix) and s[:len(prefix)] == prefix:
                    for tbl, fact in facts:
                        visited.add((s, "server", tbl, fact))
                        missing.append((s, "server", tbl, f"invalid sequence: {fact}"))
            break
        G.apply_step(ws, step, template)
        before_len = len(ctx.findings)
        ctx.step_workspace(ws, step="", project=_has_platform_setting(ws))
        cur = set(ctx.findings[before_len:])
        for tbl, fact in sorted(cur):
            if (tbl, fact) not in allowed_facts and (tbl, fact) not in seen_on_path:
                unlisted.append((prefix, tbl, fact))
                seen_on_path.add((tbl, fact))
        if prefix in by_seq:
            for tbl, fact in by_seq[prefix]:
                visited.add((prefix, "server", tbl, fact))
                if (tbl, fact) not in cur:
                    missing.append((prefix, "server", tbl, fact))
    return missing, unlisted, visited


def _build_replay_trie(by_seq: dict[tuple, list[tuple[str, str]]]) -> dict:
    """Group CLI sequences by equal beginnings so shared prefixes are replayed once (each CLI step is a fresh process)."""
    trie: dict = {}
    for seq in sorted(by_seq):
        node = trie
        for step in seq:
            node = node.setdefault(step, {})
    return trie


def _walk_cli_replay_branch(
    first_step: tuple,
    subtree: dict,
    by_seq: dict[tuple, list[tuple[str, str]]],
    allowed_facts: set[tuple[str, str]],
    template: Path,
    template_indexed: Path,
    worker: reach.RefWorker,
    root: Path,
    branch_id: int,
) -> tuple[list[tuple[tuple, str, str, str]], list[tuple[tuple, str, str]], set[tuple[tuple, str, str, str]]]:
    """Replay one top-level branch of the CLI shared-prefix trie, keeping the first occurrence on EACH root-to-leaf path."""
    missing: list[tuple[tuple, str, str, str]] = []
    unlisted: list[tuple[tuple, str, str]] = []
    visited: set[tuple[tuple, str, str, str]] = set()
    ctx = OracleContext("cli", f"cli_replay_{branch_id}", template, template_indexed, worker, root)
    slot = 0

    def dfs(ws: Path, prefix: tuple, step: tuple, children: dict, seen_on_path: frozenset[tuple[str, str]]) -> None:
        nonlocal slot
        if not G.step_possible(ws, step):
            for seq, facts in by_seq.items():
                if len(seq) >= len(prefix) and seq[:len(prefix)] == prefix:
                    for tbl, fact in facts:
                        visited.add((seq, "cli", tbl, fact))
                        missing.append((seq, "cli", tbl, f"invalid sequence: {fact}"))
            return
        G.apply_step(ws, step, template)
        before_len = len(ctx.findings)
        ctx.step_workspace(ws, step="", project=_has_platform_setting(ws))
        cur = set(ctx.findings[before_len:])
        newly_unlisted: list[tuple[str, str]] = []
        for tbl, fact in sorted(cur):
            if (tbl, fact) not in allowed_facts and (tbl, fact) not in seen_on_path:
                unlisted.append((prefix, tbl, fact))
                newly_unlisted.append((tbl, fact))
        next_seen = seen_on_path | frozenset(newly_unlisted)
        if prefix in by_seq:
            for tbl, fact in by_seq[prefix]:
                visited.add((prefix, "cli", tbl, fact))
                if (tbl, fact) not in cur:
                    missing.append((prefix, "cli", tbl, fact))
        child_items = sorted(children.items())
        if len(child_items) == 1:
            next_step, next_sub = child_items[0]
            dfs(ws, prefix + (next_step,), next_step, next_sub, next_seen)
        elif len(child_items) > 1:
            reach.checkpoint(reach.store_path(ws))
            for next_step, next_sub in child_items:
                slot += 1
                branch_ws = ctx.temp_root / f"branch_{slot}"
                shutil.copytree(ws, branch_ws)
                dfs(branch_ws, prefix + (next_step,), next_step, next_sub, next_seen)

    ws0 = ctx.clone_indexed("root")
    dfs(ws0, (first_step,), first_step, subtree, frozenset())
    return missing, unlisted, visited


def _start_cli_replays(pool: ThreadPoolExecutor, replays: dict, allowed: set[tuple[str, str, str]], template: Path,
                       template_indexed: Path, worker: reach.RefWorker, root: Path) -> list[Future]:
    """Start the command-line replays: one task per first step of the shared-prefix trie."""
    cli_allowed = {(t, f) for m, t, f in allowed if m == "cli"}
    return [
        pool.submit(_walk_cli_replay_branch, step, sub, replays["cli"], cli_allowed, template, template_indexed, worker, root, i)
        for i, (step, sub) in enumerate(sorted(_build_replay_trie(replays["cli"]).items()))
    ]


def _finish_replays(
    cli_futs: list[Future], replays: dict, allowed: set[tuple[str, str, str]], template: Path,
    template_indexed: Path, worker: reach.RefWorker, root: Path,
) -> tuple[list[tuple[tuple, str, str, str]], dict[tuple[str, str, str], list[tuple]], set[tuple[tuple, str, str, str]]]:
    """Play the server replays in this thread (each on one path), then collect the command-line ones."""
    missing: list[tuple[tuple, str, str, str]] = []
    unlisted_seen: dict[tuple[str, str, str], list[tuple]] = {}
    visited: set[tuple[tuple, str, str, str]] = set()
    server_allowed = {(t, f) for m, t, f in allowed if m == "server"}
    results = [
        ("server", _play_server_replay(seq, replays["server"], server_allowed, template, template_indexed, worker, root, i))
        for i, seq in enumerate(_maximal_sequences(replays["server"]))
    ]
    results += [("cli", fut.result()) for fut in cli_futs]
    for mode, (m_err, u_err, vis) in results:
        missing.extend(m_err)
        visited.update(vis)
        record_path_events(unlisted_seen, mode, u_err)
    return missing, unlisted_seen, visited


def _run_suite(
    seeds: tuple[int, ...],
    steps: int,
    template: Path,
    template_indexed: Path,
    worker: reach.RefWorker,
    root: Path,
    *,
    run_named: bool,
    replays: dict[str, dict[tuple, list[tuple[str, str]]]] | None = None,
    allowed_generated: set[tuple[str, str, str]] | None = None,
) -> tuple[
    Counter[tuple[str, str, str, str]],
    dict[tuple[str, str, str], list[tuple]],
    dict[int, tuple[tuple[str, tuple], ...]],
    list[tuple[tuple, str, str, str]],
    dict[tuple[str, str, str], list[tuple]],
    set[tuple[tuple, str, str, str]],
]:
    """Single shared runner for both the ordinary judge and `--dump`: runs named scenarios, generated seeds, and
    (when provided) full-step replay verification (server on one path, cli via shared-prefix trie)."""
    actual: Counter[tuple[str, str, str, str]] = Counter()
    seen: dict[tuple[str, str, str], list[tuple]] = {}
    plans: dict[int, tuple[tuple[str, tuple], ...]] = {}
    replay_missing: list[tuple[tuple, str, str, str]] = []
    replay_unlisted: dict[tuple[str, str, str], list[tuple]] = {}
    replay_visited: set[tuple[tuple, str, str, str]] = set()

    parallel_scenarios = [fn for fn in SCENARIOS if fn not in ISOLATED] if run_named else []
    isolated_scenarios = [fn for fn in SCENARIOS if fn in ISOLATED] if run_named else []
    even_seeds = [s for s in seeds if s % 2 == 0]
    odd_seeds = [s for s in seeds if s % 2 == 1]

    def run_cli_named(fn):
        ctx = OracleContext("cli", fn.__name__, template, template_indexed, worker, root)
        fn(ctx)
        return fn.__name__, ctx.findings

    def run_odd_seed(seed: int):
        seq = G.generate_sequence(seed, steps, template, root / f"gen_plan_{seed}")
        events, _ = _play_sequence(seq, "cli", f"seed_{seed}", template, template_indexed, worker, root)
        return seed, seq, events

    with ThreadPoolExecutor(max_workers=8) as pool:
        named_cli_futs = [pool.submit(run_cli_named, fn) for fn in parallel_scenarios]
        odd_futs = [pool.submit(run_odd_seed, seed) for seed in odd_seeds]
        even_plan_futs = {
            seed: pool.submit(G.generate_sequence, seed, steps, template, root / f"gen_plan_{seed}")
            for seed in even_seeds
        }
        replay_args = (replays, allowed_generated, template, template_indexed, worker, root)
        replay_cli_futs = _start_cli_replays(pool, *replay_args) if replays is not None else []

        # Main thread runs all server-mode work sequentially (never concurrently in one process).
        for fn in parallel_scenarios:
            ctx = OracleContext("server", fn.__name__, template, template_indexed, worker, root)
            fn(ctx)
            for table, fact in ctx.findings:
                actual[(fn.__name__, "server", table, fact)] += 1
        for seed in even_seeds:
            seq = even_plan_futs[seed].result()
            plans[seed] = seq
            events, _ = _play_sequence(seq, "server", f"seed_{seed}", template, template_indexed, worker, root)
            record_seed_events(seen, "server", events)
        if replays is not None:
            replay_missing, replay_unlisted, replay_visited = _finish_replays(replay_cli_futs, *replay_args)

        for fut in named_cli_futs:
            sc_name, findings = fut.result()
            for table, fact in findings:
                actual[(sc_name, "cli", table, fact)] += 1
        for fut in odd_futs:
            seed, seq, events = fut.result()
            plans[seed] = seq
            record_seed_events(seen, "cli", events)

    for fn in isolated_scenarios:
        for mode in ("server", "cli"):
            ctx = OracleContext(mode, fn.__name__, template, template_indexed, worker, root)
            fn(ctx)
            for table, fact in ctx.findings:
                actual[(fn.__name__, mode, table, fact)] += 1

    return actual, seen, plans, replay_missing, replay_unlisted, replay_visited


def _card_of(cause: str) -> str:
    """`CAUSES` says which card a cause belongs to, for every line."""
    return K.CAUSES.get(cause, ("?", ""))[0]


def _merge_actual(actual: Counter[tuple[str, str, str, str]]) -> list[tuple[str, str, str, str, str, str]]:
    old_meta = {(sc, proc, tbl, fact): cause for sc, proc, tbl, fact, _, cause in K.KNOWN}

    by_fact: dict[tuple[str, str, str], Counter[str]] = {}
    for (sc, proc, tbl, fact), count in actual.items():
        by_fact.setdefault((sc, tbl, fact), Counter())[proc] += count

    rows: list[tuple[str, str, str, str, str, str]] = []
    for (sc, tbl, fact), procs in sorted(by_fact.items()):
        both_n = min(procs["server"], procs["cli"])
        for _ in range(both_n):
            cause = old_meta.get((sc, "both", tbl, fact), "?")
            rows.append((sc, "both", tbl, fact, _card_of(cause), cause))
        for proc in ("server", "cli"):
            for _ in range(procs[proc] - both_n):
                cause = old_meta.get((sc, proc, tbl, fact), "?")
                rows.append((sc, proc, tbl, fact, _card_of(cause), cause))
    return rows


def _merge_generated(shrunk: dict[tuple[str, str, str], tuple]) -> list[tuple[tuple, str, str, str, str, str]]:
    """Merge shrunk generated findings; preserve the cause ONLY on an exact `(seq, proc, tbl, fact)` match."""
    old_exact = {(seq, proc, tbl, fact): cause for seq, proc, tbl, fact, _, cause in K.GENERATED_KNOWN}

    grouped: dict[tuple[tuple, str, str], set[str]] = {}
    for (mode, tbl, fact), seq in shrunk.items():
        grouped.setdefault((seq, tbl, fact), set()).add(mode)

    rows: list[tuple[tuple, str, str, str, str, str]] = []
    for (seq, tbl, fact), modes in sorted(grouped.items()):
        proc = "both" if modes == {"server", "cli"} else next(iter(modes))
        cause = old_exact.get((seq, proc, tbl, fact), "?")
        rows.append((seq, proc, tbl, fact, _card_of(cause), cause))
    return rows


def render_known_py(
    actual: Counter[tuple[str, str, str, str]] | None,
    gen_shrunk: dict[tuple[str, str, str], tuple],
) -> str:
    """Render the exact content of `known.py`, keeping header/CAUSES and `STOP_KNOWN` intact but for the card of a cause."""
    src = (HERE / "known.py").read_text(encoding="utf-8")
    marker_known = "\nKNOWN: list[tuple[str, str, str, str, str, str]] = ["
    marker_stop = "\n# Stop and concurrency findings:"
    head = src.split(marker_known, 1)[0]
    tail = marker_stop + src.split(marker_stop, 1)[1] if marker_stop in src else "\n"
    for row in K.STOP_KNOWN:
        tail = tail.replace(repr(row), repr((*row[:4], _card_of(row[5]), row[5])))

    known_rows = list(K.KNOWN) if actual is None else _merge_actual(actual)
    gen_rows = _merge_generated(gen_shrunk)

    lines = [
        marker_known.lstrip("\n"),
        *[f"    {row!r}," for row in known_rows],
        "]",
        "",
        "# Generated sequence findings: (shortest_sequence, process, table, fact, card, cause)",
        "GENERATED_KNOWN: list[tuple[tuple[tuple[str, tuple], ...], str, str, str, str, str]] = [",
        *[f"    {row!r}," for row in gen_rows],
        "]",
    ]
    return head + "\n" + "\n".join(lines) + "\n" + tail


def _prepare_templates(root: Path) -> tuple[Path, Path]:
    template = W.build_small_workspace(root / "template")
    template_indexed = root / "template_indexed"
    shutil.copytree(template, template_indexed)
    reach.cli_call({"op": "refresh_workspace", "workspace": str(template_indexed)})
    reach.checkpoint(reach.store_path(template_indexed))
    return template, template_indexed


def test_shrinker_without_index() -> None:
    """Point 3, Review #4, #10, #12: shrinker, multi-prefix recorder, edit_text precondition, and seed deduplication."""
    assert G.shrink((1, 2, 3), lambda sub: True, lambda sub: 1 in sub and 3 in sub) == (1, 3)
    assert G.shrink((1, 2, 3), lambda sub: not (3 in sub and 2 not in sub), lambda sub: 1 in sub and 3 in sub) == (1, 2, 3)
    assert G.shrink((1, 2, 3, 4), lambda sub: True, lambda sub: 2 in sub and 4 in sub) == (2, 4)

    # Review #4 counterexample: prefixes (1, 2) and (3, 4, 5) where fact X holds for (1, 2) or any sub containing 5 -> (5,).
    recorded: dict[tuple[str, str, str], list[tuple]] = {}
    record_seed_events(recorded, "server", [((1, 2), "nodes", "X")])
    record_seed_events(recorded, "server", [((3, 4, 5), "nodes", "X")])
    best = shrink_prefixes(recorded[("server", "nodes", "X")], lambda sub: True, lambda sub: sub == (1, 2) or 5 in sub)
    assert best == (5,), f"expected (5,), got {best}"

    # Review 2 #8 counterexample: sibling replay branches ABC and AD both produce X -> keep both, shrink returns AD.
    branch_rec: dict[tuple[str, str, str], list[tuple]] = {}
    record_path_events(branch_rec, "cli", [(("A", "B", "C"), "nodes", "X"), (("A", "D"), "nodes", "X")])
    best_b = shrink_prefixes(
        branch_rec[("cli", "nodes", "X")],
        lambda sub: True,
        lambda sub: sub in (("A", "B", "C"), ("A", "D")),
    )
    assert best_b == ("A", "D"), f"expected ('A', 'D'), got {best_b}"

    # Review 2 #7: bounded closure helper stops on non-reproducing witness or non-shrinking round.
    try:
        _close_shrunk(
            {("server", "nodes", "F"): (("op", ()),)},
            replay_fn=lambda replays, allowed, rnd: ([((("op", ()),), "server", "nodes", "F")], {}, set()),
            shrink_fn=lambda targets, rnd: {},
        )
        raise AssertionError("closure accepted non-reproducing witness")
    except RuntimeError as exc:
        assert "failed to reproduce" in str(exc)

    try:
        _close_shrunk(
            {("server", "nodes", "F"): (("op", ()),)},
            replay_fn=lambda replays, allowed, rnd: ([], {("server", "nodes", "F"): [(("op", ()),)]}, set()),
            shrink_fn=lambda targets, rnd: {("server", "nodes", "F"): (("op", ()),)},
        )
        raise AssertionError("closure did not stop on non-progress round")
    except RuntimeError as exc:
        assert "did not converge" in str(exc)

    # Review #12: duplicate seeds deduplicated in input order.
    assert _parse_seeds("1,1,2,1") == (1, 2)
    print("ok test_shrinker_without_index")


def _assert_consistency_catches_all_tables(clean_snap: dict) -> None:
    """Item 1: prove for every table that changed, missing, doubled, and foreign rows are caught."""
    assert not check_store_consistency(clean_snap, "inc"), "clean store reported inconsistency"

    # 1. packages: changed column, doubled row, missing row (makes nodes foreign), null-vs-absent head list
    s = copy.deepcopy(clean_snap)
    s["packages"][0][2] = "9.9.9"
    assert check_store_consistency(s, "inc"), "packages changed column missed"

    s = copy.deepcopy(clean_snap)
    s["packages"].append(list(s["packages"][0]))
    assert check_store_consistency(s, "inc"), "packages doubled row missed"

    s = copy.deepcopy(clean_snap)
    s["packages"].pop(0)
    assert check_store_consistency(s, "inc"), "packages missing row missed"

    s = copy.deepcopy(clean_snap)
    h = json.loads(s["packages"][0][7])
    h["depends_on"] = None
    s["packages"][0][7] = json.dumps(h)
    assert check_store_consistency(s, "inc"), "packages head null vs [] missed"

    # 2. nodes: changed column, missing row, doubled row, foreign package row
    s = copy.deepcopy(clean_snap)
    s["nodes"][0][5] = "CHANGED"
    assert check_store_consistency(s, "inc"), "nodes changed column missed"

    s = copy.deepcopy(clean_snap)
    s["nodes"].pop(0)
    assert check_store_consistency(s, "inc"), "nodes missing row missed"

    s = copy.deepcopy(clean_snap)
    s["nodes"].append(list(s["nodes"][0]))
    assert check_store_consistency(s, "inc"), "nodes doubled row missed"

    s = copy.deepcopy(clean_snap)
    foreign_node = list(s["nodes"][0])
    foreign_node[0] = "UsrForeignPkg"
    s["nodes"].append(foreign_node)
    assert check_store_consistency(s, "inc"), "nodes foreign package row missed"

    # 3-6. files (both size and mtime!), edges, refs, captions: changed, missing, doubled, foreign
    for tname, col_idx, bad_val in (
        ("files", 3, 999999),
        ("files", 4, 1),  # mtime stamp
        ("edges", 5, "mutated_via"),
        ("refs", 2, "UsrMutatedRef"),
        ("captions", 5, "MUTATED_CAPTION"),
    ):
        s = copy.deepcopy(clean_snap)
        s[tname][0][col_idx] = bad_val
        issues = check_store_consistency(s, "inc")
        assert issues, f"{tname} changed col {col_idx} missed"
        if tname == "files" and col_idx == 4:
            assert "mtime differs" in issues[0][1] and "1)" not in issues[0][1], issues

    for tname in ("files", "edges", "refs", "captions"):
        s = copy.deepcopy(clean_snap)
        s[tname].pop(0)
        assert check_store_consistency(s, "inc"), f"{tname} missing row missed"

        s = copy.deepcopy(clean_snap)
        s[tname].append(list(s[tname][0]))
        assert check_store_consistency(s, "inc"), f"{tname} doubled row missed"

        s = copy.deepcopy(clean_snap)
        frow = list(s[tname][0])
        frow[1] = "UsrForeignNode"
        s[tname].append(frow)
        assert any("foreign" in msg for _, msg in check_store_consistency(s, "inc")), f"{tname} foreign row missed"


def test_judge_can_fail_and_copy_keeps_times() -> None:
    """Permanent self-check: skipped refresh fails, consistency catches all 4 mutations per table, copy keeps mtimes,
    mixed list diff/order and 3rd stamp element caught, edit_text non-repeatable."""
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

        # 2. Complete entry/head-vs-table consistency check on all 6 tables.
        snap = reach.read_store(reach.store_path(copied), copied)
        _assert_consistency_catches_all_tables(snap)

        # 3. Review 2 #2 & #3: mixed list order+content diff, 3rd file-stamp element, absent-vs-null head uid.
        s_mix = copy.deepcopy(snap)
        for r in s_mix["nodes"]:
            if r[0] == "UsrBase" and r[2] == "UsrOrder_BasePageBusinessRule":
                e = json.loads(r[7])
                e["deps"] = list(reversed(e["deps"]))
                e["deps"][0]["detail"] = ["UsrNote"]
                r[7] = json.dumps(e, sort_keys=True)
        # Compare entries directly via _diff_values (bypassing consistency which would also flag edges):
        inc_e = next(json.loads(r[7]) for r in s_mix["nodes"] if r[0] == "UsrBase" and r[2] == "UsrOrder_BasePageBusinessRule")
        ref_e = next(json.loads(r[7]) for r in snap["nodes"] if r[0] == "UsrBase" and r[2] == "UsrOrder_BasePageBusinessRule")
        mix_diffs = _diff_values("", "nodes", "UsrBase/UsrOrder_BasePageBusinessRule", inc_e, ref_e)
        assert any("order differs" in f for _, f in mix_diffs), f"mixed content+order diff missed order: {mix_diffs}"

        s_st0, s_st1 = copy.deepcopy(snap), copy.deepcopy(snap)
        for s_st, extra_val in ((s_st0, 0), (s_st1, 1)):
            for r in s_st["nodes"]:
                if r[0] == "UsrBase" and r[2] == "UsrOrder":
                    e = json.loads(r[7])
                    first_k = sorted(e["files"])[0]
                    e["files"][first_k].append(extra_val)
                    r[7] = json.dumps(e, sort_keys=True)
        d_st0 = compare_snapshots(s_st0, snap)
        d_st1 = compare_snapshots(s_st1, snap)
        assert d_st0 and d_st1 and d_st0 != d_st1, f"3rd file stamp element missed: {d_st0} vs {d_st1}"
        # All 6 mixed deps combinations (2 orders x {absent, null, []} detail with changed column dep) must be distinct.
        rule_row = next(r for r in snap["nodes"] if r[2] == "UsrOrder_BasePageBusinessRule")
        ref_rule = json.loads(rule_row[-1])
        t_dep = next(d for d in ref_rule["deps"] if d.get("via") == "target")
        c_dep = next(d for d in ref_rule["deps"] if d.get("via") != "target")
        c_note = {**c_dep, "detail": ["UsrNote"]}
        t_abs = {k: v for k, v in t_dep.items() if k != "detail"}
        mixed_sets = {
            frozenset(_diff_values("", "nodes", "UsrBase/UsrOrder_BasePageBusinessRule", {**ref_rule, "deps": ordered}, ref_rule))
            for t_rep in (t_abs, {**t_abs, "detail": None}, {**t_abs, "detail": []})
            for ordered in ([t_rep, c_note], [c_note, t_rep])
        }
        assert len(mixed_sets) == 6, f"expected 6 distinct fact sets for mixed deps, got {len(mixed_sets)}"

        # 4. Review #10: edit_text same operands cease to be possible after application.
        edit_ws = root / "edit_once"
        shutil.copytree(template, edit_ws)
        first_edit = ("edit_text", G.OP_BY_NAME["edit_text"].choices(edit_ws)[0])
        assert G.step_possible(edit_ws, first_edit)
        G.apply_step(edit_ws, first_edit, template)
        assert not G.step_possible(edit_ws, first_edit), "edit_text remained possible with identical operands"

        # 5. Running a scenario through a door that skips refresh produces at least one finding.
        with reach.RefWorker() as worker:
            ctx = SkipRefreshContext("server", "canary", template, template_indexed, worker, root)
            s01_add_object_named_by_csharp(ctx)
            assert ctx.findings, "judge reported no findings when refresh was skipped"
    print("ok test_judge_can_fail_and_copy_keeps_times")


def test_index_oracle(seeds: tuple[int, ...] = DEFAULT_SEEDS, steps: int = DEFAULT_STEPS, *, generated_only: bool = False) -> None:
    started = time.perf_counter()
    lines: list[str] = []
    gen_expected, gen_causes, replays = _expand_generated_known()
    declared_targets = {
        (seq, mode, tbl, fact)
        for mode, by_seq in replays.items()
        for seq, facts in by_seq.items()
        for tbl, fact in facts
    }
    named_causes: Counter[str] = Counter()
    named_expected: Counter[tuple[str, str, str, str]] = Counter()
    if not generated_only:
        named_expected, named_causes = _expand_known()

    with tempfile.TemporaryDirectory(prefix="crt-ep-oracle-") as td:
        root = Path(td)
        template, template_indexed = _prepare_templates(root)
        with reach.RefWorker() as worker:
            actual, seen, plans, replay_missing, replay_unlisted, replay_visited = _run_suite(
                seeds, steps, template, template_indexed, worker, root,
                run_named=not generated_only,
                replays=replays,
                allowed_generated=gen_expected,
            )

            if seeds == DEFAULT_SEEDS and steps == DEFAULT_STEPS:
                got_digest = G.plans_digest(plans)
                if got_digest != EXPECTED_PLANS_DIGEST:
                    lines.append(f"generated plans digest changed: got={got_digest} expected={EXPECTED_PLANS_DIGEST}")

            if replay_visited != declared_targets:
                unvisited = sorted(declared_targets - replay_visited)
                extra_vis = sorted(replay_visited - declared_targets)
                lines.append(f"replay visit coverage mismatch: unvisited={len(unvisited)} extra={len(extra_vis)}")
                for seq, proc, tbl, fact in unvisited[:10]:
                    lines.append(f"  ! unvisited [{proc}] seq={seq!r} {tbl}: {fact}")

            named_count = sum(actual.values())
            if not generated_only:
                unexpected = actual - named_expected
                resolved = named_expected - actual
                if unexpected:
                    lines.append(f"unexpected named differences ({sum(unexpected.values())}):")
                    for (sc, proc, table, fact), count in sorted(unexpected.items()):
                        lines.append(f"  + {sc} [{proc}] {table}: {fact}" + (f" (x{count})" if count > 1 else ""))
                if resolved:
                    lines.append(f"known named entries that no longer appear ({sum(resolved.values())}):")
                    for (sc, proc, table, fact), count in sorted(resolved.items()):
                        lines.append(f"  - {sc} [{proc}] {table}: {fact}" + (f" (x{count})" if count > 1 else ""))

            gen_unexpected = {k: ps for k, ps in seen.items() if k not in gen_expected}
            if gen_unexpected:
                ordered = sorted(
                    gen_unexpected.items(),
                    key=lambda kv: (min(len(p) for p in kv[1]), kv[0][0] != "server", kv[0]),
                )
                to_shrink = dict(ordered[:20])
                shrunk = _shrink_findings(to_shrink, template, template_indexed, worker, root)
                lines.append(f"unexpected generated differences ({len(gen_unexpected)}):")
                for (proc, tbl, fact), seq in sorted(shrunk.items(), key=lambda kv: (len(kv[1]), kv[0])):
                    lines.append(f"  + [{proc}] len={len(seq)} seq={seq!r} {tbl}: {fact}")
                if len(gen_unexpected) > len(to_shrink):
                    lines.append(f"  ... and {len(gen_unexpected) - len(to_shrink)} more unexpected facts (run --dump to shrink all)")

            if replay_missing:
                lines.append(f"stored generated entries that no longer reproduce ({len(replay_missing)}):")
                for seq, proc, tbl, fact in sorted(replay_missing):
                    lines.append(f"  - [{proc}] seq={seq!r} {tbl}: {fact}")

            if replay_unlisted:
                lines.append(f"unlisted differences during stored replays ({len(replay_unlisted)}):")
                for (proc, tbl, fact), prefixes in sorted(replay_unlisted.items()):
                    lines.append(f"  + [{proc}] seq={prefixes[0]!r} {tbl}: {fact}")

    elapsed = time.perf_counter() - started
    assert not lines, "\n".join(lines)
    all_causes = named_causes + gen_causes
    summary = ", ".join(f"{cause}={n}" for cause, n in sorted(all_causes.items()))
    if generated_only:
        print(f"ok test_index_oracle_generated ({len(seeds)} seeds x {steps} steps, {len(gen_expected)} known generated facts, {elapsed:.1f}s)")
    else:
        print(f"ok test_index_oracle ({len(SCENARIOS)} scenarios x 2 + {len(seeds)} seeds x {steps} steps, {named_count} named + {len(gen_expected)} generated facts, {elapsed:.1f}s)")
    print(f"  causes: {summary}")


def _parse_seeds(raw: str) -> tuple[int, ...]:
    if "," in raw:
        return tuple(dict.fromkeys(int(part.strip()) for part in raw.split(",") if part.strip()))
    return tuple(range(int(raw)))


def _close_shrunk(
    shrunk: dict[tuple[str, str, str], tuple],
    *,
    replay_fn,
    shrink_fn,
) -> dict[tuple[str, str, str], tuple]:
    """Fixed-point replay closure with strict failure on non-reproducing witnesses and strict termination guard."""
    out = dict(shrunk)
    closure_round = 0
    while True:
        closure_round += 1
        replays: dict[str, dict[tuple, list[tuple[str, str]]]] = {"server": {}, "cli": {}}
        for (mode, tbl, fact), seq in out.items():
            replays[mode].setdefault(seq, []).append((tbl, fact))
        missing, unlisted, _visited = replay_fn(replays, set(out.keys()), closure_round)
        if missing:
            sample = "\n".join(f"  - [{p}] seq={s!r} {t}: {f}" for s, p, t, f in sorted(missing)[:10])
            raise RuntimeError(f"dump closure round {closure_round}: {len(missing)} witness(es) failed to reproduce:\n{sample}")
        if not unlisted:
            return out
        extra_shrunk = shrink_fn(unlisted, closure_round)
        progressed = False
        for key, cand_seq in extra_shrunk.items():
            prev_seq = out.get(key)
            if prev_seq is None or (len(cand_seq), cand_seq) < (len(prev_seq), prev_seq):
                out[key] = cand_seq
                progressed = True
        if not progressed:
            sample = "\n".join(f"  + [{p}] {t}: {f}" for p, t, f in sorted(unlisted)[:10])
            raise RuntimeError(f"dump closure round {closure_round} did not converge (no new or shorter witness):\n{sample}")


def _dump_known(seeds: tuple[int, ...], steps: int, *, generated_only: bool) -> str:
    with tempfile.TemporaryDirectory(prefix="crt-ep-dump-") as td:
        root = Path(td)
        template, template_indexed = _prepare_templates(root)
        with reach.RefWorker() as worker:
            actual, seen, _plans, _rm, _ru, _rv = _run_suite(
                seeds, steps, template, template_indexed, worker, root,
                run_named=not generated_only,
            )
            shrunk = _shrink_findings(seen, template, template_indexed, worker, root)

            def replay_all(replays: dict, allowed: set[tuple[str, str, str]], rnd: int):
                args = (replays, allowed, template, template_indexed, worker, root / f"close_{rnd}")
                with ThreadPoolExecutor(max_workers=8) as pool:
                    return _finish_replays(_start_cli_replays(pool, *args), *args)

            shrunk = _close_shrunk(
                shrunk,
                replay_fn=replay_all,
                shrink_fn=lambda targets, rnd: _shrink_findings(
                    targets, template, template_indexed, worker, root / f"close_sh_{rnd}",
                ),
            )
    return render_known_py(None if generated_only else actual, shrunk)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Index incremental-vs-rebuild oracle.")
    parser.add_argument("--seeds", default=str(len(DEFAULT_SEEDS)), help="number of seeds (0..N-1) or comma-separated seed list")
    parser.add_argument("--steps", type=int, default=DEFAULT_STEPS, help="steps per generated seed")
    parser.add_argument("--dump", action="store_true", help="print known.py with all findings shrunk and merged")
    parser.add_argument("--write", action="store_true", help="with --dump, overwrite known.py")
    parser.add_argument("--generated-only", action="store_true", help="skip Run 1 named scenarios")
    args = parser.parse_args(argv)
    seeds = _parse_seeds(args.seeds)

    if args.dump:
        rendered = _dump_known(seeds, args.steps, generated_only=args.generated_only)
        if args.write:
            (HERE / "known.py").write_bytes(rendered.encode("utf-8"))
        else:
            sys.stdout.buffer.write(rendered.encode("utf-8"))
        return 0

    test_shrinker_without_index()
    if not args.generated_only:
        test_judge_can_fail_and_copy_keeps_times()
    test_index_oracle(seeds, args.steps, generated_only=args.generated_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
