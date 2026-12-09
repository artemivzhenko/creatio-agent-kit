#!/usr/bin/env python3
"""Data bindings stored in a package: rows of a table the package installs (library: ../creatio_schemas/data).

    python data.py inspect    <package> <Binding>
    python data.py validate   <package> <Binding>
    python data.py rows       <package> <Binding> [--limit 20] [--culture en-US]
    python data.py new        <package> <Binding> --table UsrOrderStatus [--key Id] [--columns Name,Description]
                              [--cultures en-US,ru-RU] [--rows rows.json] [--env dev] [--dry-run]
    python data.py lookup-register <package> <Object> [--caption ..] [--page <PageSchema>] [--cultures en-US] [--dry-run]
    python data.py rights     <package> <Object> --role "All employees" [--role ..] [--read] [--append] [--edit] [--delete] [--env dev] [--dry-run]
    python data.py section    <package> --entity UsrOrder --caption en-US="Orders" [--list-page UsrOrder_ListPage] [--form-page UsrOrder_FormPage]
                              [--workplace en-US="Orders" --roles "System administrators" | --existing-workplace <NameOrGuid>]
                              [--icon <file.svg>] [--env dev] [--ids <json>] [--dry-run]
    python data.py sysop      <package> <binding> --role "All employees" [--role ..] --operation CanUseODataService [--operation ..] [--env dev] [--dry-run]
    python data.py proc-rights <package> <binding> --process UsrOrder_Process --role "Order managers" [--role ..] [--run] [--env dev] [--dry-run]
    python data.py set        <package> <Binding> <key> <Column> <value> [--culture ru-RU]
    python data.py add-row    <package> <Binding> Column=value ...           (prints the new row's key)
    python data.py remove-row <package> <Binding> <key>
    python data.py duplicates <Object> <Column> -e <env> | --project <project.json>
                              [--normalize trim,lower,digits] [--lookup] [--where "<OData filter>"] [--limit 40] [--json]

A row's key is the value of its key column (several key columns: joined by "|"). "null" is a null
value; a lookup takes the record's UId. A localised column (Name, Description of a lookup) lives in
Localization/data.<culture>.json: `set` needs --culture for it, `add-row Name=x` writes x to every
culture. `new` without --columns binds every column of the table but CreatedOn, CreatedBy, ModifiedOn, ModifiedBy and ProcessListeners;
--columns narrows it. `new` binds an object of the workspace (column UIds come from it) or a platform table
(Lookup, SysEntitySchemaOperationRight, SysSettings, SysModule ...: --env reads it from the site,
else data/assets/platform_bindings.json); rows.json is a list of {Column: value} objects. Writing commands accept --dry-run. `clio push-pkg` installs the rows.

`lookup-register` writes the binding `Lookup_<Object>` the designer writes when "register in lookups" is ticked: one row of the platform
`Lookup` table (Name and Description per culture, `SysEntitySchemaUId` the object's UId, `SysPageSchemaUId` the page's or null). `rights` writes
(or, when the binding exists, adds the role's row to) `SysEntitySchemaOperationRight_<Object>`: one `SysEntitySchemaOperationRight` row per role with
CanRead/CanAppend/CanEdit/CanDelete and the next Position. A role is a GUID, a stock group name (All employees, All portal users, System administrators)
or, with --env, the name of a SysAdminUnit on the site.

`sysop` writes (or, when the binding exists, adds rows to) the binding `<binding>` (name it `SysAdminOperationGrantee_<Code>`): one `SysAdminOperationGrantee`
row per role and operation with CanExecute true - the system operation granted to the role ("Access to OData" is `CanUseODataService`). An operation is
a code of the stock list (creatio_schemas/entity/assets/stock_operations_<version>.json), a GUID, or - with --env - a code read from the site; an
unknown code stops with the closest stock codes. A row with CanExecute false is an explicit deny, so the verb never writes one.

`proc-rights` writes (or adds rows to) the binding `<binding>` (name it `SysProcessSchemaOperationRight_<Process>`): one `SysProcessSchemaOperationRight` row per role -
the role may run the process (`--run` writes CanExecute true, without it false, which the platform treats as "no row"). The process is a name of the workspace or a
UId. Starting a process needs either this row or the system operation `CanRunBusinessProcesses`, so a restriction also needs that operation taken
from All employees (platform fact P-9.x); roles as in `rights`.

`duplicates` reads the environment over OData (library: ../creatio_schemas/environment) and groups
the records by the normalised value of the column: one line per group of two or more
(`<value>  N records  ids: ...`), then the count of groups and of records in them; exit 1 when
there are any. `--normalize` is a comma list of trim (default), lower, digits (keeps 0-9 only, for
phones); `--lookup` groups the Name of the referenced record (`$expand`); `--where` narrows the
records. Nothing is written.
"""

import base64
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from creatio_schemas.cli import CommandLine, parse_assignments  # noqa: E402
from creatio_schemas.data import DataBinding  # noqa: E402
from creatio_schemas.data.grants import STOCK_ROLES, role_id, write_process_rights  # noqa: E402
from creatio_schemas.data.section import SectionBindings  # noqa: E402
from creatio_schemas.entity.catalog import ASSETS  # noqa: E402
from creatio_schemas.environment import open_environment  # noqa: E402
from creatio_schemas.files import is_uid, new_uid  # noqa: E402
from creatio_schemas.records import quote  # noqa: E402
from creatio_schemas.workspace import Workspace  # noqa: E402
from objects.objects import preview_creation  # noqa: E402


def validate(b, a):
    problems = b.validate()
    print("\n".join(problems) if problems else "ok")
    return 1 if b.errors() else 0


def rows(b, a):
    out = b.rows(a.culture)
    for r in out[:a.limit]:
        print(b.key_of(r) + "  " + "  ".join(f"{n}={json.dumps(v, ensure_ascii=False)}" for n, v in r.items() if n not in b.key_columns))
    if len(out) > a.limit:
        print(f"... {len(out) - a.limit} more")


PAGE = 500
NORMALIZERS = {"trim": str.strip, "lower": str.lower, "digits": lambda s: "".join(c for c in s if c.isdigit())}


def normalize(value, steps: list[str]) -> str:
    text = "" if value is None else str(value)
    for step in steps:
        text = NORMALIZERS[step](text)
    return text


def read_records(env, obj: str, column: str, lookup: bool, where: str | None) -> list[tuple[str, object]]:
    """(Id, value) of every record, paged; a lookup column yields the Name of the referenced record."""
    select, expand = (["Id", column + "Id"], f"{column}($select=Name)") if lookup else (["Id", column], None)
    out, skip = [], 0
    while True:
        page = env.odata(obj, select, where, PAGE, "Id", skip, expand)
        for r in page:
            out.append((r["Id"], (r.get(column) or {}).get("Name") if lookup else r.get(column)))
        if len(page) < PAGE:
            return out
        skip += PAGE


def group_duplicates(records, steps: list[str]) -> list[dict]:
    groups: dict[str, dict] = {}
    for id_, value in records:
        key = normalize(value, steps)
        groups.setdefault(key, {"value": value, "ids": []})["ids"].append(id_)
    out = [{"value": g["value"], "count": len(g["ids"]), "ids": g["ids"]} for g in groups.values() if len(g["ids"]) > 1]
    return sorted(out, key=lambda g: (-g["count"], str(g["value"])))


def duplicates(env, a):
    steps = [s for s in a.normalize.split(",") if s]
    unknown = [s for s in steps if s not in NORMALIZERS]
    if unknown:
        raise ValueError(f"unknown --normalize step(s) {', '.join(unknown)}; known: {', '.join(NORMALIZERS)}")
    groups = group_duplicates(read_records(env, a.object, a.column, a.lookup, a.where), steps)
    records = sum(g["count"] for g in groups)
    if a.json:
        print(json.dumps({"object": a.object, "column": a.column, "normalize": steps, "groups": groups,
                          "groups_count": len(groups), "records": records}, ensure_ascii=False, indent=2))
    else:
        for g in groups[:a.limit]:
            ids = ", ".join(g["ids"][:10]) + (f" +{len(g['ids']) - 10} more" if len(g["ids"]) > 10 else "")
            print(f"{json.dumps(g['value'], ensure_ascii=False)}  {g['count']} records  ids: {ids}")
        if len(groups) > a.limit:
            print(f"... {len(groups) - a.limit} more groups")
        print(f"{len(groups)} duplicate groups, {records} records in them ({a.object}.{a.column}, normalize: {','.join(steps) or 'none'})")
    return 1 if groups else 0


def new(_, a):
    package = Path(a.package)
    data = json.loads(Path(a.rows).read_text(encoding="utf-8-sig")) if a.rows else []

    def create(target):
        return DataBinding.create(target, a.binding, a.table, a.key.split(","), data, a.cultures.split(","),
                                  [n for n in a.columns.split(",") if n], a.env, all_columns=not a.columns)

    if a.dry_run:
        return preview_creation(package, create)
    print(create(package).describe())


def lookup_register(_, a):
    package = Path(a.package)
    obj = Workspace(package).uid_of(a.binding, "EntitySchemaManager")
    page = Workspace(package).uid_of(a.page, "ClientUnitSchemaManager") if a.page else "null"
    row = {"Name": a.caption or a.binding, "Description": "", "SysEntitySchemaUId": obj, "SysPageSchemaUId": page}

    def create(target):
        binding = DataBinding.create(target, f"Lookup_{a.binding}", "Lookup", ["Id"], [row], a.cultures.split(","),
                                     ["Description", "Name", "SysEntitySchemaUId", "SysPageSchemaUId"], by_uid=True)
        for f in binding.loc.values():  # the designer writes Name before Description in the localisation rows
            for r in f.obj["PackageData"]:
                r["Row"].sort(key=lambda c: ("Id", "Name", "Description").index(c["ColumnName"]))
        binding.save()
        return binding

    if a.dry_run:
        return preview_creation(package, create)
    print(create(package).describe())


def rights(_, a):
    package = Path(a.package)
    subject = Workspace(package).uid_of(a.binding, "EntitySchemaManager")
    env = open_environment(a.env) if a.env else None
    roles = [role_id(r, env) for r in a.role]
    name = f"SysEntitySchemaOperationRight_{a.binding}"
    flags = {"CanRead": a.read, "CanAppend": a.append, "CanEdit": a.edit, "CanDelete": a.delete}

    def create(target):
        if (target / "Data" / name).is_dir():
            binding = DataBinding(target, name)
        else:
            binding = DataBinding.create(target, name, "SysEntitySchemaOperationRight", ["SubjectSchemaUId", "SysAdminUnit"], [],
                                         columns=["CanAppend", "CanDelete", "CanEdit", "CanRead", "Position", "Id"], by_uid=True, force_update=True)
        for uid, label in roles:
            binding.add_row({"SubjectSchemaUId": subject, "SysAdminUnit": (uid, label), "Id": new_uid(), "Position": str(len(binding.data.obj["PackageData"])),
                                   **{k: str(v).lower() for k, v in flags.items()}})
        binding.save()
        return binding

    if a.dry_run:
        return preview_creation(package, create)
    print(create(package).describe())


def section(_, a):
    package = Path(a.package)
    ws = Workspace(package)
    entity = next((s for s in ws.find(a.entity, "EntitySchemaManager")
                   if s["dir"].parent.parent.resolve() == package.resolve()), None)
    if not entity:
        raise ValueError(f"object schema {a.entity!r} is missing from the package")
    code = entity["name"]
    caption = a.caption.partition("=")[2] if "=" in a.caption else a.caption
    if not caption.strip():
        raise ValueError("--caption needs a section caption")
    translations = parse_assignments(a.workplace) if a.workplace else {}
    if a.roles is not None and not translations:
        raise ValueError("--roles requires --workplace")
    env = open_environment(a.env) if a.env else None
    roles = {}
    for role in (r.strip() for r in (a.roles or "").split(",") if r.strip()):
        try:
            role_uid, label = role_id(role, env)
        except ValueError as exc:
            raise ValueError(f"{exc}; stock candidates: {', '.join(STOCK_ROLES)}") from None
        roles[role_uid] = label

    def page(name: str | None, suffix: str) -> str:
        conventional = f"{code}_{suffix}"
        if not name and not ws.find(conventional, "ClientUnitSchemaManager"):
            return "null"
        return ws.uid_of(name or conventional, "ClientUnitSchemaManager")

    list_uid = page(a.list_page, "ListPage")
    form_uid = page(a.form_page, "FormPage")
    workplace_id = a.existing_workplace
    workplace_caption = workplace_id or ""
    if workplace_id and not is_uid(workplace_id):
        if env is None:
            raise ValueError("--existing-workplace needs a GUID or --env for a name")
        found = env.sql('select "Id", "Name" from "SysWorkplace" where "Name" = ' + quote(workplace_id))
        if len(found) != 1:
            raise ValueError(f"workplace {workplace_id!r}: {len(found)} matches")
        workplace_id, workplace_caption = found[0]["Id"], found[0]["Name"]

    ids = json.loads(Path(a.ids).read_text(encoding="utf-8-sig")) if a.ids else {}
    if not isinstance(ids, dict) or any(not isinstance(v, dict) for v in ids.values()):
        raise ValueError("--ids needs a JSON object keyed by binding name")
    bindings = SectionBindings(package, ids)
    image = ("null", "")
    if a.icon:
        icon = Path(a.icon)
        if icon.suffix.lower() != ".svg":
            raise ValueError("--icon needs an SVG file")
        image_id = bindings.add("SysImage", f"SectionIcon_{code}", [{
            "Data": base64.b64encode(icon.read_bytes()).decode("ascii"), "MimeType": "image/svg+xml",
            "Name": f"SectionIcon_{code}.svg",
        }])
        image = (image_id, icon.name)
    entity_id = bindings.add("SysModuleEntity", code, [{"SysEntitySchemaUId": entity["base"], "TypeColumnUId": "null"}])
    section_id = bindings.add("SysModule", code, [{
        "SysModuleEntity": (entity_id, "null"), "Image16": "", "Image20": "",
        "FolderMode": ("b659d704-3955-e011-981f-00155d043204", "Include record in multiple folders"),
        "GlobalSearchAvailable": True, "HasAnalytics": False, "HasActions": False, "HasRecent": False,
        "Code": code, "HelpContextId": "", "Attribute": "", "SysPageSchemaUId": "null",
        "CardSchemaUId": form_uid, "SectionSchemaUId": list_uid,
        "SectionModuleSchemaUId": "12244568-6d4f-f201-ed26-ac3913021080",
        "CardModuleUId": "c3382be3-6619-9256-2260-93d87cf0d9b5", "TypeColumnValue": "null",
        "Image32": image, "Logo": ("null", ""), "SysModuleVisa": ("null", "null"), "IsSystem": False,
        "Type": 0, "IconBackground": "#4F43C2", "Caption": caption, "Description": "", "ModuleHeader": "",
        "MobileSectionSchemaUId": "null",
    }])
    if translations:
        workplace_caption = translations.get("en-US") or next(iter(translations.values()))
        workplace_suffix = re.sub(r"[^A-Za-z0-9_]", "", workplace_caption) or code
        workplace_id = bindings.add("SysWorkplace", workplace_suffix, [{
            "SysApplicationClientType": ("195785b4-f55a-4e72-ace3-6480b54c8fa5", "Web"),
            "LoaderId": "3707a058-e6a8-4d2c-99cc-d01d9e6b70c6", "Position": 0, "HomePageUId": "null",
            "Type": ("000a9225-728b-4778-a951-c42439ffe024", "General"),
        }], cultures=translations)
        if roles:
            bindings.add("SysAdminUnitInWorkplace", workplace_suffix, [
                {"SysAdminUnit": (uid, label), "SysWorkplace": (workplace_id, workplace_caption)}
                for uid, label in roles.items()
            ], match="SysAdminUnit")
    if workplace_id:
        bindings.add("SysModuleInWorkplace", code, [{
            "SysModule": (section_id, caption), "SysWorkplace": (workplace_id.lower(), workplace_caption), "Position": 0,
        }])
    if not a.dry_run:
        bindings.save()


def operation_id(operation: str, env) -> tuple[str, str]:
    """(SysAdminOperation Id, code) of a system operation given as a code of the stock list, a GUID or - with an environment - a code on the site."""
    ops = json.loads(sorted(ASSETS.glob("stock_operations_*.json"))[-1].read_text(encoding="utf-8"))["operations"]
    if operation in ops:
        return ops[operation].lower(), operation
    if is_uid(operation):
        return operation.lower(), operation
    if env is not None:
        found = env.sql("select \"Id\", \"Code\" from \"SysAdminOperation\" where \"Code\" = '" + operation.replace("'", "''") + "'")
        if len(found) == 1:
            return found[0]["Id"].lower(), found[0]["Code"]
    near = difflib.get_close_matches(operation, ops, n=6, cutoff=0.4) or sorted(ops)[:6]
    raise ValueError(f"operation {operation!r}: not a stock code ({len(ops)} known, closest: {', '.join(near)}), not a GUID" + ("" if env else "; --env looks it up on the site"))


def sysop(_, a):
    package = Path(a.package)
    env = open_environment(a.env) if a.env else None
    roles = [role_id(r, env) for r in a.role]
    operations = [operation_id(o, env) for o in a.operation]

    def create(target):
        if (target / "Data" / a.binding).is_dir():
            binding = DataBinding(target, a.binding)
        else:
            binding = DataBinding.create(target, a.binding, "SysAdminOperationGrantee", ["SysAdminOperation", "SysAdminUnit"], [],
                                         columns=["CanExecute", "Position", "Id"], by_uid=True, force_update=True)
        for op_uid, code in operations:
            for uid, label in roles:
                binding.add_row({"SysAdminOperation": (op_uid, code), "SysAdminUnit": (uid, label), "Id": new_uid(), "Position": "0", "CanExecute": "true"})
        binding.save()
        return binding

    if a.dry_run:
        return preview_creation(package, create)
    print(create(package).describe())


def proc_rights(_, a):
    package = Path(a.package)
    process = Workspace(package).uid_of(a.process, "ProcessSchemaManager")
    roles = [role_id(r, open_environment(a.env) if a.env else None) for r in a.role]

    def create(target):
        return write_process_rights(target, a.binding, process, roles, a.run)

    if a.dry_run:
        return preview_creation(package, create)
    print(create(package).describe())


def build() -> CommandLine:
    c = CommandLine(__doc__, "binding")
    c.command("inspect", lambda b, a: print(b.describe()), "bound table, row count, columns, problems")
    c.command("validate", validate, "problems; exit code 1 on errors")
    p = c.command("rows", rows, "the rows, one line each, key first")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--culture", help="localised columns in this culture only")
    p = c.command("new", new, "a binding of an object of the workspace or a platform table")
    p.add_argument("--dry-run", action="store_true", help="print the diff, write nothing")
    p.add_argument("--table", required=True)
    p.add_argument("--env", help="a platform table: read its columns from this environment (else the bundled catalog)")
    p.add_argument("--key", default="Id", help="key columns, comma-separated")
    p.add_argument("--columns", default="", help="only these columns besides the key (default: every column of the table but CreatedOn/CreatedBy/ModifiedOn/ModifiedBy/ProcessListeners); the rows add theirs")
    p.add_argument("--cultures", default="en-US")
    p.add_argument("--rows", help="a JSON file: [{Column: value}, ...]")
    p = c.command("lookup-register", lookup_register, "register an object in the Lookups section: the Lookup_<Object> binding")
    p.add_argument("--dry-run", action="store_true", help="print the diff, write nothing")
    p.add_argument("--caption", help="the lookup's name in the section (default: the object name)")
    p.add_argument("--page", help="the lookup's page schema (default: none)")
    p.add_argument("--cultures", default="en-US")
    p = c.command("rights", rights, "operation rights of an object for roles: the SysEntitySchemaOperationRight_<Object> binding")
    p.add_argument("--dry-run", action="store_true", help="print the diff, write nothing")
    p.add_argument("--role", action="append", required=True, help="a GUID, a stock group name or (with --env) a SysAdminUnit name; repeatable")
    for f in ("read", "append", "edit", "delete"):
        p.add_argument(f"--{f}", action="store_true")
    p.add_argument("--env", help="clio environment name: look a role up by name on the site")
    p = c.command("section", section, "bind a Freedom UI section and its workplace", target=False)
    p.add_argument("package")
    p.add_argument("--entity", required=True)
    p.add_argument("--caption", required=True)
    p.add_argument("--list-page")
    p.add_argument("--form-page")
    workplace = p.add_mutually_exclusive_group()
    workplace.add_argument("--workplace", action="append", metavar="CULTURE=NAME")
    workplace.add_argument("--existing-workplace")
    p.add_argument("--roles", help="comma-separated role names or GUIDs")
    p.add_argument("--icon", help="SVG file")
    p.add_argument("--env", help="clio environment for resolving role and workplace names")
    p.add_argument("--ids", help="JSON file with fixed binding and row IDs")
    p.add_argument("--dry-run", action="store_true", help="print the rows, write nothing")
    p = c.command("sysop", sysop, "a system operation granted to roles: the SysAdminOperationGrantee binding")
    p.add_argument("--dry-run", action="store_true", help="print the diff, write nothing")
    p.add_argument("--role", action="append", required=True, help="a GUID, a stock group name or (with --env) a SysAdminUnit name; repeatable")
    p.add_argument("--operation", action="append", required=True, help="a stock operation code (CanUseODataService), a GUID or (with --env) a code on the site; repeatable")
    p.add_argument("--env", help="clio environment name: look a role or an operation up on the site")
    p = c.command("proc-rights", proc_rights, "roles that may run a process: the SysProcessSchemaOperationRight binding")
    p.add_argument("--dry-run", action="store_true", help="print the diff, write nothing")
    p.add_argument("--process", required=True, help="a process schema of the workspace or its UId")
    p.add_argument("--role", action="append", required=True, help="a GUID, a stock group name or (with --env) a SysAdminUnit name; repeatable")
    p.add_argument("--run", action="store_true", help="the role may run the process (CanExecute true)")
    p.add_argument("--env", help="clio environment name: look a role up on the site")
    p = c.command("set", lambda b, a: b.set_value(a.key, a.column, a.value, a.culture), "one value of one row", writes=True)
    p.add_argument("key")
    p.add_argument("column")
    p.add_argument("value")
    p.add_argument("--culture")
    p = c.command("add-row", lambda b, a: print("add row", b.add_row(parse_assignments(a.values))), "a new row", writes=True)
    p.add_argument("values", nargs="+", metavar="Column=value")
    p = c.command("remove-row", lambda b, a: b.remove_row(a.key), "drop a row and its translations", writes=True)
    p.add_argument("key")
    p = c.command("duplicates", duplicates, "groups of records sharing a value on the environment; exit 1 when any", target=False)
    p.add_argument("object")
    p.add_argument("column")
    p.add_argument("-e", "--env", help="clio environment name")
    p.add_argument("--project", help="project.json with the environment")
    p.add_argument("--normalize", default="trim", help="comma list of trim, lower, digits (default: trim)")
    p.add_argument("--lookup", action="store_true", help="the column is a lookup: group the Name of the referenced record")
    p.add_argument("--where", help="an OData filter narrowing the records")
    p.add_argument("--limit", type=int, default=40)
    p.add_argument("--json", action="store_true")
    return c


def open_binding(a):
    if a.command == "duplicates":
        return open_environment(a.env, a.project)
    if a.command in ("new", "lookup-register", "rights", "sysop", "proc-rights", "section"):
        return None
    return DataBinding(Path(a.package), a.binding)


def main(argv=None) -> int:
    return build().run(sys.argv[1:] if argv is None else argv, open_binding)


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # S33-T09: a Cyrillic caption must not need PYTHONIOENCODING
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    sys.exit(main())
