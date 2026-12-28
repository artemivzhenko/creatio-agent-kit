"""The small synthetic workspace for the index oracle, built from toolkit fixtures with deterministic UIds.

Imports nothing from `crt_ep.infrastructure.index` or `crt_ep.infrastructure.legacy`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

PARITY = Path(__file__).resolve().parents[2] / "parity"
if str(PARITY) not in sys.path:
    sys.path.append(str(PARITY))

from workspaces import TOOLS  # noqa: E402

BASE_ENTITY_UID = "1bab9dcf-17d5-49f8-9536-8e0064f1dce0"
BASE_LOOKUP_UID = "11ab4bcb-9b23-4b6d-9c86-520fae925d75"
FORM_TEMPLATE_UID = "3b2e117f-8c6b-4ca5-80a2-7ebb497cddf9"
SHORT_TEXT_UID = "325a73b8-0f47-44a0-8412-7606f78003ac"
MEDIUM_TEXT_UID = "ddb3a1ee-07e8-4d62-b7a9-d0e618b00fbd"
INTEGER_UID = "6b6b74e2-820d-490e-a017-2b73d4ccf2b0"
LOOKUP_UID = "b295071f-7ea9-4e62-8d1a-919bf3732ff2"
GUID_UID = "23018567-a13c-4320-8687-fd6f9e3699bd"
ID_COL_UID = "ae0e45ca-c495-4fe7-a39d-3ab7278e1617"
NAME_COL_UID = "736c30a7-c0ec-4fa9-b034-2552b319b633"


def uid(key: str) -> str:
    """Deterministic lowercase GUID for any fixture element."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"crt-ep.oracle.{key}"))


def read_text_raw(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig")


def write_text_raw(path: Path, text: str, *, bom: bool = False) -> None:
    had_bom = path.is_file() and path.read_bytes().startswith(b"\xef\xbb\xbf")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((b"\xef\xbb\xbf" if (bom or had_bom) else b"") + text.encode("utf-8"))


def bump_mtime(path: Path, *, before_ns: int | None = None, delta_ns: int = 2_000_000_000) -> None:
    """Advance a file's mtime strictly so same-size edits are always detected by fast mode."""
    st = path.stat()
    floor = before_ns if before_ns is not None else st.st_mtime_ns
    if st.st_mtime_ns <= floor:
        os.utime(path, ns=(st.st_atime_ns, floor + delta_ns))


def sub_raw(path: Path, old: str, new: str, count: int = -1) -> None:
    text = read_text_raw(path)
    assert old in text, f"{old!r} not in {path}"
    before_ns = path.stat().st_mtime_ns
    write_text_raw(path, text.replace(old, new, count))
    bump_mtime(path, before_ns=before_ns)


def resource_xml(culture: str, items: dict[str, str]) -> str:
    body = "".join(f'\n\t\t\t<Item Name="{k}" Value="{v}" />' for k, v in items.items())
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<Resources Culture="{culture}">\n'
        '\t<Group Type="String">'
        f"{body}\n"
        "\t</Group>\n"
        "</Resources>\n"
    )


def create_package(ws: Path, name: str, depends: list[str] = (), version: str = "8.2.3") -> Path:
    pkg = ws / "packages" / name
    (pkg / "Schemas").mkdir(parents=True, exist_ok=True)
    desc = {
        "Descriptor": {
            "UId": uid(f"pkg:{name}"),
            "Name": name,
            "PackageVersion": version,
            "Maintainer": "Customer",
            "ModifiedOnUtc": "/Date(1796900104000)/",
            "DependsOn": [{"UId": uid(f"pkg:{dep}"), "Name": dep, "PackageVersion": version} for dep in depends],
        }
    }
    write_text_raw(pkg / "descriptor.json", json.dumps(desc, indent=2))
    return pkg


def set_pkg_descriptor(pkg: Path, **updates) -> None:
    path = pkg / "descriptor.json"
    data = json.loads(read_text_raw(path))
    data["Descriptor"].update(updates)
    before_ns = path.stat().st_mtime_ns
    write_text_raw(path, json.dumps(data, indent=2))
    bump_mtime(path, before_ns=before_ns)


def _column(name: str, schema_uid: str, pkg_uid: str, dtype: str = SHORT_TEXT_UID, ref_uid: str | None = None,
            col_uid: str | None = None) -> dict:
    col = {
        "UId": col_uid or uid(f"col:{schema_uid}:{name}"),
        "A2": name,
        "A3": schema_uid,
        "A4": schema_uid,
        "A5": pkg_uid,
        "S2": dtype,
    }
    if ref_uid:
        col["S4"] = ref_uid
    return col


def create_object(pkg: Path, name: str, caption: str, *, parent_name: str = "BaseEntity",
                  parent_uid: str = BASE_ENTITY_UID, columns: list[tuple] = (),
                  schema_uid: str | None = None, with_resources: bool = True,
                  extra_cultures: dict[str, dict[str, str]] | None = None) -> str:
    """Write a complete EntitySchema folder (diff metadata, as Creatio writes it) and optional resource files."""
    pkg_uid = json.loads(read_text_raw(pkg / "descriptor.json"))["Descriptor"]["UId"]
    suid = schema_uid or uid(f"schema:{pkg.name}:{name}")
    folder = pkg / "Schemas" / name
    folder.mkdir(parents=True, exist_ok=True)
    parent_entry = {"UId": parent_uid, "Name": parent_name} if parent_name else {"UId": parent_uid}
    desc = {
        "Descriptor": {
            "UId": suid,
            "Name": name,
            "ModifiedOnUtc": "/Date(1796900104000)/",
            "Parent": parent_entry,
            "ManagerName": "EntitySchemaManager",
            "Caption": caption,
            "DependsOn": [],
        }
    }
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    d2 = []
    for spec in columns:
        cname, dtype = spec[0], spec[1]
        ref_uid = spec[2] if len(spec) > 2 else None
        cuid = spec[3] if len(spec) > 3 else None
        d2.append(_column(cname, suid, pkg_uid, dtype, ref_uid, cuid))
    lines = [
        f'= MetaData.Schema.UId "{suid}"',
        f'= MetaData.Schema.A2 "{name}"',
        f'= MetaData.Schema.A5 "{pkg_uid}"',
        f'= MetaData.Schema.B6 "{pkg_uid}"',
        '= MetaData.Schema.B8 "8.2.3.1351"',
        f'= MetaData.Schema.D8 "{parent_uid}"',
    ]
    for col in d2:
        lines.append("+ MetaData.Schema.D2 " + json.dumps(col, indent=2))
    write_text_raw(folder / "metadata.json", "\n".join(lines) + "\n")
    write_text_raw(folder / "properties.json", json.dumps({"Properties": {"CreatedInVersion": "8.2.3.1351"}}, indent=2))
    if with_resources:
        res_dir = pkg / "Resources" / f"{name}.Entity"
        items = {"Caption": caption} | {f"Columns.{c['A2']}.Caption": c["A2"] for c in d2}
        write_text_raw(res_dir / "resource.en-US.xml", resource_xml("en-US", items))
        for culture, citems in (extra_cultures or {}).items():
            write_text_raw(res_dir / f"resource.{culture}.xml", resource_xml(culture, citems))
    return suid


def create_replacing_object(pkg: Path, name: str, base_uid: str, caption: str, *,
                            columns: list[tuple] = (), schema_uid: str | None = None) -> str:
    """Write a replacing EntitySchema layer (diff metadata) in `pkg`."""
    pkg_uid = json.loads(read_text_raw(pkg / "descriptor.json"))["Descriptor"]["UId"]
    suid = schema_uid or uid(f"layer:{pkg.name}:{name}")
    folder = pkg / "Schemas" / name
    folder.mkdir(parents=True, exist_ok=True)
    desc = {
        "Descriptor": {
            "UId": suid,
            "Name": name,
            "ModifiedOnUtc": "/Date(1796900104000)/",
            "Parent": {"UId": base_uid, "Name": name},
            "ExtendParent": True,
            "ManagerName": "EntitySchemaManager",
            "Caption": caption,
            "DependsOn": [],
        }
    }
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    lines = [
        f'= MetaData.Schema.UId "{suid}"',
        f'= MetaData.Schema.A5 "{pkg_uid}"',
        f'= MetaData.Schema.B6 "{pkg_uid}"',
    ]
    for spec in columns:
        cname, dtype = spec[0], spec[1]
        ref_uid = spec[2] if len(spec) > 2 else None
        col = _column(cname, suid, pkg_uid, dtype, ref_uid)
        lines.append("+ MetaData.Schema.D2 " + json.dumps(col, indent=2))
    write_text_raw(folder / "metadata.json", "\n".join(lines) + "\n")
    write_text_raw(folder / "properties.json", json.dumps({"Properties": {"CreatedInVersion": "8.2.3.1351"}}, indent=2))
    res_dir = pkg / "Resources" / f"{name}.Entity"
    items = {"Caption": caption} | {f"Columns.{spec[0]}.Caption": spec[0] for spec in columns}
    write_text_raw(res_dir / "resource.en-US.xml", resource_xml("en-US", items))
    return suid


def create_page(pkg: Path, name: str, caption: str, *, parent_name: str, parent_uid: str,
                js_body: str, schema_uid: str | None = None) -> str:
    """Write a Freedom UI page schema."""
    pkg_uid = json.loads(read_text_raw(pkg / "descriptor.json"))["Descriptor"]["UId"]
    suid = schema_uid or uid(f"page:{pkg.name}:{name}")
    folder = pkg / "Schemas" / name
    folder.mkdir(parents=True, exist_ok=True)
    desc = {
        "Descriptor": {
            "UId": suid,
            "Name": name,
            "ModifiedOnUtc": "/Date(1796900104000)/",
            "Parent": {"UId": parent_uid, "Name": parent_name},
            "ManagerName": "ClientUnitSchemaManager",
            "Caption": caption,
            "DependsOn": [],
        }
    }
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    meta = {
        "MetaData": {
            "Schema": {
                "ManagerName": "ClientUnitSchemaManager",
                "UId": suid,
                "A2": name,
                "A5": pkg_uid,
                "B1": [],
                "B2": [],
                "B3": [],
                "B6": pkg_uid,
                "B8": "8.2.3.1351",
                "HD1": parent_uid,
                "HD4": 1,
                "HD6": "define('{0}Structure', ['{0}Resources'], function(resources) {{return {{schemaUId:'{1}',schemaName:'{0}',parentSchemaUId:'{2}'}};}});",
            }
        }
    }
    write_text_raw(folder / "metadata.json", json.dumps(meta, indent=2))
    write_text_raw(folder / f"{name}.js", js_body)
    res_dir = pkg / "Resources" / f"{name}.ClientUnit"
    write_text_raw(res_dir / "resource.en-US.xml", resource_xml("en-US", {"Caption": caption}))
    return suid


def create_page_rule(pkg: Path, name: str, target_uid: str, attr_name: str, action_target: str) -> str:
    """Adapt the rules toolkit fixture for a Freedom page rule targeting `target_uid`."""
    fixture = TOOLS / "rules" / "tests" / "fixtures" / "UsrPkg" / "Schemas" / "UsrTests_FormPageBusinessRule"
    pkg_uid = json.loads(read_text_raw(pkg / "descriptor.json"))["Descriptor"]["UId"]
    suid = uid(f"rule:{pkg.name}:{name}")
    folder = pkg / "Schemas" / name
    folder.mkdir(parents=True, exist_ok=True)
    desc = json.loads(read_text_raw(fixture / "descriptor.json"))
    desc["Descriptor"] |= {"UId": suid, "Name": name, "Caption": f"{name} caption"}
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    meta = json.loads(read_text_raw(fixture / "metadata.json"))
    sch = meta["MetaData"]["Schema"]
    sch |= {"UId": suid, "A2": name, "A5": pkg_uid, "B6": pkg_uid, "AD1": target_uid}
    rule = sch["AD4"]["BRS1"][0]
    rule["BR1"][0]["BRC1"]["BGC2"][0]["BCO1"]["BRX1"] = attr_name
    rule["BR1"][0]["BRC2"][0]["BRA4"] = action_target
    rule["BR2"][0]["BRT1"] = attr_name
    sch["AD4"]["BRS1"] = [rule]
    write_text_raw(folder / "metadata.json", json.dumps(meta, indent=2))
    props = json.loads(read_text_raw(fixture / "properties.json"))
    props["Properties"]["TargetSchemaUId"] = target_uid
    write_text_raw(folder / "properties.json", json.dumps(props, indent=2))
    res_dir = pkg / "Resources" / f"{name}.Addon"
    write_text_raw(res_dir / "resource.en-US.xml", resource_xml("en-US", {"Caption": f"{name} caption"}))
    return suid


def create_process(pkg: Path, name: str, caption: str, *, entity_uid: str, col_uid: str, script_code: str) -> str:
    """Adapt the process toolkit fixture with a signal event on `entity_uid`/`col_uid` and a script task."""
    fixture = TOOLS / "process" / "tests" / "fixtures" / "UsrPkg" / "Schemas" / "UsrProcess_0d4c445"
    pkg_uid = json.loads(read_text_raw(pkg / "descriptor.json"))["Descriptor"]["UId"]
    suid = uid(f"proc:{pkg.name}:{name}")
    folder = pkg / "Schemas" / name
    folder.mkdir(parents=True, exist_ok=True)
    desc = json.loads(read_text_raw(fixture / "descriptor.json"))
    desc["Descriptor"] |= {"UId": suid, "Name": name, "Caption": caption}
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    meta = json.loads(read_text_raw(fixture / "metadata.json"))
    sch = meta["MetaData"]["Schema"]
    sch |= {"UId": suid, "A2": name, "A5": pkg_uid, "B6": pkg_uid}
    lane_uid = sch["BK3"][0]["UId"]
    elements = sch["BK4"]
    signal_el = {
        "BL1": "Terrasoft.Core.Process.ProcessSchemaStartSignalEvent",
        "UId": uid(f"proc:{name}:signal"),
        "A2": "StartSignal1",
        "A3": suid,
        "A4": suid,
        "A5": pkg_uid,
        "IL2": lane_uid,
        "BL3": "50;184",
        "BL7": "1129e72f-0e8c-445a-b2ea-463517e86395",
        "BL8": suid,
        "BN1": True,
        "BN2": "31;31",
        "BP2": [],
        "CL2": "FFFFFFFF",
        "DZ1": "",
        "DZ2": False,
        "DZ3": True,
        "DZ5": 2,
        "DZ11": True,
        "DZ12": json.dumps([col_uid]),
        "FC2": entity_uid,
    }
    script_el = {
        "BL1": "Terrasoft.Core.Process.ProcessSchemaScriptTask",
        "UId": uid(f"proc:{name}:script"),
        "A2": "ScriptTask1",
        "A3": suid,
        "A4": suid,
        "A5": pkg_uid,
        "IL2": lane_uid,
        "BL3": "200;172",
        "BL7": "0e490dda-e140-4441-b600-6f5c64d024df",
        "BL8": suid,
        "BN1": True,
        "BN2": "69;55",
        "BP2": [],
        "CL2": "FFFFFFFF",
        "CH1": script_code,
        "CH2": True,
    }
    sch["BK4"] = [signal_el, script_el] + [e for e in elements if e.get("BL1") != "Terrasoft.Core.Process.ProcessSchemaStartEvent"]
    write_text_raw(folder / "metadata.json", json.dumps(meta, indent=2))
    res_dir = pkg / "Resources" / f"{name}.Process"
    write_text_raw(res_dir / "resource.en-US.xml", resource_xml("en-US", {"Caption": caption}))
    return suid


def create_sql(pkg: Path, name: str, body: str, depends: list[tuple[str, str]] = ()) -> str:
    """Adapt the sqlscripts toolkit fixture for a SQL script."""
    fixture = TOOLS / "sqlscripts" / "tests" / "fixtures" / "UsrPkg" / "SqlScripts" / "UsrAShipmentViewPostgreSql"
    suid = uid(f"sql:{pkg.name}:{name}")
    folder = pkg / "SqlScripts" / name
    folder.mkdir(parents=True, exist_ok=True)
    desc = json.loads(read_text_raw(fixture / "descriptor.json"))
    desc["SqlScript"] |= {
        "UId": suid,
        "Name": name,
        "DependsOn": [{"UId": u, "Name": n} for n, u in depends],
    }
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    write_text_raw(folder / f"{name}.sql", body)
    return suid


def create_binding(pkg: Path, name: str, schema_name: str, schema_uid: str | None = None,
                   rows: list[tuple[str, str]] = (("row1", "New"), ("row2", "Done"))) -> str:
    """Adapt the data toolkit fixture for a lookup data binding."""
    fixture = TOOLS / "data" / "tests" / "fixtures" / "UsrPkg" / "Data" / "UsrStatus"
    buid = uid(f"data:{pkg.name}:{name}")
    folder = pkg / "Data" / name
    folder.mkdir(parents=True, exist_ok=True)
    desc = json.loads(read_text_raw(fixture / "descriptor.json"))
    desc["Descriptor"] |= {
        "UId": buid,
        "Name": name,
        "Schema": {"UId": schema_uid or uid(f"bind-schema:{schema_name}"), "Name": schema_name},
        "Columns": [
            {"ColumnUId": ID_COL_UID, "IsForceUpdate": False, "IsKey": True, "ColumnName": "Id", "DataTypeValueUId": GUID_UID},
            {"ColumnUId": NAME_COL_UID, "IsForceUpdate": False, "IsKey": False, "ColumnName": "Name", "DataTypeValueUId": MEDIUM_TEXT_UID},
        ],
    }
    write_text_raw(folder / "descriptor.json", json.dumps(desc, indent=2))
    pkg_data = {
        "PackageData": [
            {
                "Row": [
                    {"SchemaColumnUId": ID_COL_UID, "Value": uid(f"row:{name}:{key}")},
                    {"SchemaColumnUId": NAME_COL_UID, "Value": label},
                ]
            }
            for key, label in rows
        ]
    }
    write_text_raw(folder / "data.json", json.dumps(pkg_data, indent=2))
    return buid


def move_schema(src_pkg: Path, name: str, dst_pkg: Path, new_name: str | None = None) -> None:
    """Move `Schemas/<name>` and `Resources/<name>.*` raw, keeping UId."""
    new_name = new_name or name
    pairs = [(src_pkg / "Schemas" / name, dst_pkg / "Schemas" / new_name)]
    if (src_pkg / "Resources").is_dir():
        pairs += [
            (res, dst_pkg / "Resources" / (new_name + res.name[len(name):]))
            for res in sorted((src_pkg / "Resources").glob(f"{name}.*"))
        ]
    for src, dst in pairs:
        if not src.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
    folder = dst_pkg / "Schemas" / new_name
    for file in sorted(folder.glob(f"{name}.*")):
        file.rename(file.with_name(new_name + file.name[len(name):]))
    if new_name != name:
        for file in sorted(folder.rglob("*")):
            if file.is_file():
                text = re.sub(rf"\b{re.escape(name)}\b", new_name, read_text_raw(file))
                write_text_raw(file, text)
                bump_mtime(file)


def delete_schema(pkg: Path, name: str) -> None:
    """Delete `Schemas/<name>` and any `Resources/<name>.*` folders."""
    folder = pkg / "Schemas" / name
    if folder.is_dir():
        shutil.rmtree(folder)
    if (pkg / "Resources").is_dir():
        for res in sorted((pkg / "Resources").glob(f"{name}.*")):
            if res.is_dir():
                shutil.rmtree(res)


def change_uid(pkg: Path, name: str, new_uid: str) -> str:
    """Replace a schema's UId in place across its files and bump their mtimes."""
    folder = pkg / "Schemas" / name
    old_uid = json.loads(read_text_raw(folder / "descriptor.json"))["Descriptor"]["UId"]
    for file in sorted(folder.rglob("*")):
        if file.is_file():
            text = read_text_raw(file)
            if old_uid in text:
                write_text_raw(file, text.replace(old_uid, new_uid))
                bump_mtime(file)
    return old_uid


def build_small_workspace(target: Path) -> Path:
    """Build the oracle's small 3-package workspace (UsrBase, UsrNext, UsrThird)."""
    ws = Path(target)
    base = create_package(ws, "UsrBase")
    nxt = create_package(ws, "UsrNext", depends=["UsrBase"])
    third = create_package(ws, "UsrThird", depends=["UsrBase", "UsrNext"])

    status_uid = create_object(base, "UsrStatus", "Order status", parent_name="BaseLookup",
                               parent_uid=BASE_LOOKUP_UID, columns=[("UsrTag", SHORT_TEXT_UID)])
    code_col_uid = uid("col:UsrOrder:UsrCode")
    note_col_uid = uid("col:UsrOrder:UsrNote")
    order_uid = create_object(
        base, "UsrOrder", "Order",
        columns=[
            ("UsrCode", SHORT_TEXT_UID, None, code_col_uid),
            ("UsrNote", SHORT_TEXT_UID, None, note_col_uid),
            ("UsrAmount", INTEGER_UID),
            ("UsrStatus", LOOKUP_UID, status_uid),
        ],
    )
    base_page_js = (
        'define("UsrOrder_BasePage", /**SCHEMA_DEPS*/[]/**SCHEMA_DEPS*/, function/**SCHEMA_ARGS*/()/**SCHEMA_ARGS*/ {\n'
        "\treturn {\n"
        '\t\tviewConfigDiff: /**SCHEMA_VIEW_CONFIG_DIFF*/[{"operation": "insert", "name": "UsrCode", "values": {"type": "crt.Input", "control": "$UsrCode"}}, '
        '{"operation": "insert", "name": "UsrAmount", "values": {"type": "crt.NumberInput", "control": "$UsrAmount"}}]/**SCHEMA_VIEW_CONFIG_DIFF*/,\n'
        '\t\tviewModelConfig: /**SCHEMA_VIEW_MODEL_CONFIG*/{"attributes": {"UsrCode": {"modelConfig": {"path": "PDS.UsrCode"}}, '
        '"UsrNote": {"modelConfig": {"path": "PDS.UsrNote"}}, "UsrAmount": {"modelConfig": {"path": "PDS.UsrAmount"}}}}/**SCHEMA_VIEW_MODEL_CONFIG*/,\n'
        '\t\tmodelConfig: /**SCHEMA_MODEL_CONFIG*/{"dataSources": {"PDS": {"type": "crt.EntityDataSource", "config": {"entitySchemaName": "UsrOrder"}, "scope": "page"}}, '
        '"primaryDataSourceName": "PDS"}/**SCHEMA_MODEL_CONFIG*/,\n'
        "\t\thandlers: /**SCHEMA_HANDLERS*/[]/**SCHEMA_HANDLERS*/,\n"
        "\t\tconverters: /**SCHEMA_CONVERTERS*/{}/**SCHEMA_CONVERTERS*/,\n"
        "\t\tvalidators: /**SCHEMA_VALIDATORS*/{}/**SCHEMA_VALIDATORS*/\n"
        "\t};\n"
        "});\n"
    )
    base_page_uid = create_page(base, "UsrOrder_BasePage", "Order base page",
                                parent_name="PageWithTabsFreedomTemplate", parent_uid=FORM_TEMPLATE_UID,
                                js_body=base_page_js)
    form_page_js = (
        'define("UsrOrder_FormPage", /**SCHEMA_DEPS*/[]/**SCHEMA_DEPS*/, function/**SCHEMA_ARGS*/()/**SCHEMA_ARGS*/ {\n'
        "\treturn {\n"
        '\t\tviewConfigDiff: /**SCHEMA_VIEW_CONFIG_DIFF*/[{"operation": "insert", "name": "UsrNote", "values": {"type": "crt.Input", "control": "$UsrNote"}}]/**SCHEMA_VIEW_CONFIG_DIFF*/,\n'
        '\t\tviewModelConfigDiff: /**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/[{"operation": "merge", "path": ["attributes"], "values": {"UsrNote": {"modelConfig": {"path": "PDS.UsrNote"}}}}]/**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/,\n'
        "\t\tmodelConfigDiff: /**SCHEMA_MODEL_CONFIG_DIFF*/[]/**SCHEMA_MODEL_CONFIG_DIFF*/,\n"
        "\t\thandlers: /**SCHEMA_HANDLERS*/[]/**SCHEMA_HANDLERS*/,\n"
        "\t\tconverters: /**SCHEMA_CONVERTERS*/{}/**SCHEMA_CONVERTERS*/,\n"
        "\t\tvalidators: /**SCHEMA_VALIDATORS*/{}/**SCHEMA_VALIDATORS*/\n"
        "\t};\n"
        "});\n"
    )
    create_page(base, "UsrOrder_FormPage", "Order form page",
                parent_name="UsrOrder_BasePage", parent_uid=base_page_uid, js_body=form_page_js)
    create_page_rule(base, "UsrOrder_BasePageBusinessRule", base_page_uid, "UsrCode", "UsrAmount")
    write_text_raw(
        base / "Files" / "cs" / "UsrHelperA.cs",
        "namespace Usr\n{\n\tpublic class UsrHelperA\n\t{\n\t\tpublic int Ping() { return 1; }\n\t}\n}\n",
    )

    # UsrNext: replacing layer of UsrOrder, child object UsrOrderChild, process, SQL script, C# file #2
    create_replacing_object(nxt, "UsrOrder", order_uid, "Order", columns=[("UsrLayered", SHORT_TEXT_UID)])
    child_uid = create_object(
        nxt, "UsrOrderChild", "Order child",
        parent_name="UsrOrder", parent_uid=order_uid,
        columns=[("UsrChildCol", SHORT_TEXT_UID), ("UsrOrderRef", LOOKUP_UID, order_uid)],
    )
    create_process(
        nxt, "UsrOrder_Process", "Order process",
        entity_uid=order_uid, col_uid=code_col_uid,
        script_code='var p = new UsrHelperA().Ping();\nvar s = new Select(UserConnection).Column("UsrCode").Column("UsrLayered").From("UsrOrder") as Select;\nreturn true;',
    )
    create_sql(
        nxt, "UsrOrderViewSql",
        'create or replace view "UsrVwOrder" as\nselect o."Id", o."UsrCode", s."Name" from "UsrOrder" o join "UsrStatus" s on o."UsrStatusId" = s."Id";\n',
    )
    write_text_raw(
        nxt / "Files" / "cs" / "UsrHelperB.cs",
        'namespace Usr\n{\n\tpublic class UsrHelperB\n\t{\n\t\tpublic int Pong(UserConnection uc)\n\t\t{\n'
        '\t\t\tvar s = new Select(uc).Column("UsrCode").Column("UsrLayered").From("UsrOrder") as Select;\n'
        "\t\t\treturn 2;\n\t\t}\n\t}\n}\n",
    )

    # UsrThird: grandchild UsrOrderLeaf, data binding UsrStatusData, C# file #3
    create_object(
        third, "UsrOrderLeaf", "Order leaf",
        parent_name="UsrOrderChild", parent_uid=child_uid,
        columns=[("UsrLeafCol", SHORT_TEXT_UID)],
    )
    create_binding(third, "UsrStatusData", "UsrStatus", status_uid)
    write_text_raw(
        third / "Files" / "cs" / "UsrThirdReader.cs",
        'namespace Usr\n{\n\tpublic class UsrThirdReader\n\t{\n\t\tpublic int Run(UserConnection uc)\n\t\t{\n'
        '\t\t\tvar a = new Select(uc).Column("UsrCode").Column("UsrChildCol").From("UsrOrderChild") as Select;\n'
        '\t\t\tvar b = new Select(uc).Column("UsrCode").Column("UsrLeafCol").From("UsrOrderLeaf") as Select;\n'
        '\t\t\tvar c = new Select(uc).Column("UsrCode").From("UsrGhost") as Select;\n'
        "\t\t\treturn new UsrHelperA().Ping() + new UsrLateType().Go();\n\t\t}\n\t}\n}\n",
    )
    return ws
