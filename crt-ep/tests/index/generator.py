"""Vocabulary (`OPERATIONS`), deterministic sequence generator, and subsequence shrinker for the index judge.

Imports nothing from `crt_ep.infrastructure.index` or `crt_ep.infrastructure.legacy`.
Every operation's precondition (`choices`) inspects only the workspace files on disk.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import random
import shutil
import threading
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import workspace as W

POOL_OBJECTS = ("UsrGhost", "UsrGenA", "UsrGenB")
QUERY_TARGETS = ("UsrOrder", "UsrStatus", "UsrGhost", "UsrGenA")
EDIT_TARGETS = ("UsrOrder", "UsrStatus", "UsrOrderChild", "UsrOrderLeaf", "UsrGhost", "UsrGenA")
INITIAL_OBJECTS = (
    ("UsrBase", "UsrOrder"),
    ("UsrBase", "UsrStatus"),
    ("UsrNext", "UsrOrderChild"),
    ("UsrThird", "UsrOrderLeaf"),
)
DELETABLE_CS_NAMES = ("UsrHelperA.cs", "UsrHelperB.cs", "UsrLate.cs", "UsrGenQuery.cs")


@dataclass(frozen=True)
class Operation:
    """One workspace edit kind: `choices(ws)` lists valid operand tuples from disk state alone; `apply` mutates `ws`."""

    name: str
    choices: Callable[[Path], list[tuple]]
    apply: Callable[[Path, tuple, Path], None]


# ---------- disk-only inspection helpers (never touch the index) ----------

_SCAN_CACHE = threading.local()


@contextmanager
def _disk_cache(ws: Path):
    """Cache read-only disk scans for one step before any mutation occurs."""
    prev = getattr(_SCAN_CACHE, "state", None)
    _SCAN_CACHE.state = {"ws": ws, "packages": None, "descriptors": None}
    try:
        yield
    finally:
        _SCAN_CACHE.state = prev


def _packages(ws: Path) -> list[str]:
    state = getattr(_SCAN_CACHE, "state", None)
    if state is not None and state["ws"] == ws and state["packages"] is not None:
        return state["packages"]
    root = ws / "packages"
    if not root.is_dir():
        res: list[str] = []
    else:
        res = sorted(p.name for p in root.iterdir() if (p / "descriptor.json").is_file())
    if state is not None and state["ws"] == ws:
        state["packages"] = res
    return res


def _descriptors(ws: Path) -> list[dict]:
    state = getattr(_SCAN_CACHE, "state", None)
    if state is not None and state["ws"] == ws and state["descriptors"] is not None:
        return state["descriptors"]
    out = []
    for pkg in _packages(ws):
        sdir = ws / "packages" / pkg / "Schemas"
        if not sdir.is_dir():
            continue
        for child in sorted(sdir.iterdir()):
            dpath = child / "descriptor.json"
            if not dpath.is_file():
                continue
            try:
                data = json.loads(W.read_text_raw(dpath))["Descriptor"]
            except (OSError, ValueError, KeyError):
                continue
            out.append({
                "pkg": pkg,
                "name": child.name,
                "uid": (data.get("UId") or "").lower(),
                "manager": data.get("ManagerName") or "",
                "extend": bool(data.get("ExtendParent")),
                "parent_uid": ((data.get("Parent") or {}).get("UId") or "").lower(),
                "parent_name": (data.get("Parent") or {}).get("Name") or "",
                "dir": child,
            })
    if state is not None and state["ws"] == ws:
        state["descriptors"] = out
    return out


def _own_objects(ws: Path) -> list[dict]:
    return [d for d in _descriptors(ws) if d["manager"] == "EntitySchemaManager" and not d["extend"]]


def _layers(ws: Path) -> list[dict]:
    return [d for d in _descriptors(ws) if d["manager"] == "EntitySchemaManager" and d["extend"]]


def _all_schema_names(ws: Path) -> set[str]:
    return {d["name"] for d in _descriptors(ws)}


def _has_cycle(objects: list[dict], child_name: str, new_parent_name: str) -> bool:
    if child_name == new_parent_name:
        return True
    parent_of = {o["name"]: o["parent_name"] for o in objects}
    parent_of[child_name] = new_parent_name
    seen = set()
    cur = new_parent_name
    while cur and cur not in seen:
        if cur == child_name:
            return True
        seen.add(cur)
        cur = parent_of.get(cur, "")
    return False


# ---------- operation choices and apply functions ----------

def _choices_create_object(ws: Path) -> list[tuple]:
    pkgs = _packages(ws)
    existing = _all_schema_names(ws)
    return [(pkg, name) for pkg in pkgs for name in POOL_OBJECTS if name not in existing]


def _apply_create_object(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, name = op
    pkg = ws / "packages" / pkg_name
    # UsrGenB is created without resources so `empty_folder` can add an empty resource folder to it.
    W.create_object(
        pkg, name, f"{name} caption",
        columns=[("UsrCode", W.SHORT_TEXT_UID)],
        with_resources=(name != "UsrGenB"),
    )


def _choices_delete_item(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for obj in _own_objects(ws):
        out.append(("object", obj["pkg"], obj["name"]))
    for pkg in _packages(ws):
        cs_dir = ws / "packages" / pkg / "Files" / "cs"
        if cs_dir.is_dir():
            for f in sorted(cs_dir.glob("*.cs")):
                if f.name in DELETABLE_CS_NAMES:
                    out.append(("csharp", pkg, f"Files/cs/{f.name}"))
    return out


def _apply_delete_item(ws: Path, op: tuple, _origin: Path) -> None:
    kind, pkg_name, item = op
    pkg = ws / "packages" / pkg_name
    if kind == "object":
        W.delete_schema(pkg, item)
    else:
        (pkg / item).unlink()


def _choices_restore_object(ws: Path) -> list[tuple]:
    pkgs = set(_packages(ws))
    existing_own = {o["name"] for o in _own_objects(ws)}
    out: list[tuple] = []
    for pkg_name, name in INITIAL_OBJECTS:
        if pkg_name not in pkgs or name in existing_own:
            continue
        if not (ws / "packages" / pkg_name / "Schemas" / name).exists():
            out.append((pkg_name, name))
    return out


def _apply_restore_object(ws: Path, op: tuple, origin: Path) -> None:
    pkg_name, name = op
    src_pkg = origin / "packages" / pkg_name
    dst_pkg = ws / "packages" / pkg_name
    shutil.copytree(src_pkg / "Schemas" / name, dst_pkg / "Schemas" / name)
    for res in sorted((src_pkg / "Resources").glob(f"{name}.*")):
        dst_res = dst_pkg / "Resources" / res.name
        if dst_res.exists():
            shutil.rmtree(dst_res)
        shutil.copytree(res, dst_res)
    for f in (dst_pkg / "Schemas" / name).rglob("*"):
        if f.is_file():
            W.bump_mtime(f)


def _choices_rename_object(ws: Path) -> list[tuple]:
    existing = _all_schema_names(ws)
    out: list[tuple] = []
    for obj in _own_objects(ws):
        name = obj["name"]
        new_name = name[:-3] if name.endswith("Alt") else f"{name}Alt"
        if new_name not in existing:
            out.append((obj["pkg"], name, new_name))
    return out


def _apply_rename_object(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, old_name, new_name = op
    pkg = ws / "packages" / pkg_name
    W.move_schema(pkg, old_name, pkg, new_name)


def _choices_move_object(ws: Path) -> list[tuple]:
    pkgs = _packages(ws)
    by_pkg: dict[str, set[str]] = {p: set() for p in pkgs}
    for d in _descriptors(ws):
        by_pkg.setdefault(d["pkg"], set()).add(d["name"])
    out: list[tuple] = []
    for obj in _own_objects(ws):
        for dst in pkgs:
            if dst != obj["pkg"] and obj["name"] not in by_pkg.get(dst, set()):
                out.append((obj["pkg"], obj["name"], dst))
    return out


def _apply_move_object(ws: Path, op: tuple, _origin: Path) -> None:
    src_pkg, name, dst_pkg = op
    W.move_schema(ws / "packages" / src_pkg, name, ws / "packages" / dst_pkg)


def _choices_new_uid(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for obj in _own_objects(ws):
        for tag in ("u1", "u2"):
            candidate = W.uid(f"gen-uid:{obj['name']}:{tag}")
            if candidate != obj["uid"]:
                out.append((obj["pkg"], obj["name"], tag))
    return out


def _apply_new_uid(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, name, tag = op
    W.change_uid(ws / "packages" / pkg_name, name, W.uid(f"gen-uid:{name}:{tag}"))


def _choices_new_parent(ws: Path) -> list[tuple]:
    objs = _own_objects(ws)
    by_name = {o["name"]: o for o in objs}
    targets = [("BaseEntity", W.BASE_ENTITY_UID)] + [(o["name"], o["uid"]) for o in objs if o["name"] in ("UsrOrder", "UsrStatus", "UsrOrderChild")]
    out: list[tuple] = []
    for name in ("UsrOrderChild", "UsrOrderLeaf"):
        if name not in by_name:
            continue
        cur = by_name[name]
        for pname, puid in targets:
            if pname == cur["parent_name"] or puid == cur["parent_uid"]:
                continue
            if pname != "BaseEntity" and _has_cycle(objs, name, pname):
                continue
            out.append((cur["pkg"], name, pname))
    return out


def _apply_new_parent(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, name, parent_name = op
    pkg = ws / "packages" / pkg_name
    objs = {o["name"]: o for o in _own_objects(ws)}
    parent_uid = W.BASE_ENTITY_UID if parent_name == "BaseEntity" else objs[parent_name]["uid"]
    cur = objs[name]
    old_uid = cur["uid"]
    col_name = "UsrChildCol" if name == "UsrOrderChild" else "UsrLeafCol"
    W.delete_schema(pkg, name)
    W.create_object(
        pkg, name, f"{name} caption",
        parent_name=parent_name, parent_uid=parent_uid,
        columns=[(col_name, W.SHORT_TEXT_UID)],
        schema_uid=old_uid,
    )
    for f in (pkg / "Schemas" / name).rglob("*"):
        if f.is_file():
            W.bump_mtime(f)


def _choices_add_layer(ws: Path) -> list[tuple]:
    pkgs = _packages(ws)
    by_pkg: dict[str, set[str]] = {p: set() for p in pkgs}
    for d in _descriptors(ws):
        by_pkg.setdefault(d["pkg"], set()).add(d["name"])
    out: list[tuple] = []
    for obj in _own_objects(ws):
        if obj["name"] not in ("UsrOrder", "UsrStatus"):
            continue
        for dst in pkgs:
            if dst != obj["pkg"] and obj["name"] not in by_pkg.get(dst, set()):
                out.append((dst, obj["name"]))
    return out


def _apply_add_layer(ws: Path, op: tuple, _origin: Path) -> None:
    dst_pkg, name = op
    base = next(o for o in _own_objects(ws) if o["name"] == name)
    W.create_replacing_object(ws / "packages" / dst_pkg, name, base["uid"], name, columns=[("UsrLayerCol", W.SHORT_TEXT_UID)])


def _choices_drop_layer(ws: Path) -> list[tuple]:
    return [(layer["pkg"], layer["name"]) for layer in _layers(ws)]


def _apply_drop_layer(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, name = op
    W.delete_schema(ws / "packages" / pkg_name, name)


def _choices_edit_column(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for obj in _own_objects(ws):
        meta = obj["dir"] / "metadata.json"
        if not meta.is_file():
            continue
        text = W.read_text_raw(meta)
        if '"UsrCode"' in text:
            out.append((obj["pkg"], obj["name"], "rename", "UsrCode", "UsrCodeAlt"))
        elif '"UsrCodeAlt"' in text:
            out.append((obj["pkg"], obj["name"], "rename", "UsrCodeAlt", "UsrCode"))
        if '"UsrNew"' not in text:
            out.append((obj["pkg"], obj["name"], "add", "UsrNew", ""))
    return out


def _apply_edit_column(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, name, action, col_a, col_b = op
    pkg = ws / "packages" / pkg_name
    meta = pkg / "Schemas" / name / "metadata.json"
    if action == "rename":
        W.sub_raw(meta, f'"{col_a}"', f'"{col_b}"')
    else:
        desc = json.loads(W.read_text_raw(pkg / "Schemas" / name / "descriptor.json"))["Descriptor"]
        pkg_uid = json.loads(W.read_text_raw(pkg / "descriptor.json"))["Descriptor"]["UId"]
        col = W._column(col_a, desc["UId"], pkg_uid, W.SHORT_TEXT_UID)  # noqa: SLF001 - shared fixture helper
        before_ns = meta.stat().st_mtime_ns
        text = W.read_text_raw(meta)
        W.write_text_raw(meta, text.rstrip("\n") + "\n+ MetaData.Schema.D2 " + json.dumps(col, indent=2) + "\n")
        W.bump_mtime(meta, before_ns=before_ns)


def _choices_edit_text(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    cols = ("UsrCode", "UsrNew")
    for pkg_name in _packages(ws):
        cs_dir = ws / "packages" / pkg_name / "Files" / "cs"
        if not cs_dir.is_dir():
            continue
        for path in sorted(cs_dir.glob("*.cs")):
            text = W.read_text_raw(path)
            outer = text.rfind("}")
            if outer <= 0 or text.rfind("}", 0, outer) <= 0:
                continue
            rel = f"Files/cs/{path.name}"
            for target in EDIT_TARGETS:
                for col in cols:
                    if f"void Query_{target}_{col}(" not in text:
                        out.append((pkg_name, rel, target, col))
    return out


def _apply_edit_text(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, rel, target, col = op
    path = ws / "packages" / pkg_name / rel
    before_ns = path.stat().st_mtime_ns
    text = W.read_text_raw(path)
    snippet = f'\t\tpublic void Query_{target}_{col}(UserConnection uc) {{ var e = new EntitySchemaQuery(uc.EntitySchemaManager, "{target}"); e.AddColumn("{col}"); }}\n'
    idx = text.rfind("}")
    idx = text.rfind("}", 0, idx)
    assert idx > 0, f"unexpected class structure in {path}"
    W.write_text_raw(path, text[:idx] + snippet + text[idx:])
    W.bump_mtime(path, before_ns=before_ns)


def _choices_add_csharp_new_file(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for pkg in _packages(ws):
        cs_dir = ws / "packages" / pkg / "Files" / "cs"
        if not (cs_dir / "UsrLate.cs").is_file():
            out.append((pkg, "UsrLate.cs", "", ""))
        if not (cs_dir / "UsrGenQuery.cs").is_file():
            for target in QUERY_TARGETS:
                for text_ref in QUERY_TARGETS:
                    out.append((pkg, "UsrGenQuery.cs", target, text_ref))
    return out


def _apply_add_csharp_new_file(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, fname, target, text_ref = op
    path = ws / "packages" / pkg_name / "Files" / "cs" / fname
    if fname == "UsrLate.cs":
        body = "namespace Usr\n{\n\tpublic class UsrLateType\n\t{\n\t\tpublic int Go() { return 1; }\n\t}\n}\n"
    else:
        body = (
            "namespace Usr\n{\n\tpublic class UsrGenQuery\n\t{\n"
            f'\t\tpublic void Run(UserConnection uc) {{ var e = new EntitySchemaQuery(uc.EntitySchemaManager, "{target}"); e.AddColumn("UsrNew"); var s = "{text_ref}"; }}\n'
            "\t}\n}\n"
        )
    W.write_text_raw(path, body)


def _choices_add_csharp_existing_file(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for pkg_name, rel in (("UsrNext", "Files/cs/UsrHelperB.cs"), ("UsrBase", "Files/cs/UsrHelperA.cs")):
        path = ws / "packages" / pkg_name / rel
        if path.is_file() and "class UsrLateType" not in W.read_text_raw(path):
            out.append((pkg_name, rel))
    return out


def _apply_add_csharp_existing_file(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, rel = op
    path = ws / "packages" / pkg_name / rel
    cls_name = "UsrHelperB" if rel.endswith("UsrHelperB.cs") else "UsrHelperA"
    W.sub_raw(path, f"public class {cls_name}", f"public class UsrLateType {{ public int Go() {{ return 1; }} }}\n\tpublic class {cls_name}")


def _choices_pull_package(ws: Path) -> list[tuple]:
    return [(pkg,) for pkg in _packages(ws)]


def _apply_pull_package(ws: Path, op: tuple, _origin: Path) -> None:
    (pkg_name,) = op
    for f in sorted((ws / "packages" / pkg_name).rglob("*")):
        if f.is_file():
            before_ns = f.stat().st_mtime_ns
            f.write_bytes(f.read_bytes())
            W.bump_mtime(f, before_ns=before_ns)


def _choices_another_culture(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for pkg_name in _packages(ws):
        res_root = ws / "packages" / pkg_name / "Resources"
        if not res_root.is_dir():
            continue
        entity_dirs = sorted(p for p in res_root.iterdir() if p.is_dir() and p.name.endswith(".Entity"))
        if not entity_dirs:
            continue
        has_uk = any((d / "resource.uk-UA.xml").is_file() for d in entity_dirs)
        out.append((pkg_name, "remove_uk" if has_uk else "add_uk"))
    return out


def _apply_another_culture(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, mode = op
    res_root = ws / "packages" / pkg_name / "Resources"
    entity_dirs = sorted(p for p in res_root.iterdir() if p.is_dir() and p.name.endswith(".Entity"))
    if mode == "add_uk":
        filler = {f"Columns.UsrF{i}.Caption": f"F{i}" for i in range(40)}
        # Write uk-UA only to the first entity folder so other schemas in the package must be re-read via culture rebuild.
        folder = entity_dirs[0]
        items = {"Caption": f"{folder.name.split('.')[0]}Uk"} | filler
        W.write_text_raw(folder / "resource.uk-UA.xml", W.resource_xml("uk-UA", items))
    else:
        for folder in entity_dirs:
            uk = folder / "resource.uk-UA.xml"
            if uk.is_file():
                uk.unlink()


def _choices_project_settings(ws: Path) -> list[tuple]:
    pjson = ws / "project.json"
    cur_culture = "en-US"
    cur_ver = "8.3.2"
    if pjson.is_file():
        try:
            data = json.loads(W.read_text_raw(pjson))
            cur_culture = data.get("culture") or cur_culture
            cur_ver = (data.get("environment") or {}).get("platformVersion") or cur_ver
        except ValueError:
            pass
    next_culture = "uk-UA" if cur_culture == "en-US" else "en-US"
    next_ver = "8.2.3" if cur_ver != "8.2.3" else "8.3.2"
    return [("culture", next_culture), ("platform", next_ver)]


def _apply_project_settings(ws: Path, op: tuple, _origin: Path) -> None:
    kind, val = op
    pjson = ws / "project.json"
    data = {}
    before_ns = pjson.stat().st_mtime_ns if pjson.is_file() else None
    if pjson.is_file():
        try:
            data = json.loads(W.read_text_raw(pjson))
        except ValueError:
            data = {}
    if kind == "culture":
        data["culture"] = val
    else:
        data.setdefault("environment", {})["platformVersion"] = val
    W.write_text_raw(pjson, json.dumps(data, indent=2))
    if before_ns is not None:
        W.bump_mtime(pjson, before_ns=before_ns)


def _choices_package_descriptor_only(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for pkg_name in _packages(ws):
        desc = json.loads(W.read_text_raw(ws / "packages" / pkg_name / "descriptor.json"))["Descriptor"]
        ver = "8.3.0" if desc.get("PackageVersion") != "8.3.0" else "8.2.3"
        out.append((pkg_name, "version", ver))
    return out


def _apply_package_descriptor_only(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, _field, val = op
    W.set_pkg_descriptor(ws / "packages" / pkg_name, PackageVersion=val)


def _choices_package_arrives(ws: Path) -> list[tuple]:
    pkgs = _packages(ws)
    if "UsrGenPkg" in pkgs:
        return []
    return [("UsrGenPkg",)]


def _apply_package_arrives(ws: Path, op: tuple, _origin: Path) -> None:
    (pkg_name,) = op
    pkg = W.create_package(ws, pkg_name)
    obj_name = "UsrGhost" if "UsrGhost" not in _all_schema_names(ws) else "UsrGenPkgObj"
    W.create_object(pkg, obj_name, f"{obj_name} caption", columns=[("UsrCode", W.SHORT_TEXT_UID)])


def _choices_package_goes(ws: Path) -> list[tuple]:
    pkgs = _packages(ws)
    if len(pkgs) <= 1:
        return []
    return [(p,) for p in pkgs if p in ("UsrGenPkg", "UsrThird")]


def _apply_package_goes(ws: Path, op: tuple, _origin: Path) -> None:
    (pkg_name,) = op
    shutil.rmtree(ws / "packages" / pkg_name)


def _choices_empty_folder(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for obj in _own_objects(ws):
        res_dir = ws / "packages" / obj["pkg"] / "Resources"
        if not res_dir.is_dir() or not list(res_dir.glob(f"{obj['name']}.*")):
            out.append(("resource", obj["pkg"], obj["name"]))
    for pkg in _packages(ws):
        if not (ws / "packages" / pkg / "Data" / "UsrEmptyData").exists():
            out.append(("data", pkg, "UsrEmptyData"))
    return out


def _apply_empty_folder(ws: Path, op: tuple, _origin: Path) -> None:
    kind, pkg_name, name = op
    pkg = ws / "packages" / pkg_name
    if kind == "resource":
        (pkg / "Resources" / f"{name}.Entity").mkdir(parents=True, exist_ok=True)
    else:
        (pkg / "Data" / name).mkdir(parents=True, exist_ok=True)


def _choices_fetched_base(ws: Path) -> list[tuple]:
    out: list[tuple] = []
    for layer in _layers(ws):
        cache = ws / ".creatio-bases" / layer["pkg"] / f"{layer['name']}.json"
        if not cache.is_file():
            out.append((layer["pkg"], layer["name"], "write_with_col"))
        else:
            if '"UsrFetched"' in W.read_text_raw(cache):
                out.append((layer["pkg"], layer["name"], "write_empty"))
            out.append((layer["pkg"], layer["name"], "remove"))
    return out


def _apply_fetched_base(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, obj_name, action = op
    cache = ws / ".creatio-bases" / pkg_name / f"{obj_name}.json"
    if action == "remove":
        cache.unlink()
    elif action == "write_with_col":
        body = json.dumps({"object": obj_name, "schema": {"D2": [{"A2": "UsrFetched", "UId": W.uid(f"fetched:{obj_name}:UsrFetched")}]}})
        W.write_text_raw(cache, body)
    else:
        before_ns = cache.stat().st_mtime_ns
        W.write_text_raw(cache, json.dumps({"object": obj_name, "schema": {"D2": []}}))
        W.bump_mtime(cache, before_ns=before_ns)


def _choices_page_attribute(ws: Path) -> list[tuple]:
    page_js = ws / "packages" / "UsrBase" / "Schemas" / "UsrOrder_BasePage" / "UsrOrder_BasePage.js"
    if not page_js.is_file():
        return []
    text = W.read_text_raw(page_js)
    if '"path": "PDS.UsrCode"' in text:
        return [("UsrBase", "UsrOrder_BasePage", "PDS.UsrCode", "PDS.UsrNote")]
    if '"path": "PDS.UsrNote"' in text:
        return [("UsrBase", "UsrOrder_BasePage", "PDS.UsrNote", "PDS.UsrCode")]
    return []


def _apply_page_attribute(ws: Path, op: tuple, _origin: Path) -> None:
    pkg_name, page_name, old_path, new_path = op
    page_js = ws / "packages" / pkg_name / "Schemas" / page_name / f"{page_name}.js"
    W.sub_raw(page_js, f'"path": "{old_path}"', f'"path": "{new_path}"', 1)


OPERATIONS: tuple[Operation, ...] = (
    Operation("create_object", _choices_create_object, _apply_create_object),
    Operation("delete_item", _choices_delete_item, _apply_delete_item),
    Operation("restore_object", _choices_restore_object, _apply_restore_object),
    Operation("rename_object", _choices_rename_object, _apply_rename_object),
    Operation("move_object", _choices_move_object, _apply_move_object),
    Operation("new_uid", _choices_new_uid, _apply_new_uid),
    Operation("new_parent", _choices_new_parent, _apply_new_parent),
    Operation("add_layer", _choices_add_layer, _apply_add_layer),
    Operation("drop_layer", _choices_drop_layer, _apply_drop_layer),
    Operation("edit_column", _choices_edit_column, _apply_edit_column),
    Operation("edit_text", _choices_edit_text, _apply_edit_text),
    Operation("add_csharp_new_file", _choices_add_csharp_new_file, _apply_add_csharp_new_file),
    Operation("add_csharp_existing_file", _choices_add_csharp_existing_file, _apply_add_csharp_existing_file),
    Operation("pull_package", _choices_pull_package, _apply_pull_package),
    Operation("another_culture", _choices_another_culture, _apply_another_culture),
    Operation("project_settings", _choices_project_settings, _apply_project_settings),
    Operation("package_descriptor_only", _choices_package_descriptor_only, _apply_package_descriptor_only),
    Operation("package_arrives", _choices_package_arrives, _apply_package_arrives),
    Operation("package_goes", _choices_package_goes, _apply_package_goes),
    Operation("empty_folder", _choices_empty_folder, _apply_empty_folder),
    Operation("fetched_base", _choices_fetched_base, _apply_fetched_base),
    Operation("page_attribute", _choices_page_attribute, _apply_page_attribute),
)
OP_BY_NAME: dict[str, Operation] = {op.name: op for op in OPERATIONS}


def step_possible(ws: Path, step: tuple[str, tuple]) -> bool:
    """True when `step = (op_name, operands)` is valid on the current workspace files on disk."""
    op_name, operands = step
    return operands in OP_BY_NAME[op_name].choices(ws)


def apply_step(ws: Path, step: tuple[str, tuple], origin: Path) -> None:
    """Apply one stored step `(op_name, operands)` to `ws`."""
    op_name, operands = step
    OP_BY_NAME[op_name].apply(ws, operands, origin)


def generate_sequence(seed: int, steps: int, origin: Path, work_ws: Path) -> tuple[tuple[str, tuple], ...]:
    """Generate a deterministic `steps`-step sequence from `seed` by choosing only disk-valid operations."""
    rng = random.Random(seed)
    shutil.copytree(origin, work_ws, ignore=shutil.ignore_patterns(".creatio-index"))
    seq: list[tuple[str, tuple]] = []
    for _ in range(steps):
        with _disk_cache(work_ws):
            available = [(op, opts) for op in OPERATIONS if (opts := op.choices(work_ws))]
        if not available:
            break
        op, opts = rng.choice(available)
        operands = rng.choice(opts)
        op.apply(work_ws, operands, origin)
        seq.append((op.name, operands))
    return tuple(seq)


def plans_digest(plans: dict[int, tuple[tuple[str, tuple], ...]]) -> str:
    """Stable SHA-256 digest of generated `(seed, sequence)` plans so interpreter or filesystem drift is caught at once."""
    payload = [[seed, [[op, list(args)] for op, args in plans[seed]]] for seed in sorted(plans)]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def is_sequence_valid(seq: tuple[tuple[str, tuple], ...], origin: Path, scratch_dir: Path) -> bool:
    """True when every step of `seq` is possible on disk in order starting from `origin` (never touches the index)."""
    if not seq:
        return True
    if len(seq) == 1:
        with _disk_cache(origin):
            return step_possible(origin, seq[0])
    if scratch_dir.exists():
        shutil.rmtree(scratch_dir)
    shutil.copytree(origin, scratch_dir, ignore=shutil.ignore_patterns(".creatio-index"))
    try:
        for idx, step in enumerate(seq):
            with _disk_cache(scratch_dir):
                if not step_possible(scratch_dir, step):
                    return False
            if idx + 1 < len(seq):
                apply_step(scratch_dir, step, origin)
        return True
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)


def shrink(
    seq: tuple,
    is_valid: Callable[[tuple], bool],
    reproduces: Callable[[tuple], bool],
    *,
    max_checks: int = 4096,
) -> tuple:
    """Find a shortest valid subsequence reproducing the target fact (exact for the first `max_checks` shorter sequences,
    and 1-minimal so no single step can go)."""
    n = len(seq)
    if n <= 1:
        return seq

    checked = 0

    def check_length(length: int) -> tuple | None:
        nonlocal checked
        with_last = (c + (n - 1,) for c in itertools.combinations(range(n - 1), length - 1))
        without_last = itertools.combinations(range(n - 1), length)
        for indices in itertools.chain(with_last, without_last):
            if checked >= max_checks:
                return None
            checked += 1
            sub = tuple(seq[i] for i in indices)
            if is_valid(sub) and reproduces(sub):
                return sub
        return None

    # 1. Exact check for lengths 1 and 2 first (fast, heavily cached, catches almost all findings).
    for length in range(1, min(3, n)):
        hit = check_length(length)
        if hit is not None:
            return hit
        if checked >= max_checks:
            break

    # 2. Fast upper bound via greedy single-step deletion until no single step can go (1-minimal).
    cur = seq
    min_greedy = 3 if checked < max_checks else 1
    while len(cur) > min_greedy:
        dropped = False
        order = (*range(len(cur) - 2, -1, -1), len(cur) - 1)
        for i in order:
            sub = cur[:i] + cur[i + 1:]
            if is_valid(sub) and reproduces(sub):
                cur = sub
                dropped = True
                break
        if not dropped:
            break

    # 3. Exact search strictly below len(cur) within the remaining `max_checks` budget.
    for length in range(3, len(cur)):
        if checked >= max_checks:
            break
        hit = check_length(length)
        if hit is not None:
            return hit

    return cur
