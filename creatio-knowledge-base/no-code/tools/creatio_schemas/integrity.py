"""Snapshot of an object, as lines, and the comparison of two snapshots: the proof that a layer merge changed nothing observable.

    snapshot(workspace, "Account", env)    the disk lines (effective columns over the layers) and the site lines
    compare(before, after)                 `+ - ~` lines through describe/diff.py::diff_lines; empty = nothing changed

Site lines, each from one statement the env README lists:

    table <T> column <col> <type>[(len)] [null]      information_schema.columns
    rows <count>                                     select count(*)
    checksum <col> <md5>                             md5(string_agg(coalesce("<col>"::text, ''), '|' order by "Id")), 50 columns a statement
    copy <package> extendParent=<bool>               schema_layers, in the order the platform applies them

PostgreSQL only, like `layers`. A checksum reads the whole table: on a big table name the columns (`columns=`).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
from collections import deque
from collections.abc import Iterator
from pathlib import Path

from .describe.diff import diff_lines
from .describe.layers import schema_layers
from .records import ident

CHUNK = 50  # checksums per statement
COLUMNS_SQL = ('select column_name::text as "column", data_type::text as "type", character_maximum_length::text as "length", is_nullable::text as "nullable" '
               "from information_schema.columns where table_schema = current_schema() and table_name = '{table}' order by 1")


def compare(before: list[str], after: list[str], ignore_layers: bool = False) -> list[str]:
    """`+ - ~` lines; `ignore_layers` leaves out the lines a merge changes by design (`layers:`, `siblings`, `copy`, `layer ...`)."""
    if ignore_layers:
        from .page.fold import LAYER_LINES
        before, after = ([l for l in side if not l.startswith(LAYER_LINES)] for side in (before, after))
    return diff_lines(before, after)


def table_lines(env, table: str) -> list[str]:
    """`table <T> column <col> <type>[(len)] [null]` per column of the table; no lines when the table does not exist."""
    rows = env.sql(COLUMNS_SQL.format(table=ident(table)))
    return [f"table {table} column {r['column']} {r['type']}" + (f"({r['length']})" if r.get("length") not in (None, "") else "")
            + (" null" if str(r["nullable"]).upper() == "YES" else "") for r in rows]


def checksum_lines(env, table: str, columns: list[str]) -> list[str]:
    """`checksum <col> <md5>` per column: one md5 over the column's values ordered by Id (`-` for an empty table)."""
    out = []
    for i in range(0, len(columns), CHUNK):
        chunk = [ident(c) for c in columns[i:i + CHUNK]]
        picks = ", ".join(f'md5(string_agg(coalesce("{c}"::text, \'\'), \'|\' order by "Id")) as "c{n}"' for n, c in enumerate(chunk))
        row = (env.sql(f'select {picks} from "{ident(table)}"') or [{}])[0]
        out += [f"checksum {c} {row.get(f'c{n}') or '-'}" for n, c in enumerate(chunk)]
    return out


def site_lines(env, schema: str, columns: list[str] | None = None, custom_layer: str | None = None) -> list[str]:
    """The lines of an object on a site: its table, its row count, the checksums of `columns` (default: every column but Id), its copies."""
    table = table_lines(env, schema)
    if not table:
        raise KeyError(f"no table {schema} on the site (information_schema.columns is empty): not an object, or not installed")
    names = [l.split()[3] for l in table]
    count = env.sql(f'select count(*) as "n" from "{ident(schema)}"')[0]["n"]
    layers = schema_layers(env, schema, custom_layer=custom_layer) if custom_layer else schema_layers(env, schema)
    wanted = [c for c in (columns or names) if c != "Id"]
    missing = [c for c in wanted if c not in names]
    if missing:
        raise KeyError(f"{schema} has no table column {', '.join(missing)} on the site")
    return (table + [f"rows {count}"] + checksum_lines(env, schema, wanted)
            + [f"copy {l['package']} extendParent={str(l['extendParent']).lower()}" for l in layers["layers"]])


def is_page(workspace, schema: str) -> bool:
    """True when the workspace's copies of `schema` are client unit schemas (a Freedom or a Classic page), not an object."""
    from .describe.merge import layers_in_order
    from .page.fold import CLIENT
    return bool(workspace) and any(x.folder is not None for x in layers_in_order(workspace, schema, None, CLIENT))


def snapshot(workspace, schema: str, env=None, columns: list[str] | None = None, custom_layer: str | None = None,
             page_file: str | None = None) -> list[str]:
    """Disk lines of `workspace` (over `layers_in_order`, the site's order when `env` is given) followed by the site lines of `env`; either part is left out when not asked for.
    A page (S24-T05): its folded elements, handlers / methods and keyed sections on disk; on the site its `copy` lines and, with
    `page_file` (the file the UI test utility's `analyse` wrote from the live page), one `page <code> <type> <label>` line per element."""
    from .page import fold
    lines: list[str] = []
    page = is_page(workspace, schema) or (page_file is not None and not workspace)
    if workspace:
        lines += fold.disk_lines(workspace, schema, env) if page else disk_lines(workspace, schema, env)
    if env is not None:
        if page:
            layers = schema_layers(env, schema, custom_layer=custom_layer) if custom_layer else schema_layers(env, schema)
            lines += [f"copy {l['package']} extendParent={str(l['extendParent']).lower()}" for l in layers["layers"]]
        else:
            lines += site_lines(env, schema, columns, custom_layer)
    if page_file:
        lines += fold.page_file_lines(page_file)
    return lines


def disk_lines(workspace, schema: str, env=None) -> list[str]:
    """The effective object over every layer of the workspace, in `layers_in_order` (the site's order with `env`):

        layers: <pkg> > <pkg> ...            the layers with a folder on disk (`siblings ordered by name` when two have no dependency)
        column <Name> <uid> <type> [lookup <Object>] [required] [default <v>]
        index <Name> on <col>, <col> [unique]

    The first layer's parent (its own copy's effective schema, or the fetched base, `objects.py base`) takes the diff of each
    layer in turn (`SchemaDiff.apply`, the same as `EntitySchema.effective` for one layer). A vendor base that is not on
    disk and not fetched stops the snapshot: it would describe the layers' additions only."""
    from .describe.merge import layers_in_order
    from .entity.catalog import column_flags
    from .entity.schema import EntitySchema
    from .files import ALL_DATA_VALUE_TYPES

    on_disk = [x for x in layers_in_order(workspace, schema, env, "EntitySchemaManager") if x.folder is not None]
    if not on_disk:
        raise KeyError(f"no object layer {schema} in the workspace {workspace}")
    entities = [EntitySchema(x.folder.parent.parent, schema) for x in on_disk]
    current = None
    for entity in entities:
        if entity.full or not entity.replacing:
            current = entity.effective
        else:
            if current is None:
                current = entity.parent
                if current is None:
                    raise RuntimeError(f"the base of {schema} is not known here: objects.py base {entity.dir.parent.parent} {schema} --env <env>")
            current = entity.delta.apply(current)
    lines = ["layers: " + " > ".join(x.package for x in on_disk)]
    if any(x.siblings for x in on_disk):
        lines.append("siblings ordered by name: " + ", ".join(x.package for x in on_disk if x.siblings))
    for c in current.get("D2", []):
        flags = column_flags(c)
        default = c["E12"].get("FB2", c["E12"]) if isinstance(c.get("E12"), dict) else None
        lines.append(f"column {c['A2']} {c['UId']} {ALL_DATA_VALUE_TYPES.get(c.get('S2'), c.get('S2'))}"
                     + (f" lookup {entities[0].ref_name(c['S4'])}" if c.get("S4") else "") + (" required" if "required" in flags else "")
                     + (f" default {default}" if default is not None else ""))
    columns = {c["UId"]: c["A2"] for c in current.get("D2", [])}
    lines += [f"index {i['A2']} on {', '.join(columns.get(k.get('G1'), k.get('G1')) for k in i.get('F4', []))}" + (" unique" if i.get("F1") else "")
              for i in current.get("D6", [])]
    return lines


# --------------------------------------------------------------------------- #
# Merge safety checks (S77-T04): interrupted tree, candidate graph, full state
# --------------------------------------------------------------------------- #

_RESOURCE_SUFFIX = {
    "EntitySchemaManager": "Entity",
    "ClientUnitSchemaManager": "ClientUnit",
    "AddonSchemaManager": "Addon",
    "ProcessSchemaManager": "Process",
    "DcmSchemaManager": "Dcm",
    "ProcessUserTaskSchemaManager": "UserTask",
    "SourceCodeSchemaManager": "SourceCode",
}
_OWNERSHIP_STRIP = ("A3", "A4", "A5")
_D2_PATH_RE = re.compile(r'^MetaData\.Schema\.D2\.\["([^"]+)"\](?:\.(\w+))?$')
_TOP_SCALAR_RE = re.compile(r"^MetaData\.Schema\.(\w+)$")
_RULE_SEG_RE = re.compile(
    r'^MetaData\.Schema\.AD4\.BRS1\.\["([^"]+)"\]'
    r'(?:\.BR1\.\["([^"]+)"\](?:\.BRC2\.\["([^"]+)"\])?)?'
)
_CLASSIC_KEYED = ("attributes", "messages", "details", "mixins", "modules", "rules", "businessRules")
BOILERPLATE_RESOURCE_KEYS = {"EventsProcessSchema.Caption"}
IN_PROGRESS_MARKER = ".creatio-merge-in-progress"
FREEDOM_MEMBER_MARKERS = {
    "viewConfigDiff": "SCHEMA_VIEW_CONFIG_DIFF",
    "viewModelConfigDiff": "SCHEMA_VIEW_MODEL_CONFIG_DIFF",
    "viewModelConfig": "SCHEMA_VIEW_MODEL_CONFIG",
    "modelConfigDiff": "SCHEMA_MODEL_CONFIG_DIFF",
    "modelConfig": "SCHEMA_MODEL_CONFIG",
    "handlers": "SCHEMA_HANDLERS",
    "converters": "SCHEMA_CONVERTERS",
    "validators": "SCHEMA_VALIDATORS",
}


class _UnreadableState(Exception):
    """Raised internally when a schema file cannot be parsed during merge verification."""


def marker_path(workspace: Path | str) -> Path:
    root = Path(workspace)
    return (root.parent if root.name == "packages" else root) / IN_PROGRESS_MARKER


def check_in_progress(workspace: Path | str) -> str | None:
    """Refuse any merge or split when an earlier --apply did not finish cleanly (B1)."""
    path = marker_path(workspace)
    if not path.is_file():
        return None
    try:
        info = "; ".join(ln.strip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip())
    except OSError:
        info = "unreadable marker"
    return f"interrupted merge in progress ({path.name}: {info}) - go back in git, then delete {path.name}"


def write_marker(workspace: Path | str, command: str, packages: list[str] | set[str]) -> Path:
    path = marker_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"command: {command}\npackages: {', '.join(sorted(packages))}\n", encoding="utf-8")
    return path


def clear_marker(path: Path) -> None:
    path.unlink(missing_ok=True)


def unmarked_freedom_sections(body: str) -> list[tuple[str, str]]:
    """Return `(member_name, marker_name)` for any populated Freedom section written without its markers (Finding 9)."""
    from .classicui.schema import ClassicSchema

    try:
        cs = ClassicSchema.from_text(body, "_")
    except Exception:
        return []
    if cs._return_at is None:
        return []
    found: list[tuple[str, str]] = []
    for key, (va, vb) in cs.sections.items():
        marker = FREEDOM_MEMBER_MARKERS.get(key)
        if not marker:
            continue
        if body.count(f"/**{marker}*/") != 2 and body[va:vb].strip() not in ("[]", "{}"):
            found.append((key, marker))
    return found


def _read_desc(path: Path) -> dict:
    from .files import read_text
    return json.loads(read_text(path)[0].lstrip("\ufeff"))["Descriptor"]


def _js_digest(src: str) -> str:
    norm = "\n".join(line.strip() for line in src.replace("\r\n", "\n").splitlines() if line.strip())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def sync_package_writes(staged: Path, dest: Path) -> None:
    """Phase 1 of publication: add and update files from `staged` into `dest`, deleting nothing yet (B1)."""
    dest.mkdir(parents=True, exist_ok=True)
    for entry in sorted(staged.iterdir()):
        target = dest / entry.name
        if entry.is_dir():
            if target.is_file():
                target.unlink()
            sync_package_writes(entry, target)
        else:
            if target.is_dir():
                shutil.rmtree(target)
            raw = entry.read_bytes()
            if not target.is_file() or target.read_bytes() != raw:
                target.write_bytes(raw)


def sync_package_deletes(staged: Path, dest: Path) -> None:
    """Phase 2 of publication: remove entries in `dest` absent from `staged` (B1)."""
    if not dest.is_dir():
        return
    staged_entries = {p.name for p in staged.iterdir()} if staged.is_dir() else set()
    for entry in sorted(dest.iterdir()):
        if entry.name not in staged_entries:
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
        elif entry.is_dir():
            sync_package_deletes(staged / entry.name, entry)


def sync_package_dir(staged: Path, dest: Path) -> None:
    """Replace `dest`'s contents with `staged`'s contents byte for byte, safe across volumes."""
    sync_package_writes(staged, dest)
    sync_package_deletes(staged, dest)


def _schema_refs(schema_name: str, manager: str, schema_dir: Path) -> list[tuple[str, str | None, str | None, str]]:
    """(label, target_uid_lower, target_name_lower, target_manager) referenced by one schema folder."""
    from .files import read_text
    from .workspace import parse_diff

    refs: list[tuple[str, str | None, str | None, str]] = []
    desc_path = schema_dir / "descriptor.json"
    if desc_path.is_file():
        try:
            d = _read_desc(desc_path)
        except (OSError, ValueError, KeyError):
            d = {}
        parent = d.get("Parent") or {}
        if parent.get("UId"):
            refs.append((parent.get("Name") or parent["UId"], str(parent["UId"]).lower(), None, manager))
    if manager == "EntitySchemaManager" and (schema_dir / "metadata.json").is_file():
        text = read_text(schema_dir / "metadata.json")[0].lstrip("\ufeff")
        if text.lstrip().startswith("{"):
            try:
                cols = json.loads(text).get("MetaData", {}).get("Schema", {}).get("D2") or []
            except ValueError:
                cols = []
            for col in cols:
                if isinstance(col, dict) and col.get("S4"):
                    refs.append((col.get("A2") or col["S4"], str(col["S4"]).lower(), None, "EntitySchemaManager"))
        else:
            for op, path, val in parse_diff(text):
                if op == "+" and path == "MetaData.Schema.D2" and val.lstrip().startswith("{"):
                    try:
                        col = json.loads(val)
                    except ValueError:
                        continue
                    if isinstance(col, dict) and col.get("S4"):
                        refs.append((col.get("A2") or col["S4"], str(col["S4"]).lower(), None, "EntitySchemaManager"))
                elif op in ("=", "+") and path.endswith(".S4") and path.startswith("MetaData.Schema.D2."):
                    try:
                        uid = json.loads(val)
                    except ValueError:
                        continue
                    if isinstance(uid, str) and uid:
                        refs.append((path, uid.lower(), None, "EntitySchemaManager"))
    elif manager == "ClientUnitSchemaManager" and (schema_dir / f"{schema_name}.js").is_file():
        body = read_text(schema_dir / f"{schema_name}.js")[0]
        from .page.fold import _parse_freedom_body, is_freedom
        if is_freedom(schema_dir, schema_name):
            try:
                _, _, sources = _parse_freedom_body(body)
            except Exception:
                sources = {}
            for ds in sources.values():
                ename = ((ds.get("config") or {}).get("entitySchemaName") or "") if isinstance(ds, dict) else ""
                if ename:
                    refs.append((ename, None, ename.lower(), "EntitySchemaManager"))
            m = re.search(r"/\*\*SCHEMA_DEPS\*/(.*?)/\*\*SCHEMA_DEPS\*/", body, re.S)
            if m:
                from .describe.merge import js_string_list
                try:
                    for mod in js_string_list(m.group(1)):
                        if not mod.startswith("@"):
                            refs.append((mod, None, mod.lower(), "ClientUnitSchemaManager"))
                except ValueError:
                    pass
        else:
            from .classicui.schema import ClassicSchema
            try:
                cs = ClassicSchema.from_text(body, schema_name)
                if cs.entity:
                    refs.append((cs.entity, None, cs.entity.lower(), "EntitySchemaManager"))
                for mod in cs.dependencies:
                    refs.append((mod, None, mod.lower(), "ClientUnitSchemaManager"))
            except Exception:
                pass
    elif manager == "AddonSchemaManager" and (schema_dir / "properties.json").is_file():
        try:
            props = json.loads(read_text(schema_dir / "properties.json")[0]).get("Properties") or {}
        except (OSError, ValueError):
            props = {}
        tuid, tmgr = props.get("TargetSchemaUId"), props.get("TargetSchemaManagerName") or ""
        if tuid:
            refs.append((str(tuid), str(tuid).lower(), None, tmgr))
    return refs


def check_candidate_graph(
    folders: dict[str, Path],
    *,
    added_deps: dict[str, set[str]] | None = None,
    redirected_deps: dict[str, tuple[str, str]] | None = None,
    extra_pkgs: set[str] | None = None,
    moved_items: list[tuple[str, str, Path, str]] | None = None,
    moved_owners: dict[str, str] | None = None,
    data_moves: list[tuple[str, Path, str]] | None = None,
) -> tuple[list[str], list[str]]:
    """Validate the candidate package graph for cycles and stranded references (M7, M8, B4).
    Returns `(stops, notes)`: new cycles and missing references stop; pre-existing cycles are noted."""
    cand_direct: dict[str, set[str]] = {}
    for pkg, folder in folders.items():
        try:
            deps = {e["Name"] for e in _read_desc(folder / "descriptor.json").get("DependsOn") or []}
        except (OSError, ValueError, KeyError):
            deps = set()
        cand_direct[pkg] = deps
    old_direct = {pkg: set(deps) for pkg, deps in cand_direct.items()}
    old_edges = {(u, v) for u, vs in cand_direct.items() for v in vs}
    extra_set = set(extra_pkgs or ())
    for pkg in extra_set:
        cand_direct.setdefault(pkg, set())

    new_edges: set[tuple[str, str]] = set()
    for pkg, (old_dep, new_dep) in (redirected_deps or {}).items():
        deps = cand_direct.setdefault(pkg, set())
        if old_dep in deps:
            deps.discard(old_dep)
            deps.add(new_dep)
            new_edges.add((pkg, new_dep))
    for pkg, deps in (added_deps or {}).items():
        have = cand_direct.setdefault(pkg, set())
        for dep in deps:
            if dep not in have:
                have.add(dep)
                new_edges.add((pkg, dep))

    def _find_path(start: str, target: str) -> list[str] | None:
        q = deque([[start]])
        seen = {start}
        while q:
            path = q.popleft()
            cur = path[-1]
            for nxt in sorted(cand_direct.get(cur, ())):
                if nxt == target:
                    return path + [nxt]
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(path + [nxt])
        return None

    stops: list[str] = []
    notes: list[str] = []
    seen_cycles: set[frozenset[tuple[str, str]]] = set()
    all_edges = sorted({(u, v) for u, vs in cand_direct.items() for v in vs})
    for u, v in all_edges:
        if u == v:
            cycle = [u, v]
        else:
            back = _find_path(v, u)
            if back is None:
                continue
            cycle = [u] + back
        edge_set = frozenset(zip(cycle, cycle[1:]))
        if edge_set in seen_cycles:
            continue
        seen_cycles.add(edge_set)
        is_new = bool(edge_set & new_edges) or any(e not in old_edges for e in edge_set) or bool(set(cycle) & extra_set)
        if is_new:
            stops.append(f"cycle: {' -> '.join(cycle)}")
        else:
            notes.append(f"note    cycle   pre-existing dependency cycle: {' -> '.join(cycle)}")

    cand_reach: dict[str, set[str]] = {}
    for pkg in cand_direct:
        seen: set[str] = set()
        todo = list(cand_direct[pkg])
        while todo:
            cur = todo.pop()
            if cur not in seen:
                seen.add(cur)
                todo.extend(cand_direct.get(cur, ()))
        cand_reach[pkg] = seen

    if not moved_items and not data_moves:
        return stops, notes

    old_reach: dict[str, set[str]] = {}
    for pkg in old_direct:
        seen: set[str] = set()
        todo = list(old_direct[pkg])
        while todo:
            cur = todo.pop()
            if cur not in seen:
                seen.add(cur)
                todo.extend(old_direct.get(cur, ()))
        old_reach[pkg] = seen

    owner_by_uid: dict[str, tuple[str, str]] = {}
    owner_by_name: dict[tuple[str, str], tuple[str, str]] = {}
    for pkg, folder in sorted(folders.items()):
        for dpath in sorted((folder / "Schemas").glob("*/descriptor.json")) if (folder / "Schemas").is_dir() else []:
            try:
                d = _read_desc(dpath)
            except (OSError, ValueError, KeyError):
                continue
            if not d.get("ExtendParent"):
                uid = str(d.get("UId") or "").lower()
                name = str(d.get("Name") or dpath.parent.name).lower()
                mgr = str(d.get("ManagerName") or "")
                final_pkg = (moved_owners or {}).get(uid, pkg)
                tid = uid or f"{name}:{mgr}"
                if uid:
                    owner_by_uid[uid] = (final_pkg, tid)
                owner_by_name[(name, mgr)] = (final_pkg, tid)

    def _resolve_target(ref_uid: str | None, ref_name: str | None, ref_mgr: str) -> tuple[str, str] | None:
        return owner_by_uid.get(ref_uid) if ref_uid else owner_by_name.get((ref_name or "", ref_mgr))

    def _check_ref(item_name: str, label: str, ref_uid: str | None, ref_name: str | None, ref_mgr: str,
                   dest_pkg: str, preexisting_targets: set[tuple[str, str]]) -> None:
        target = _resolve_target(ref_uid, ref_name, ref_mgr)
        if target is None:
            return
        owner, _ = target
        if owner == dest_pkg or owner in cand_reach.get(dest_pkg, set()):
            return
        if dest_pkg in cand_reach.get(owner, set()):
            back = _find_path(owner, dest_pkg) or [owner, dest_pkg]
            msg = f"{item_name} -> {label} (in {owner}): {dest_pkg} cannot depend on {owner} (cycle: {dest_pkg} -> {' -> '.join(back)})"
        else:
            msg = f"{item_name} -> {label} (in {owner}): {dest_pkg} lacks dependency on {owner}"
        if target in preexisting_targets and owner not in old_reach.get(dest_pkg, set()):
            note = f"note    depends pre-existing missing dependency: {msg}"
            if note not in notes:
                notes.append(note)
        elif msg not in stops:
            stops.append(msg)

    for schema_name, manager, schema_dir, dest_pkg in moved_items or ():
        preexisting: set[tuple[str, str]] = set()
        if dest_pkg in folders:
            dest_sdir = folders[dest_pkg] / "Schemas" / schema_name
            if dest_sdir.is_dir():
                for _, ru, rn, rm in _schema_refs(schema_name, manager, dest_sdir):
                    t = _resolve_target(ru, rn, rm)
                    if t is not None:
                        preexisting.add(t)
        for label, ref_uid, ref_name, ref_mgr in _schema_refs(schema_name, manager, schema_dir):
            _check_ref(schema_name, label, ref_uid, ref_name, ref_mgr, dest_pkg, preexisting)

    for bname, bdir, dest_pkg in data_moves or ():
        dpath = bdir / "descriptor.json"
        if not dpath.is_file():
            continue
        try:
            d = _read_desc(dpath)
        except (OSError, ValueError, KeyError):
            continue
        preexisting = set()
        if dest_pkg in folders:
            dest_dpath = folders[dest_pkg] / "Data" / bname / "descriptor.json"
            if dest_dpath.is_file():
                try:
                    ds = (_read_desc(dest_dpath).get("Schema") or {}).get("UId")
                    if ds and (t := _resolve_target(str(ds).lower(), None, "EntitySchemaManager")):
                        preexisting.add(t)
                except (OSError, ValueError, KeyError):
                    pass
        schema = d.get("Schema") or {}
        if schema.get("UId"):
            _check_ref(f"Data/{bname}", schema.get("Name") or schema["UId"], str(schema["UId"]).lower(), None, "EntitySchemaManager", dest_pkg, preexisting)

    return stops, notes


def _graph_of(folders: dict[str, Path]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    direct: dict[str, set[str]] = {}
    for name, pkg in folders.items():
        try:
            d = _read_desc(pkg / "descriptor.json")
            direct[name] = {x["Name"] for x in d.get("DependsOn") or []}
        except (OSError, ValueError, KeyError):
            direct[name] = set()
    reach: dict[str, set[str]] = {}
    for name in direct:
        seen, todo = set(), list(direct[name])
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                todo += direct.get(x, ())
        reach[name] = seen
    return direct, reach


def _order_for(folders: dict[str, Path], direct: dict[str, set[str]], schema: str, manager: str,
               allowed: set[str] | None = None, site_rank: dict[str, int] | None = None) -> list[tuple[str, Path, bool]]:
    """[(package, schema_dir, replacing)] in platform apply order."""
    from .describe.merge import _depth

    items: list[tuple[str, Path, bool]] = []
    for pkg, folder in sorted(folders.items()):
        if allowed is not None and pkg not in allowed:
            continue
        dpath = folder / "Schemas" / schema / "descriptor.json"
        if not dpath.is_file():
            continue
        try:
            d = _read_desc(dpath)
        except (OSError, ValueError, KeyError):
            continue
        if manager and d.get("ManagerName") != manager:
            continue
        items.append((pkg, dpath.parent, bool(d.get("ExtendParent"))))
    depth = _depth(direct)
    own = sorted((x for x in items if not x[2]), key=lambda x: x[0])
    if site_rank:
        rep_site = sorted((x for x in items if x[2] and x[0] in site_rank), key=lambda x: (site_rank[x[0]], x[0]))
        rep_local = sorted((x for x in items if x[2] and x[0] not in site_rank), key=lambda x: (depth(x[0]), x[0]))
        return own + rep_site + rep_local
    rep = sorted((x for x in items if x[2]), key=lambda x: (depth(x[0]), x[0]))
    return own + rep


def _resource_state(layers: list[tuple[str, Path, bool]], schema: str, suffix: str) -> dict[str, str]:
    from .resources import Resources

    out: dict[str, str] = {}
    for _, sdir, _ in layers:
        rdir = sdir.parent.parent / "Resources" / f"{schema}.{suffix}"
        if not rdir.is_dir():
            continue
        r = Resources(rdir)
        for culture, items in sorted(r.cultures.items()):
            for key, value in sorted(items.items()):
                if key in BOILERPLATE_RESOURCE_KEYS:
                    continue
                out[f"resource {culture} {key}"] = "" if value is None else str(value)
    return out


def _object_base(all_layers: list[tuple[str, Path, bool]], before_folders: dict[str, Path],
                 schema: str, bases_root: Path | None) -> dict:
    """Resolve the shared base for an object's layers, else build a deterministic synthetic base."""
    from .entity.catalog import PARENT_NAMES, stock_parent
    from .entity.schema import EntitySchema
    from .files import read_text
    from .workspace import parse_diff

    for pkg, sdir, replacing in all_layers:
        d = _read_desc(sdir / "descriptor.json")
        puid = ((d.get("Parent") or {}).get("UId") or "").lower()
        pname = (d.get("Parent") or {}).get("Name")
        if puid in PARENT_NAMES:
            sp = stock_parent(puid)
            if sp is not None:
                return copy.deepcopy(sp)
        if bases_root is not None and pname:
            bfile = bases_root / ".creatio-bases" / pkg / f"{pname}.json"
            if bfile.is_file():
                try:
                    return copy.deepcopy(json.loads(read_text(bfile)[0])["schema"])
                except (OSError, ValueError, KeyError):
                    pass
        if puid:
            for opkg, ofolder in sorted(before_folders.items()):
                od = ofolder / "Schemas" / (pname or schema) / "descriptor.json"
                if od.is_file():
                    try:
                        od_data = _read_desc(od)
                    except (OSError, ValueError, KeyError):
                        continue
                    if not od_data.get("ExtendParent") and str(od_data.get("UId", "")).lower() == puid:
                        ent = EntitySchema(ofolder, od.parent.name)
                        if ent.effective is not None:
                            return copy.deepcopy(ent.effective)
        sp = stock_parent(puid)
        if sp is not None:
            return copy.deepcopy(sp)
        if not replacing:
            return {}

    # Synthetic base: every inherited column UId and touched property across both before & after layers.
    added_uids: set[str] = set()
    touched_cols: dict[str, set[str]] = {}
    touched_top: set[str] = set()
    for _, sdir, _ in all_layers:
        mpath = sdir / "metadata.json"
        if not mpath.is_file():
            continue
        text = read_text(mpath)[0].lstrip("\ufeff")
        if text.lstrip().startswith("{"):
            continue
        for op, path, val in parse_diff(text):
            if op == "+" and path == "MetaData.Schema.D2" and val.lstrip().startswith("{"):
                try:
                    col = json.loads(val)
                except ValueError:
                    continue
                if isinstance(col, dict) and col.get("UId"):
                    added_uids.add(str(col["UId"]).lower())
                continue
            m = _D2_PATH_RE.match(path)
            if m:
                uid, prop = m.group(1).lower(), m.group(2)
                props = touched_cols.setdefault(uid, set())
                if prop:
                    props.add(prop)
                continue
            tm = _TOP_SCALAR_RE.match(path)
            if tm and op == "-":
                touched_top.add(tm.group(1))
    cols = []
    for uid in sorted(touched_cols):
        if uid in added_uids:
            continue
        col = {"UId": uid, "A2": f"__BASE_{uid}__"}
        for prop in sorted(touched_cols[uid]):
            col[prop] = f"__BASE_{prop}__"
        cols.append(col)
    base: dict = {"D2": cols, "D6": [], "D20": {"FA4": "__BASE__"}}
    for k in sorted(touched_top):
        base.setdefault(k, "__BASE__")
    return base


def _items_in(node) -> Iterator[dict]:
    """Every item with a UId, at any depth."""
    if isinstance(node, dict):
        if node.get("UId"):
            yield node
        node = list(node.values())
    for child in node if isinstance(node, list) else ():
        yield from _items_in(child)


def _object_state(layers: list[tuple[str, Path, bool]], base: dict, schema: str) -> dict[str, str]:
    from .describe.merge import platform_drops
    from .diff import SchemaDiff, apply_op
    from .entity.catalog import OBJECT_FLAGS
    from .entity.schema import EntitySchema
    from .files import read_text

    if not layers:
        return {}
    current = copy.deepcopy(base)
    processes: set[str] = set()
    for idx, (_, sdir, replacing) in enumerate(layers):
        is_last = idx == len(layers) - 1
        ent = EntitySchema(sdir.parent.parent, schema)
        events = (ent.meta["MetaData"]["Schema"].get("EG1") or {}).get("UId") if ent.full else ent.delta.value("MetaData.Schema.EG1.UId")
        processes.add(str(events or "").lower())
        if ent.full:
            current = copy.deepcopy(ent.meta["MetaData"]["Schema"])
        elif not replacing:
            current = ent.delta.apply(current)
        else:
            for op, path, _, value in ent.delta.lines:
                if not is_last and platform_drops(op, path):
                    continue
                try:
                    apply_op(current, op, path, copy.deepcopy(value))
                except KeyError:
                    pass
    state = _resource_state(layers, schema, "Entity")
    for col in current.get("D2") or []:
        if not isinstance(col, dict) or not col.get("UId"):
            continue
        uid = str(col["UId"]).lower()
        name = str(col.get("A2") or uid)
        clean = {k: v for k, v in col.items() if k not in _OWNERSHIP_STRIP}
        state[f"column {name} ({uid})"] = json.dumps(clean, sort_keys=True, ensure_ascii=False)
    for idx_obj in current.get("D6") or []:
        if not isinstance(idx_obj, dict):
            continue
        clean_idx = {k: v for k, v in idx_obj.items() if k not in _OWNERSHIP_STRIP}
        if isinstance(clean_idx.get("F4"), list):
            clean_idx["F4"] = [{k: v for k, v in item.items() if k not in _OWNERSHIP_STRIP}
                               if isinstance(item, dict) else item for item in clean_idx["F4"]]
        iname = str(clean_idx.get("A2") or clean_idx.get("UId") or "")
        state[f"index {iname}"] = json.dumps(clean_idx, sort_keys=True, ensure_ascii=False)
    for item in _items_in(current.get("EG1")):
        if str(item.get("A3") or "").lower() in processes - {""}:  # of no copy here: the platform writes no code for it (MG-37)
            # shortcut: any copy counts, not only the one the element stands in, so a silent script that a fold wakes up is not said; T03 asks for the copy
            state[f"event process runs {item.get('A2') or item['UId']} ({item['UId']})"] = "yes"
    if "D4" in current:
        state["display-column"] = str(current["D4"])
    for flag_name, (key, _) in sorted(OBJECT_FLAGS.items()):
        if key in current:
            state[f"flag {flag_name}"] = json.dumps(current[key], sort_keys=True)
    return state


def _fold_config_ops(ops: list) -> dict:
    """Fold viewModelConfigDiff / modelConfigDiff ops (merge, insert, remove) into a canonical dict."""
    from .page.fold import _deep

    tree: dict = {}
    removed: set[str] = set()
    for op in ops:
        if not isinstance(op, dict):
            continue
        kind = op.get("operation")
        path = [str(p) for p in (op.get("path") or [])]
        if kind == "remove":
            props = op.get("properties")
            if props:
                for p in props:
                    full = path + [str(p)]
                    node = tree
                    for seg in full[:-1]:
                        node = node.get(seg) if isinstance(node, dict) else None
                    if isinstance(node, dict):
                        node.pop(full[-1], None)
                    removed.add(".".join(full))
            elif path:
                node = tree
                for seg in path[:-1]:
                    node = node.get(seg) if isinstance(node, dict) else None
                if isinstance(node, dict):
                    node.pop(path[-1], None)
                removed.add(".".join(path))
            continue
        values = op.get("values")
        if not isinstance(values, dict):
            continue
        node = tree
        for seg in path:
            if not isinstance(node.get(seg), dict):
                node[seg] = {}
            node = node[seg]
        _deep(node, values)
        for k in values:
            removed.discard(".".join(path + [str(k)]))
    out = {"tree": tree}
    if removed:
        out["removed"] = sorted(removed)
    return out


def _client_layer_readable(sdir: Path, schema: str, freedom_hint: bool) -> bool:
    """True when one client layer can be parsed cleanly without error (used to detect unreadable untouched base pages)."""
    from .files import read_text
    from .page.fold import is_freedom
    from .page.schema import PageSchema

    js_path = sdir / f"{schema}.js"
    if not js_path.is_file():
        return True
    try:
        body_text = read_text(js_path)[0]
    except OSError:
        return False
    if freedom_hint or is_freedom(sdir, schema):
        if unmarked_freedom_sections(body_text):
            return False
        try:
            PageSchema(sdir.parent.parent, schema)
        except (ValueError, KeyError, OSError):
            return False
    return True


def _strip_unreadable_base(
    lb: list[tuple[str, Path, bool]],
    la: list[tuple[str, Path, bool]],
    schema: str,
    folded_pkgs: set[str],
) -> tuple[list[tuple[str, Path, bool]], list[tuple[str, Path, bool]], bool]:
    """Drop any leading untouched layer below the folded layers that cannot be parsed, treating it as an unknown base."""
    from .page.fold import is_freedom

    prefix_len = 0
    while prefix_len < len(lb) and prefix_len < len(la) and lb[prefix_len][0] == la[prefix_len][0] and lb[prefix_len][0] not in folded_pkgs:
        prefix_len += 1
    if prefix_len == 0:
        return lb, la, False
    freedom_hint = any(is_freedom(sdir, schema) for _, sdir, _ in lb[prefix_len:])
    drop_to = -1
    for i in range(prefix_len):
        if not _client_layer_readable(lb[i][1], schema, freedom_hint):
            drop_to = i
    if drop_to >= 0:
        return lb[drop_to + 1:], la[drop_to + 1:], True
    return lb, la, False


def _client_state(layers: list[tuple[str, Path, bool]], schema: str, skip_body: bool = False,
                  *, force_unknown_base: bool = False) -> dict[str, str]:
    from .classicui.schema import ClassicSchema
    from .describe.merge import js_string_list
    from .files import read_text
    from .page.fold import fold_with_order, fold_method, is_freedom, top_members
    from .page.schema import PageSchema

    if not layers:
        return {}
    state = _resource_state(layers, schema, "ClientUnit")
    if skip_body:
        return state
    less_parts = [read_text(sdir / f"{schema}.less")[0].strip() for _, sdir, _ in layers if (sdir / f"{schema}.less").is_file()]
    if any(less_parts):
        state["less"] = _js_digest("\n".join(p for p in less_parts if p))

    freedom_any = any(is_freedom(sdir, schema) for _, sdir, _ in layers)
    if not freedom_any:
        for _, sdir, _ in layers:
            js_path = sdir / f"{schema}.js"
            if js_path.is_file():
                unmarked = unmarked_freedom_sections(read_text(js_path)[0])
                if any(m in ("viewConfigDiff", "viewModelConfigDiff", "viewModelConfig", "modelConfigDiff", "modelConfig") for m, _ in unmarked):
                    member, marker = unmarked[0]
                    raise _UnreadableState(f"{js_path}: {member} has no /**{marker}*/ markers")

    if freedom_any:
        pages = []
        for _, sdir, _ in layers:
            js_path = sdir / f"{schema}.js"
            if js_path.is_file():
                body_text = read_text(js_path)[0]
                unmarked = unmarked_freedom_sections(body_text)
                if unmarked:
                    member, marker = unmarked[0]
                    raise _UnreadableState(f"{js_path}: {member} has no /**{marker}*/ markers")
            try:
                pages.append(PageSchema(sdir.parent.parent, schema))
            except (ValueError, KeyError, OSError) as e:
                raise _UnreadableState(f"{js_path}: {type(e).__name__}: {e}") from None
        known_base = (not force_unknown_base) and (not layers[0][2])
        all_view = [op for p in pages for op in (p.sections["SCHEMA_VIEW_CONFIG_DIFF"].value if "SCHEMA_VIEW_CONFIG_DIFF" in p.sections else [])]
        folded, children = fold_with_order(all_view, known_base=known_base)
        for name, el in folded.items():
            if el.get("removed"):
                state[f"element {name}"] = "removed"
            else:
                item = {"parent": el["parent"], "property": el["property"], "index": el["index"], "values": el["values"]}
                if el.get("removed_props"):
                    item["removed_props"] = sorted(el["removed_props"])
                state[f"element {name}"] = json.dumps(item, sort_keys=True, ensure_ascii=False)
        for (parent, prop), kids in children.items():
            # Grid-positioned children (layoutConfig row+column) are placed by cell coordinates, not list index.
            ordered_kids = [
                k for k in kids
                if not (
                    isinstance((folded.get(k) or {}).get("values", {}).get("layoutConfig"), dict)
                    and isinstance(folded[k]["values"]["layoutConfig"].get("row"), int)
                    and isinstance(folded[k]["values"]["layoutConfig"].get("column"), int)
                )
            ]
            if ordered_kids:
                state[f"children {parent or ''}.{prop or ''}"] = ", ".join(ordered_kids)
        for sec, label in (("SCHEMA_VIEW_MODEL_CONFIG_DIFF", "viewModelConfig"), ("SCHEMA_MODEL_CONFIG_DIFF", "modelConfig")):
            ops = [op for p in pages for op in (p.sections[sec].value if sec in p.sections else [])]
            if ops:
                state[label] = json.dumps(_fold_config_ops(ops), sort_keys=True, ensure_ascii=False)
        for sec, label in (("SCHEMA_VIEW_MODEL_CONFIG", "viewModelConfigObj"), ("SCHEMA_MODEL_CONFIG", "modelConfigObj")):
            vals = [p.sections[sec].value for p in pages if sec in p.sections]
            if vals:
                state[label] = json.dumps(vals[-1], sort_keys=True, ensure_ascii=False)
        handlers = [(req, _js_digest(src)) for p in pages for req, src in p.handlers()]
        state["handlers count"] = str(len(handlers))
        for i, (req, dig) in enumerate(handlers, 1):
            state[f"handler #{i} {req}"] = dig
        raws = [p.raw_sections() for p in pages]
        for sec, word in (("SCHEMA_CONVERTERS", "converter"), ("SCHEMA_VALIDATORS", "validator")):
            members: dict[str, str] = {}
            for r in raws:
                for key, src in top_members(r.get(sec, "{}")):
                    members[key] = _js_digest(src)
            for key, dig in members.items():
                state[f"{word} {key}"] = dig
        dep_map: dict[str, str] = {}
        for r in raws:
            try:
                mods = js_string_list(r.get("SCHEMA_DEPS", "[]"))
            except ValueError:
                continue
            args_str = r.get("SCHEMA_ARGS", "()").strip()
            params = [a.strip() for a in args_str[1:-1].split(",") if a.strip()] if args_str.startswith("(") else []
            for idx, mod in enumerate(mods):
                param = params[idx] if idx < len(params) else ""
                if param or mod not in dep_map:
                    dep_map[mod] = param
        for mod, param in dep_map.items():
            state[f"dep {mod}"] = param
        return state

    # Classic UI (or an opaque client module without a return object)
    if not all((sdir / f"{schema}.js").is_file() for _, sdir, _ in layers):
        return _generic_state(layers, schema, "ClientUnitSchemaManager")
    pages = [ClassicSchema.from_text(read_text(sdir / f"{schema}.js")[0], schema) for _, sdir, _ in layers]
    if any(p._return_at is None for p in pages):
        return _generic_state(layers, schema, "ClientUnitSchemaManager")
    ops = []
    for p in pages:
        for op in p.diff_operations():
            members = p._object(op["at"])
            vals = {}
            if "values" in members and p.masked[members["values"][0]] == "{":
                for k, _ka, va, vb in p._members(members["values"][0]):
                    vals[k] = _js_digest(p.body[va:vb])
            idx_raw = op.get("index")
            item = {
                "operation": op.get("operation"),
                "name": op.get("name"),
                "parentName": op.get("parentName"),
                "propertyName": op.get("propertyName"),
                "index": int(idx_raw) if isinstance(idx_raw, str) and idx_raw.isdigit() else (idx_raw if isinstance(idx_raw, int) else None),
                "values": vals,
            }
            if "properties" in members:
                from .classicui.schema import _STRING_RE
                item["properties"] = [a or b for a, b in _STRING_RE.findall(p.body[slice(*members["properties"])])]
            ops.append(item)
    known_base = (not force_unknown_base) and (not layers[0][2])
    folded, children = fold_with_order(ops, known_base=known_base)
    for name, el in folded.items():
        if el.get("removed"):
            state[f"element {name}"] = "removed"
        else:
            item = {"parent": el["parent"], "property": el["property"], "index": el["index"], "values": el["values"]}
            if el.get("removed_props"):
                item["removed_props"] = sorted(el["removed_props"])
            state[f"element {name}"] = json.dumps(item, sort_keys=True, ensure_ascii=False)
    for (parent, prop), kids in children.items():
        state[f"children {parent or ''}.{prop or ''}"] = ", ".join(kids)
    for sec in _CLASSIC_KEYED:
        if sec == "attributes":
            attr_props: dict[str, dict[str, str]] = {}
            attr_raw: dict[str, str] = {}
            for p in pages:
                at = p.sections.get(sec)
                if at and p.masked[at[0]] == "{":
                    for key, _ka, va, vb in p._members(at[0]):
                        if p.masked[va] == "{":
                            props = attr_props.setdefault(key, {})
                            attr_raw.pop(key, None)
                            for pkey, _pka, pva, pvb in p._members(va):
                                props[pkey] = _js_digest(p.body[pva:pvb])
                        else:
                            attr_props.pop(key, None)
                            attr_raw[key] = _js_digest(p.body[va:vb])
            for key, props in attr_props.items():
                for pkey, dig in props.items():
                    state[f"attributes {key}.{pkey}"] = dig
            for key, dig in attr_raw.items():
                state[f"attributes {key}"] = dig
            continue
        entries: dict[str, str] = {}
        for p in pages:
            at = p.sections.get(sec)
            if at and p.masked[at[0]] == "{":
                for key, _ka, va, vb in p._members(at[0]):
                    entries[key] = _js_digest(p.body[va:vb])
        for key, dig in entries.items():
            state[f"{sec} {key}"] = dig
    method_chains: dict[str, list[str]] = {}
    for p in pages:
        for m in p.methods():
            method_chains.setdefault(m["name"], []).append(p.method(m["name"]))
    for mname, bodies in method_chains.items():
        acc: list[str] = [bodies[0]]
        for body in bodies[1:]:
            merged, _ = fold_method(acc[-1], body)
            if merged is not None:
                acc[-1] = merged
            else:
                acc.append(body)
        state[f"method {mname}"] = " > ".join(_js_digest(b) for b in acc)
    from .describe.merge import _classic_params
    dep_map = {}
    for p in pages:
        span = _classic_params(p)
        params = [a.strip() for a in p.body[span[0]:span[1]].split(",") if a.strip()] if span else []
        for idx, mod in enumerate(p.dependencies):
            param = params[idx] if idx < len(params) else ""
            if param or mod not in dep_map:
                dep_map[mod] = param
    for mod, param in dep_map.items():
        state[f"dep {mod}"] = param
    return state


def _rules_base(all_layers: list[tuple[str, Path, bool]]) -> dict | None:
    """None when an own add-on starts the chain; else a symbolic base with referenced rules + sentinels (M6)."""
    from .files import read_text
    from .rules.model import RULES_PATH
    from .rules.storage import load_storage

    for _, sdir, replacing in all_layers:
        if not replacing and (sdir / "metadata.json").is_file():
            text = read_text(sdir / "metadata.json")[0].lstrip("\ufeff")
            if text.lstrip().startswith("{"):
                return None

    own_uids: set[str] = set()
    ref_rules: dict[str, dict[str, set[str]]] = {}
    for _, sdir, _ in all_layers:
        mpath = sdir / "metadata.json"
        if not mpath.is_file():
            continue
        st = load_storage(read_text(mpath)[0].lstrip("\ufeff"), "\r\n")
        if not st.replacing:
            continue
        for op, path, raw, rule, _ in st.ops:
            if rule is not None and rule.get("UId"):
                own_uids.add(str(rule["UId"]).lower())
                continue
            if op == "~" and path == RULES_PATH:
                try:
                    for u in json.loads(raw):
                        ref_rules.setdefault(str(u).lower(), {})
                except ValueError:
                    pass
                continue
            m = _RULE_SEG_RE.match(path)
            if m:
                ruid = m.group(1).lower()
                cases = ref_rules.setdefault(ruid, {})
                if m.group(2):
                    acts = cases.setdefault(m.group(2).lower(), set())
                    if m.group(3):
                        acts.add(m.group(3).lower())
    brs1 = [{"UId": "__base_0__", "BR3": "__base_0__", "BR1": [], "BR2": []}]
    for ruid in sorted(ref_rules):
        if ruid in own_uids:
            continue
        cases = [{"UId": cuid, "BRC2": [{"UId": auid} for auid in sorted(acts)]}
                 for cuid, acts in sorted(ref_rules[ruid].items())]
        brs1.append({"UId": ruid, "BR3": f"__base_{ruid}__", "BR1": cases, "BR2": []})
    brs1.append({"UId": "__base_1__", "BR3": "__base_1__", "BR1": [], "BR2": []})
    return {"AD4": {"BRS1": brs1}}


def _apply_rule_line(schema: dict, op: str, path: str, raw: str) -> None:
    """Apply one rule diff line to `schema`, auto-creating intermediate dicts on symbolic bases."""
    from .rules.merge import _SEGMENT_RE

    keys = [(m[1], m[2]) for m in _SEGMENT_RE.finditer(path.removeprefix("MetaData.Schema."))]
    node = schema
    for i, (uid, key) in enumerate(keys[:-1]):
        if uid:
            node = next(x for x in node if str(x.get("UId", "")).lower() == uid.lower())
        else:
            if key not in node:
                nxt_uid = keys[i + 1][0]
                node[key] = [] if nxt_uid else {}
            node = node[key]
    uid, key = keys[-1]
    value = json.loads(raw) if raw else None
    if uid:
        index = next(i for i, x in enumerate(node) if str(x.get("UId", "")).lower() == uid.lower())
        if op == "-":
            del node[index]
        else:
            node[index] = value
    elif op == "~":
        order = [str(u).lower() for u in value]
        node[key].sort(key=lambda x: order.index(str(x.get("UId", "")).lower())
                       if str(x.get("UId", "")).lower() in order else len(order))
    elif op == "-":
        node.pop(key, None)
    elif op == "+" and isinstance(node.get(key), list) and isinstance(value, dict):
        node[key].append(value)
    else:
        node[key] = value


def _rules_state(layers: list[tuple[str, Path, bool]], base: dict | None, schema: str) -> dict[str, str]:
    from .files import read_text
    from .rules.merge import RULE_IDENTITY
    from .rules.storage import load_storage

    if not layers:
        return {}
    current = copy.deepcopy(base) if base is not None else None
    for _, sdir, _ in layers:
        st = load_storage(read_text(sdir / "metadata.json")[0].lstrip("\ufeff"), "\r\n")
        if not st.replacing:
            current = copy.deepcopy(st.meta["MetaData"]["Schema"])
            continue
        if current is None:
            current = {"AD4": {"BRS1": []}}
        for op, path, raw, _rule, _snap in st.ops:
            if path in RULE_IDENTITY:
                continue
            try:
                _apply_rule_line(current, op, path, raw)
            except (LookupError, StopIteration, TypeError, AttributeError):
                pass
    state = _resource_state(layers, schema, "Addon")
    brs1 = (current or {}).get("AD4", {}).get("BRS1") or []
    state["rules order"] = ", ".join(str(r.get("UId", "")).lower() for r in brs1)
    for r in brs1:
        uid = str(r.get("UId", "")).lower()
        if uid in ("__base_0__", "__base_1__"):
            continue
        norm = copy.deepcopy(r)
        if norm.get("BR4") is True:
            norm.pop("BR4", None)
        state[f"rule {uid}"] = json.dumps(norm, sort_keys=True, ensure_ascii=False)
    return state


def _generic_state(layers: list[tuple[str, Path, bool]], schema: str, manager: str) -> dict[str, str]:
    suffix = _RESOURCE_SUFFIX.get(manager)
    state = _resource_state(layers, schema, suffix) if suffix else {}
    for idx, (_, sdir, _) in enumerate(layers):
        for path in sorted(sdir.iterdir()):
            if not path.is_file() or path.name == "descriptor.json":
                continue
            state[f"file #{idx} {path.name}"] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return state


def _element_colliding_props(layers: list[tuple[str, Path, bool]], schema: str) -> dict[str, set[str]]:
    """Map each element name to the leaf property paths (or '__op__' for remove/move) that collide across `layers` (Finding 8)."""
    from .classicui.schema import ClassicSchema
    from .describe.merge import _leaves
    from .files import read_text
    from .page.fold import is_freedom
    from .page.schema import PageSchema

    if not layers:
        return {}
    per_el: dict[str, list[tuple[set[str], dict[str, str]]]] = {}
    if is_freedom(layers[0][1], schema):
        for _, sdir, _ in layers:
            try:
                p = PageSchema(sdir.parent.parent, schema)
            except (ValueError, KeyError, OSError):
                continue
            layer_ops: dict[str, tuple[set[str], dict[str, str]]] = {}
            for op in (p.sections["SCHEMA_VIEW_CONFIG_DIFF"].value if "SCHEMA_VIEW_CONFIG_DIFF" in p.sections else []):
                name = op.get("name")
                if not name:
                    continue
                kinds, vals = layer_ops.setdefault(name, (set(), {}))
                kind = op.get("operation") or ""
                kinds.add(kind)
                if isinstance(op.get("values"), dict):
                    for k, v in _leaves(op["values"]).items():
                        vals[k] = json.dumps(v, sort_keys=True, ensure_ascii=False)
                if kind == "remove" and op.get("properties"):
                    for prop in op["properties"]:
                        vals[str(prop)] = "__removed__"
            for name, entry in layer_ops.items():
                per_el.setdefault(name, []).append(entry)
    else:
        for _, sdir, _ in layers:
            js = sdir / f"{schema}.js"
            if not js.is_file():
                continue
            p = ClassicSchema.from_text(read_text(js)[0], schema)
            if p._return_at is None:
                continue
            layer_ops = {}
            for op in p.diff_operations():
                name = op.get("name")
                if not name:
                    continue
                kinds, vals = layer_ops.setdefault(name, (set(), {}))
                kind = op.get("operation") or ""
                kinds.add(kind)
                members = p._object(op["at"])
                if "values" in members and p.masked[members["values"][0]] == "{":
                    for k, _ka, va, vb in p._members(members["values"][0]):
                        vals[k] = _js_digest(p.body[va:vb])
            for name, entry in layer_ops.items():
                per_el.setdefault(name, []).append(entry)

    out: dict[str, set[str]] = {}
    for name, entries in per_el.items():
        if len(entries) < 2:
            continue
        colliding: set[str] = set()
        if any(kinds & {"remove", "move"} for kinds, _ in entries):
            colliding.add("__op__")
        all_keys = {k for _, vals in entries for k in vals}
        for k in all_keys:
            seen_vals = {vals[k] for _, vals in entries if k in vals}
            if len(seen_vals) >= 2:
                colliding.add(k)
        if colliding:
            out[name] = colliding
    return out


def _strip_leaf(node: dict, dotted: str) -> None:
    parts = dotted.split(".")
    cur = node
    for seg in parts[:-1]:
        if not isinstance(cur.get(seg), dict):
            return
        cur = cur[seg]
    cur.pop(parts[-1], None)


def _decision_allows(schema: str, key: str, before_val: str | None, after_val: str | None,
                     decisions: dict[str, str], colliding_props: dict[str, set[str]] | None = None) -> bool:
    """True when `decisions` explicitly authorised the difference at `key` for `schema` (Finding 8)."""
    if not decisions:
        return False
    colliding_props = colliding_props or {}
    for stop_id, choice in decisions.items():
        parts = stop_id.split(":")
        if len(parts) < 3 or parts[1] != schema:
            continue
        kind = parts[0]
        if kind == "element" and len(parts) == 3:
            el_name = parts[2]
            cprops = colliding_props.get(el_name, set())
            has_op = "__op__" in cprops
            if key == f"element {el_name}" and (choice == "lower" or (choice == "upper" and has_op)):
                if has_op and (before_val == "removed" or after_val == "removed"):
                    return True
                if before_val is not None and after_val is not None and before_val != "removed" and after_val != "removed":
                    try:
                        bobj, aobj = json.loads(before_val), json.loads(after_val)
                    except ValueError:
                        return False
                    if not has_op and (
                        bobj.get("parent") != aobj.get("parent")
                        or bobj.get("property") != aobj.get("property")
                        or bobj.get("index") != aobj.get("index")
                        or bobj.get("removed_props") != aobj.get("removed_props")
                    ):
                        return False
                    bvals, avals = copy.deepcopy(bobj.get("values") or {}), copy.deepcopy(aobj.get("values") or {})
                    for prop in cprops:
                        if prop != "__op__":
                            _strip_leaf(bvals, prop)
                            _strip_leaf(avals, prop)
                    if bvals == avals:
                        return True
            if key.startswith("children ") and has_op and choice in ("upper", "lower"):
                b_rest = [c for c in (before_val or "").split(", ") if c and c != el_name]
                a_rest = [c for c in (after_val or "").split(", ") if c and c != el_name]
                if b_rest == a_rest:
                    return True
        elif kind == "column" and len(parts) == 4 and choice == "lower":
            col_name, prop = parts[2], parts[3]
            if key.startswith(f"column {col_name} ") or (key.startswith("column ") and f"({col_name.lower()})" in key):
                if before_val is not None and after_val is not None:
                    try:
                        bdict, adict = json.loads(before_val), json.loads(after_val)
                    except ValueError:
                        return False
                    bdict.pop(prop, None)
                    adict.pop(prop, None)
                    if bdict == adict:
                        return True
        elif kind == "method" and len(parts) == 3 and choice in ("upper", "lower"):
            if key == f"method {parts[2]}":
                return True
        elif kind == "rule" and len(parts) == 3 and choice in ("upper", "lower", "skip"):
            ruid = parts[2].lower()
            if key == f"rule {ruid}":
                return True
            if key.startswith("resource ") and f"addonconfig.rules.{ruid}." in key.lower():
                return True
            if key == "rules order" and before_val is not None and after_val is not None:
                b_rest = [u for u in before_val.split(", ") if u != ruid]
                a_rest = [u for u in after_val.split(", ") if u != ruid]
                if b_rest == a_rest:
                    return True
    return False


def verify_merge(
    before_folders: dict[str, Path],
    after_folders: dict[str, Path],
    schemas: list[tuple[str, str]],
    *,
    source_pkgs: dict[str, set[str]] | set[str] | None = None,
    target_pkg: str | None = None,
    removed_pkgs: set[str] | None = None,
    retired_pkgs: set[str] | None = None,
    site_ranks: dict[str, dict[str, int]] | None = None,
    decisions: dict[str, str] | None = None,
    bases_root: Path | None = None,
    skip_body_schemas: set[str] | None = None,
    notes: list[str] | None = None,
) -> tuple[str, list[str]] | None:
    """Compare effective state of every touched schema before and after, across the full workspace and every retained
    package view (B3: whole workspace must be equal; a retained package that loses anything stops; one that only gains
    from a downward fold is recorded as one note line). Returns `(schema, diffs)` on the first stop, else None."""
    direct_b, reach_b = _graph_of(before_folders)
    direct_a, reach_a = _graph_of(after_folders)
    decisions = decisions or {}
    skip_body_schemas = skip_body_schemas or set()
    removed_pkgs = removed_pkgs or set()
    retired_pkgs = retired_pkgs or set()

    for schema, manager in schemas:
        srank = (site_ranks or {}).get(schema)
        all_b = _order_for(before_folders, direct_b, schema, manager, site_rank=srank)
        all_a = _order_for(after_folders, direct_a, schema, manager, site_rank=srank)
        if not all_b and not all_a:
            continue
        srcs = source_pkgs.get(schema, set()) if isinstance(source_pkgs, dict) else (source_pkgs or set())
        folded_pkgs = set(srcs) | ({target_pkg} if target_pkg else set())
        unknown_all = False
        if manager == "ClientUnitSchemaManager" and schema not in skip_body_schemas:
            all_b, all_a, unknown_all = _strip_unreadable_base(all_b, all_a, schema, folded_pkgs)

        try:
            obj_base = _object_base(all_b + all_a, before_folders, schema, bases_root) if manager == "EntitySchemaManager" else None
            rule_base = _rules_base(all_b + all_a) if manager == "AddonSchemaManager" else None
            colliding = _element_colliding_props(all_b, schema) if manager == "ClientUnitSchemaManager" and schema not in skip_body_schemas else {}
        except (_UnreadableState, ValueError, KeyError, OSError, SyntaxError) as e:
            return schema, [f"unreadable: {e}"]

        def _compute_state(layers_list, *, force_unknown_base: bool = False):
            if manager == "EntitySchemaManager":
                return _object_state(layers_list, obj_base, schema)
            if manager == "ClientUnitSchemaManager":
                return _client_state(layers_list, schema, skip_body=schema in skip_body_schemas,
                                     force_unknown_base=force_unknown_base)
            if manager == "AddonSchemaManager":
                return _rules_state(layers_list, rule_base, schema)
            return _generic_state(layers_list, schema, manager)

        # 1. Full workspace view must be strictly equal (modulo approved decisions).
        try:
            sb_all = _compute_state(all_b, force_unknown_base=unknown_all)
            sa_all = _compute_state(all_a, force_unknown_base=unknown_all)
        except (_UnreadableState, ValueError, KeyError, OSError, SyntaxError) as e:
            return schema, [f"unreadable: {e}"]

        ws_diffs: list[str] = []
        for key in sorted(sb_all.keys() | sa_all.keys()):
            bv, av = sb_all.get(key), sa_all.get(key)
            if bv == av or _decision_allows(schema, key, bv, av, decisions, colliding):
                continue
            ws_diffs.append(f"+ {key}" if bv is None else (f"- {key}" if av is None else f"~ {key}"))
        if ws_diffs:
            return schema, ws_diffs

        # 2. Every retained package view: a package seeing all sources before must stay equal; on an upward fold any
        #    loss stops; on a downward fold into `target_pkg`, gains and losses in a retained consumer are recorded as notes.
        gained_pkgs: list[str] = []
        lost_pkgs: list[str] = []
        checked_strict: set[tuple[tuple[str, ...], tuple[str, ...]]] = {
            (tuple(p for p, _, _ in all_b), tuple(p for p, _, _ in all_a))
        }
        state_cache: dict[tuple[str, bool, tuple[str, ...]], dict[str, str]] = {
            ("b", unknown_all, tuple(p for p, _, _ in all_b)): sb_all,
            ("a", unknown_all, tuple(p for p, _, _ in all_a)): sa_all,
        }
        for pkg in sorted(before_folders.keys() & after_folders.keys()):
            if pkg in retired_pkgs or pkg in removed_pkgs or pkg == target_pkg:
                continue
            vis_b = {pkg} | reach_b.get(pkg, set())
            vis_a = {pkg} | reach_a.get(pkg, set())
            lb = _order_for(before_folders, direct_b, schema, manager, vis_b, site_rank=srank)
            la = _order_for(after_folders, direct_a, schema, manager, vis_a, site_rank=srank)
            if not lb and not la:
                continue
            kb, ka = tuple(p for p, _, _ in lb), tuple(p for p, _, _ in la)
            if kb == ka and not (set(kb) & folded_pkgs):
                continue
            unknown_here = False
            if manager == "ClientUnitSchemaManager" and schema not in skip_body_schemas:
                lb, la, unknown_here = _strip_unreadable_base(lb, la, schema, folded_pkgs)
                kb, ka = tuple(p for p, _, _ in lb), tuple(p for p, _, _ in la)
            strict = bool(target_pkg and srcs and srcs <= vis_b and target_pkg in vis_a)
            if strict and (kb, ka) in checked_strict:
                continue
            try:
                sb = state_cache.get(("b", unknown_here, kb))
                if sb is None:
                    sb = state_cache[("b", unknown_here, kb)] = _compute_state(lb, force_unknown_base=unknown_here)
                sa = state_cache.get(("a", unknown_here, ka))
                if sa is None:
                    sa = state_cache[("a", unknown_here, ka)] = _compute_state(la, force_unknown_base=unknown_here)
            except (_UnreadableState, ValueError, KeyError, OSError, SyntaxError) as e:
                return schema, [f"unreadable: {e}"]

            losses: list[str] = []
            changes: list[str] = []
            gains_here: list[str] = []
            for key in sorted(sb.keys() | sa.keys()):
                bv, av = sb.get(key), sa.get(key)
                if bv == av or _decision_allows(schema, key, bv, av, decisions, colliding):
                    continue
                if av is None or (av == "removed" and bv != "removed"):
                    if key.startswith("children ") and bv is not None and all(
                        sa.get(f"element {c}") not in (None, "removed") for c in bv.split(", ") if c
                    ):
                        changes.append(f"[{pkg}] ~ {key}")
                    else:
                        losses.append(f"[{pkg}] - {key}")
                elif bv is None:
                    gains_here.append(f"[{pkg}] + {key}")
                else:
                    changes.append(f"[{pkg}] ~ {key}")
            if strict:
                checked_strict.add((kb, ka))
                if losses or gains_here or changes:
                    return schema, losses + changes + gains_here
            else:
                if target_pkg not in vis_a:
                    if losses or changes or gains_here:
                        return schema, losses + changes + gains_here
                elif losses:
                    lost_pkgs.append(pkg)
                elif changes or gains_here:
                    gained_pkgs.append(pkg)
        if lost_pkgs and notes is not None:
            word = "loses" if len(lost_pkgs) == 1 else "lose"
            notes.append(f"note    views   {schema}: {', '.join(lost_pkgs)} {word} items folded down into {target_pkg}")
        if gained_pkgs and notes is not None:
            word = "gains" if len(gained_pkgs) == 1 else "gain"
            notes.append(f"note    views   {schema}: {', '.join(gained_pkgs)} {word} changes folded down into {target_pkg}")
    return None
