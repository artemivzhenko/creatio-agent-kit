"""The index over workspaces on disk, with the current tree behind the bridge:  python tests/infrastructure/test_index.py  (crt-ep on PYTHONPATH)

Most of these came from the describe tests of the current tree with the module; parity compares the same answers."""

import json
import os
import random
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT.parent / "creatio-knowledge-base/no-code/tools"
sys.path.append(str(TOOLS))  # the bridge needs the current tree

from creatio_schemas.describe import index as old_index  # noqa: E402
from creatio_schemas.entity import EntitySchema  # noqa: E402
from creatio_schemas.page import PageSchema  # noqa: E402
from creatio_schemas.workspace import Workspace as OldWorkspace  # noqa: E402

from crt_ep.application.ports.kinds import Item  # noqa: E402
from crt_ep.infrastructure.files.files import UnreadableFile, read_text  # noqa: E402
from crt_ep.infrastructure.files.workspace import Workspace  # noqa: E402
from crt_ep.infrastructure.index import index, store  # noqa: E402
from crt_ep.infrastructure.index.index import Indexed, PackageIndex, QueryError, find_schema, find_text, index_workspace, lookups  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402

PAGES, RULES, PROCESSES, SCRIPTS, DATA, OBJECTS, CODE = (
    TOOLS / kit / "tests/fixtures/UsrPkg" for kit in ("pages", "rules", "process", "sqlscripts", "data", "objects", "describe"))
SAME = {"added": [], "changed": [], "removed": []}
HELLO = "\u041f\u0440\u0438\u0432\u0435\u0442"


@contextmanager
def workspace(**packages):
    """A workspace with these fixtures as its packages."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for name, source in packages.items():
            shutil.copytree(source, Path(temp) / "ws/packages" / name, ignore=shutil.ignore_patterns(".creatio-index"))
        yield Path(temp) / "ws"


def refreshed(package, **given):
    found = PackageIndex(package, kinds)
    return found, found.refresh(**given)


def rows(ws, *selects):
    connection = sqlite3.connect(ws / ".creatio-index" / store.STORE_NAME)
    try:
        return [connection.execute(select).fetchall() for select in selects]
    finally:
        connection.close()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())


def strings(culture, values):
    return f'<Resources Culture="{culture}">' + "".join(f'<Item Name="{key}" Value="{value}" />' for key, value in values.items()) + "</Resources>"


def bind(package, name, descriptor, **files):
    write(package / "Data" / name / "descriptor.json", json.dumps({"Descriptor": descriptor}))
    for file, content in files.items():
        write(package / "Data" / name / f"{file}.json", content if isinstance(content, (str, bytes)) else json.dumps({"PackageData": content}))


# ---------- the disk ----------

def test_the_index_follows_the_disk():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        first = index_workspace(ws, kinds, kinds)
        assert "UsrPkg: 5 schemas" in first and "+5 added" in first and (ws / ".creatio-index/crt-ep.sqlite").is_file()
        assert "up to date" in index_workspace(ws, kinds, kinds)
        shutil.copytree(RULES / "Schemas/UsrPkgBusinessRule", package / "Schemas/UsrPkgBusinessRule")  # as after a pull
        again = index_workspace(ws, kinds, kinds)
        assert "+1 added" in again and "UsrPkgBusinessRule" in again
        path = package / "Schemas/UsrOrder/metadata.json"
        path.write_bytes(path.read_bytes() + b" ")
        assert "~1 changed" in index_workspace(ws, kinds, kinds)
        where = find_schema(ws, kinds, "UsrPkg")
        assert "object in UsrPkg" in where and "Schemas/UsrPkg/metadata.json" in where and "UsrTests_FormPage (page)" in where and "UsrPkgBusinessRule (rules)" in where
        assert "cultures" in where  # the resource files are one line
        assert "UsrOrderStatus" in PackageIndex(package, kinds).schemas["UsrOrder"]["refs"]  # a lookup column refers by UId
        assert "no schema named Nope" in find_schema(ws, kinds, "Nope")


def test_an_unchanged_package_is_not_loaded_and_every_change_is_seen():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        (package / "Data/UsrEmpty").mkdir(parents=True)  # a binding folder without files is up to date too
        assert refreshed(package)[1]["added"]
        files = "select node, path, size, mtime from files order by node, path"
        assert any(path.startswith("Resources/UsrOrder.Entity/") for node, path, _, _ in rows(ws, files)[0] if node == "UsrOrder")
        with patch.object(store, "load_package", side_effect=store.load_package) as load:
            assert refreshed(package)[1] == SAME and find_schema(ws, kinds, "UsrOrder").startswith("UsrOrder  object in UsrPkg") and not load.called
            resource = next((package / "Resources/UsrOrder.Entity").glob("*.xml"))
            resource.write_bytes(resource.read_bytes() + b"\n")  # a resource file is a file of its item
            shutil.copytree(package / "Schemas/UsrOrderStatus", package / "Schemas/UsrOrderStatus2")
            shutil.rmtree(package / "Schemas/UsrTests_FormPage")
            assert refreshed(package)[1] == {"added": ["UsrOrderStatus2"], "changed": ["UsrOrder"], "removed": ["UsrTests_FormPage"]} and load.call_count == 1
        after = rows(ws, files)
        refreshed(package, rebuild=True)
        assert rows(ws, files) == after


def test_two_calls_in_one_process_both_see_an_edit():
    """An improvement on purpose: an edit inside a descriptor moves no folder time, and the current tree does not see it in the same process."""
    with workspace(UsrPkg=PAGES, UsrNext=PROCESSES) as ws:
        package = ws / "packages/UsrPkg"
        for number, ask in enumerate((lambda: index_workspace(ws, kinds, kinds), lambda: Indexed(ws, kinds))):
            ask()
            path, uid = package / "Schemas/UsrOrderStatus/descriptor.json", f"5d2a1c3e-0000-4000-8000-00000000000{number}"
            before = json.loads(path.read_text(encoding="utf-8-sig"))["Descriptor"]["UId"].lower()
            assert all(before in [s["uid"] for s in scan(package).schemas] for scan in (Workspace, OldWorkspace))  # both are remembered now
            path.write_bytes(path.read_bytes().replace(before.encode(), uid.encode()))
            os.utime(path, (1_900_000_000 + number,) * 2)  # the size is the same, and the clock of the file may stand still between two writes
            assert all(before in [s["uid"] for s in scan(package).schemas] for scan in (Workspace, OldWorkspace))
            ask()
            for scan in (Workspace, OldWorkspace):
                uids = [s["uid"] for s in scan(package).schemas]
                assert uid in uids and before not in uids, scan
        with patch.object(Workspace, "forget") as ours, patch.object(kinds, "forget") as theirs:
            Indexed(ws, kinds)
            assert ours.call_count == theirs.call_count == 1  # once a call, not once a package


def test_side_by_side_with_the_current_tree():
    with workspace(UsrPkg=PAGES) as ws:
        for _ in range(2):  # neither takes the store of the other for a broken one of its own
            assert "rebuilt" not in index_workspace(ws, kinds, kinds) + old_index.index_workspace(ws)
        assert "up to date" in index_workspace(ws, kinds, kinds) and "up to date" in old_index.index_workspace(ws)
        assert {"crt-ep.sqlite", "index.sqlite"} <= {path.name for path in (ws / ".creatio-index").iterdir()}


def test_a_store_outside_the_workspace_leaves_it_untouched():
    with workspace(UsrPkg=PAGES, UsrData=DATA) as ws:
        write(ws / "packages/UsrData/Data/UsrStatus/data.json", " ")  # an error, so the log is written as well
        before = sorted(ws.rglob("*"))
        db = ws.parent / "elsewhere/x.sqlite"
        out = index_workspace(ws, kinds, kinds, stats=True, db=db)
        assert f"-> {db}" in out and sorted(ws.rglob("*")) == before and {path.name for path in db.parent.iterdir()} >= {"x.sqlite", store.LOG_NAME}, out


# ---------- incremental and rebuilt ----------

TABLES = ("select package, kind, name, uid, caption, summary, parent from nodes order by 1, 2, 3", "select * from edges order by 1, 2, 3, 4, 5, 6, 7, 8",
          "select * from refs order by 1, 2, 3")


def rebuilt(ws, name):
    """The rows of a new index over the same files."""
    fresh = ws.parent / name
    shutil.copytree(ws, fresh, ignore=shutil.ignore_patterns(".creatio-index"))
    Indexed(fresh, kinds)
    return rows(fresh, *TABLES)


def test_random_changes_end_like_a_rebuild():
    chance, names = random.Random(64005), ["UsrOrder", "UsrOrderStatus", "UsrLater", "UsrLaterB"]
    for sequence in range(4):
        with workspace(UsrPkg=PAGES) as ws:
            package, other = ws / "packages/UsrPkg", ws / "packages/UsrPkgB"
            write(other / "descriptor.json", '{"Descriptor": {"UId": "5d2a1c3e-0000-4000-8000-000000000009", "Name": "UsrPkgB"}}')
            Indexed(ws, kinds)
            for step in range(4):
                change, target = chance.choice(["code", "code", "object", "drop", "column"]), chance.choice([package, other])
                if change == "code":  # it names an object, maybe one that is not there yet
                    path = target / f"Files/cs/UsrCode{chance.randint(1, 3)}.cs"
                    write(path, (path.read_text() if path.exists() else "") + f'var e{step} = new EntitySchemaQuery(m, "{chance.choice(names)}"); '
                          f'e{step}.AddColumn("UsrNew"); var s{step} = "{chance.choice(names)}";\n')
                elif change == "object":
                    name = chance.choice(names[2:])
                    if not any((folder / "Schemas" / name).exists() for folder in (package, other)):
                        EntitySchema.create(target, name, name[3:]).save()
                elif change == "drop":
                    gone = [folder / "Schemas" / name for folder in (package, other) for name in names[2:] if (folder / "Schemas" / name).exists()]
                    gone += sorted(target.glob("Files/cs/UsrCode*.cs"))
                    if gone:
                        victim = chance.choice(gone)
                        shutil.rmtree(victim) if victim.is_dir() else victim.unlink()
                        for folder in victim.parents[1].glob(f"Resources/{victim.name}.*"):
                            shutil.rmtree(folder)
                else:
                    order = EntitySchema(package, "UsrOrder")
                    if not any(column["A2"] == "UsrNew" for column in order.columns()):
                        order.add_column("UsrNew", "ShortText")
                        order.save()
                Indexed(ws, kinds)
                assert rows(ws, *TABLES) == rebuilt(ws, f"fresh{step}"), (sequence, step, change, target.name)


def test_a_column_read_through_a_child_follows_its_base():
    """Fixed 2026-12-25: a query names only the grandchild; the base's column is renamed, or the base goes. Every way in is tried first after the
    edit, because only the first refresh sees the changed files."""
    query = 'class {0} {{ void Run() {{ var s = new Select(uc).Column("UsrInherited").From("UsrLabGrandchild") as Select; }} }}'

    def renamed(base):
        write(base / "metadata.json", (base / "metadata.json").read_bytes().replace(b'"UsrInherited"', b'"UsrRenamed"'))

    def one(*names):
        return lambda ws: [refreshed(ws / "packages" / name) for name in names]

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        origin = Path(temp) / "origin"
        for number, name in enumerate(("UsrBasePkg", "UsrOtherPkg")):
            write(origin / f"packages/{name}/descriptor.json", json.dumps({"Descriptor": {"UId": f"5d2a1c3e-0000-4000-8000-00000000000{number}", "Name": name}}))
            write(origin / f"packages/{name}/Files/cs/{name}Reader.cs", query.format(name + "Reader"))
        for name, parent in (("UsrLabBase", "BaseEntity"), ("UsrLabChild", "UsrLabBase"), ("UsrLabGrandchild", "UsrLabChild")):
            OldWorkspace.forget()
            schema = EntitySchema.create(origin / "packages/UsrBasePkg", name, name, parent=parent)
            if name == "UsrLabBase":
                schema.add_column("UsrInherited", "ShortText")
            schema.save()
        Indexed(origin, kinds)
        assert "UsrInherited" in str(rows(origin, TABLES[1])) and "UsrInherited?" not in str(rows(origin, TABLES[1]))
        for change, edit in (("rename", renamed), ("delete", shutil.rmtree)):
            for first, call in (("workspace", lambda ws: None), ("base package", one("UsrBasePkg")), ("both packages", one("UsrBasePkg", "UsrOtherPkg")),
                                ("index", lambda ws: index_workspace(ws / "packages", kinds, kinds))):
                ws = Path(temp) / f"{change}-{first}"
                shutil.copytree(origin, ws)
                edit(ws / "packages/UsrBasePkg/Schemas/UsrLabBase")
                call(ws)
                Indexed(ws, kinds)
                found = rows(ws, *TABLES)
                assert found == rebuilt(ws, f"{change}-{first}-fresh"), (change, first)
                assert change == "delete" or str(found[1]).count("UsrInherited?") == 2, (first, found[1])  # the reader of each package
                assert "touched" not in str(rows(ws, "select head from packages")), (change, first)  # told once, not at every later call


def test_two_writers_on_one_workspace():
    with workspace(UsrPkg=PAGES, UsrProc=PROCESSES) as ws:
        refreshed(ws / "packages/UsrPkg")  # two that make the file at one moment can still lock each other out, as in the current tree
        failed = []

        def build(name):
            try:
                refreshed(ws / "packages" / name, rebuild=True)
            except Exception as error:  # noqa: BLE001 - any failure of a writer
                failed.append(error)

        threads = [threading.Thread(target=build, args=(name,)) for name in ("UsrPkg", "UsrProc") * 2]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        assert not failed, failed
        for name in ("UsrPkg", "UsrProc"):
            found, changes = refreshed(ws / "packages" / name)
            assert found.schemas and changes == SAME


# ---------- what an entry holds ----------

def test_bindings_resources_and_an_older_format():
    with workspace(UsrPkg=DATA) as ws:
        package = ws / "packages/UsrPkg"
        assert [key["value"] for key in refreshed(package)[0].data["data"]["UsrStatus"]["keys"]] == ["New", "In progress", "Done"]
        columns = [{"ColumnName": "Code", "ColumnUId": "usr-code"}, {"ColumnName": "Name", "ColumnUId": "usr-name"}]
        values = [{"Row": [{"SchemaColumnUId": "usr-code", "Value": value}]} for value in ("UsrFirst", "UsrSecond")]
        bind(package, "UsrStatus", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": columns}, data=values)
        write(package / "Data/UsrStatus/Localization/data.json", json.dumps({"PackageData": values}))  # no rows of its own
        entry = refreshed(package)[0].data["data"]["UsrStatus"]
        assert (entry["rows"], entry["columns"], [key["value"] for key in entry["keys"]]) == (2, ["Code", "Name"], ["UsrFirst", "UsrSecond"])
        write(package / "Resources/UsrOrderStatus.Entity/resource.uk-UA.xml", strings("uk-UA", {"Caption": "x", "UsrOnlyHere": "y"}))
        found, _ = refreshed(package)
        resources = found.schemas["UsrOrderStatus"]["resources"]
        assert resources["cultures"][-1] == "uk-UA" and resources["missing"]["uk-UA"] == resources["keys"] - 1 > 0, resources
        said = find_schema(package, kinds, "UsrOrderStatus")
        assert "resources:" in said and "Data/UsrStatus (2 rows, UsrPkg)" in said
        with patch.object(index, "read_text", side_effect=AssertionError("unexpected file read")):
            assert "Data/UsrStatus (2 rows)" in lookups(package, kinds)
        old = store.load_package(found.path, "UsrPkg")
        old["format"], old["data"]["UsrStatus"]["rows"] = 1, 99
        store.save_package(found.path, "UsrPkg", old)
        again, _ = refreshed(package)
        assert again.data["format"] == index.INDEX_FORMAT and again.data["data"]["UsrStatus"]["rows"] == 2 and store.load_package(found.path, "UsrPkg") == again.data


def test_captions_in_the_culture_with_the_most_keys():
    with workspace(UsrPkg=OBJECTS) as ws:
        package = ws / "packages/UsrPkg"
        page = PageSchema.create(package, "UsrOrder_FormPage", "UsrOrder")
        page.add_field("UsrName")
        page.save()

        def captions(found):
            field = next(element for element in found.schemas["UsrOrder_FormPage"]["elements"] if element["type"] == "crt.Input")
            assert field["parent"] and field["control"].startswith("$"), field
            columns = found.schemas["UsrOrder"]["columns"]
            return found.data["culture"], columns["UsrName"], columns["UsrDueDate"], field["caption"]

        assert captions(refreshed(package)[0]) == ("en-US", "Name", "Due date", "Name")
        path = package / "Resources/UsrOrder.Entity/resource.uk-UA.xml"
        write(path, strings("uk-UA", {"Columns.UsrName.Caption": "Nazva", **{f"Columns.UsrFiller{number}.Caption": "x" for number in range(80)}}))
        found, changes = refreshed(package)
        assert captions(found) == ("uk-UA", "Nazva", None, "Nazva") and "UsrOrder_FormPage" in changes["changed"]  # every item is read again
        assert refreshed(package)[1] == SAME
        path.unlink()
        assert captions(refreshed(package)[0]) == ("en-US", "Name", "Due date", "Name")


def test_the_primary_culture():
    with workspace(UsrPkg=OBJECTS) as ws:
        package, tie, primary = ws / "packages/UsrPkg", {"en-US": 5, "uk-UA": 5}, index.primary_culture
        assert primary(tie, package) == "en-US" and primary({"de-DE": 5, "uk-UA": 5}, package) == "de-DE" and primary({}, package) == "en-US"
        write(ws / "project.json", json.dumps({"culture": "uk-UA"}))
        assert primary(tie, package) == "uk-UA" and primary({"en-US": 9, "uk-UA": 5}, package) == "en-US" and primary({}, package) == "uk-UA"
        for broken in ("[]", "{", '{"culture": 7}'):
            write(ws / "project.json", broken)
            assert primary(tie, package) == "en-US"


def test_the_values_of_a_lookup_have_their_captions():
    with workspace(UsrPkg=DATA) as ws:
        package = ws / "packages/UsrPkg"
        columns = [{"ColumnName": "Code", "ColumnUId": "usr-code", "IsKey": True}, {"ColumnName": "Name", "ColumnUId": "usr-name"}]

        def row(code, name=None):
            return {"Row": [{"SchemaColumnUId": "USR-CODE", "Value": code}] + ([{"SchemaColumnUId": "usr-name", "Value": name}] if name else [])}

        def keys():
            return refreshed(package)[0].data["data"]["UsrStatus"]["keys"]

        bind(package, "UsrStatus", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": columns}, data=[row("new"), row("done", "Done")])
        for culture, found in (("en-US", [row("new", "New"), row("done", "Done")]), ("uk-UA", [row("new", "Novyi")])):
            write(package / f"Data/UsrStatus/Localization/data.{culture}.json", json.dumps({"PackageData": found}))
        assert keys() == [{"value": "new", "caption": "New"}, {"value": "done", "caption": "Done"}]
        write(package / "Resources/UsrOrderStatus.Entity/resource.uk-UA.xml", strings("uk-UA", {f"Columns.UsrK{number}.Caption": "x" for number in range(60)}))
        assert keys() == [{"value": "new", "caption": "Novyi"}, {"value": "done", "caption": "Done"}]


def test_the_version_of_the_platform_is_kept():
    with workspace(UsrPkg=PAGES) as ws:
        package, project = ws / "packages/UsrPkg", ws / "project.json"
        for version, done in (("8.3.2.4199", "+5 added"), ("8.2.3", "~5 changed")):
            write(project, json.dumps({"environment": {"platformVersion": version}}))
            assert done in index_workspace(package, kinds, kinds, project=str(project)) and PackageIndex(package, kinds).platform == version
        assert "up to date" in index_workspace(package, kinds, kinds) and PackageIndex(package, kinds).head["platform"] == "8.2.3"
        with patch.object(kinds, "stock_lookups", side_effect=kinds.stock_lookups) as asked:
            lookups(package, kinds)
            assert asked.call_args.args == ("8.2.3",)


# ---------- what cannot be read ----------

def test_a_broken_item_costs_one_line():
    with workspace(UsrPkg=DATA) as ws:
        package = ws / "packages/UsrPkg"
        shutil.copytree(CODE / "Files", package / "Files", dirs_exist_ok=True)
        shutil.copytree(package / "Data/UsrStatus", package / "Data/UsrEmpty")
        write(package / "Data/UsrEmpty/data.json", " ")
        write(package / "Data/UsrNoDescriptor/data.json", "{}")
        write(package / "Files/cs/UsrLegacy.cs", f"// {HELLO}\r\npublic class UsrLegacy {{ }}\r\n".encode("cp1251"))
        write(package / "Files/cs/UsrBroken.cs", b"public class UsrBroken { \x98\xff }")  # 0x98 is nothing in cp1251 either
        found, _ = refreshed(package)
        assert found.schemas["Files/cs/UsrLegacy.cs"]["summary"].endswith(" (cp1251)") and found.lines("object") and not found.lines("page")
        errors = found.lines("error")
        assert len(errors) == 3 and "Files/cs/UsrBroken.cs" in errors[0] and "cannot read: UnicodeDecodeError: 'charmap'" in errors[0], errors
        assert "Data/UsrEmpty/data.json: empty file (raised at index.py:" in errors[1] and "Data/UsrNoDescriptor/descriptor.json: missing" in errors[2], errors
        tail = f"3 items unreadable (describe.py package {package} --kind error lists them)"
        where = find_schema(package, kinds, "UsrOrderStatus")
        assert "bindings: Data/UsrStatus (3 rows" in where and where.endswith(tail) and lookups(package, kinds).endswith(tail), where
        assert find_schema(package, kinds, "UsrBroken.cs").startswith("Files/cs/UsrBroken.cs  cannot read, in UsrPkg: UnicodeDecodeError")
        log = (ws / ".creatio-index" / store.LOG_NAME).read_text(encoding="utf-8").splitlines()
        assert len(log) == 3 and any("\tUsrPkg\tdata\tData/UsrEmpty\t" in line for line in log), log
        write(package / "Data/UsrEmpty/data.json", '{"PackageData": []}')
        assert "2 items unreadable" in find_schema(package, kinds, "UsrOrderStatus")
        answer = index_workspace(package, kinds, kinds, rebuild=True)
        assert "    unreadable (2): Files/cs/UsrBroken.cs - UnicodeDecodeError" in answer and f"; errors.log: {ws / '.creatio-index' / store.LOG_NAME}" in answer, answer


def test_bindings_without_rows_are_no_errors():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        says = {"Schema": {"Name": "UsrOrderStatus"}, "Columns": [{"ColumnName": "Name", "ColumnUId": "n"}]}
        bind(package, "UsrNull", says, data='{"PackageData": null}')
        bind(package, "UsrNoKey", says, data="{}")
        bind(package, "UsrZero", says, data=b"")
        bind(package, "UsrNoFile", says)
        found = refreshed(package)[0].data["data"]
        assert {name: entry["rows"] for name, entry in found.items()} == {"UsrNoFile": 0, "UsrNoKey": 0, "UsrNull": 0, "UsrZero": 0}
        assert "bindings: Data/UsrNoFile (0 rows)" in lookups(package, kinds)
        bind(package, "UsrZero", says, data="{")
        assert "skipped 1 unreadable items (UsrPkg/Data/UsrZero)" in lookups(package, kinds)


def test_a_file_the_platform_refuses_makes_the_item_an_error():
    """The readers behind the bridge take UTF-16 for cp1251 and find nothing in it, without an error."""
    with workspace(UsrPkg=SCRIPTS, UsrPages=PAGES) as ws:
        package, pages = ws / "packages/UsrPkg", ws / "packages/UsrPages"
        script = sorted(package.glob("SqlScripts/*/*.sql"))[0]
        name, text, wide = script.parent.name, script.read_text(encoding="utf-8-sig"), "UTF-16; the platform reads UTF-8"
        write(script, text.encode("utf-16"))
        write(package / "Files/cs/UsrWide.cs", "public class UsrWide { }".encode("utf-16"))
        write(package / "Schemas/UsrWideObject/descriptor.json", '{"Descriptor": {}}'.encode("utf-16"))
        bind(package, "UsrStates", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": []}, filter="{}".encode("utf-16"))
        write(pages / "Schemas/UsrOrder_FormPage/UsrOrder_FormPage.less", b".a { content: '\x98'; }")  # no reader opens it
        write(pages / "Resources/UsrOrderStatus.Entity/resource.mk-MK.xml", strings("mk-MK", {"Caption": "x"}).encode("utf-16"))
        found, seen = refreshed(package)[0], refreshed(pages)[0]
        assert found.schemas[name]["error"] == f"SqlScripts/{name}/{script.name}: {wide}" and found.schemas["Files/cs/UsrWide.cs"]["error"] == f"Files/cs/UsrWide.cs: {wide}"
        assert found.schemas["UsrWideObject"]["error"] == f"Schemas/UsrWideObject/descriptor.json: {wide}"  # and not what a reader said of its nonsense
        assert found.data["data"]["UsrStates"]["error"] == f"Data/UsrStates/filter.json: {wide}" and "(cp1251)" not in str(found.data)
        assert seen.schemas["UsrOrderStatus"]["error"] == f"Resources/UsrOrderStatus.Entity/resource.mk-MK.xml: {wide}" and "mk-MK" not in seen.data["cultures"]
        assert seen.schemas["UsrOrder_FormPage"]["error"].startswith("Schemas/UsrOrder_FormPage/UsrOrder_FormPage.less:15: UnicodeDecodeError: 'charmap'")
        assert find_schema(ws, kinds, name).startswith(f"{name}  cannot read, in ")
        write(script, text)
        assert "error" not in refreshed(package)[0].schemas[name]


def test_a_mended_file_loses_its_label_in_the_same_process():
    """On purpose: the current tree keeps `(cp1251)` for the life of the process."""
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        path, found = package / "Files/cs/UsrOld.cs", PackageIndex(package, kinds)
        for encoding, labelled, refused in (("cp1251", True, False), ("utf-16", False, True), ("utf-8", False, False)):
            write(path, f"// {HELLO}\nclass UsrOld {{ }}".encode(encoding))
            found.refresh()  # one index object lives through all of them
            entry = found.schemas["Files/cs/UsrOld.cs"]
            assert (entry["summary"].endswith(" (cp1251)"), "error" in entry) == (labelled, refused), encoding


def test_what_a_reader_could_not_say():
    with workspace(UsrPkg=PAGES) as ws:
        package, path = ws / "packages/UsrPkg", "Files/cs/UsrOld.cs"
        write(package / path, f"// {HELLO}".encode("cp1251"))
        with patch.object(kinds, "build_item", lambda *given: (Item("object", "Old", "2 columns", None, "M", "u", (), {}, "", "KeyError: 'a'", "ValueError: b"), None)):
            entry = refreshed(package)[0].schemas[path]
        assert (entry["deps"], entry["deps_error"], entry["captions_error"], entry["uid"]) == ([], "KeyError: 'a'", "ValueError: b", "u") and "error" not in entry
        log = (ws / ".creatio-index" / store.LOG_NAME).read_text(encoding="utf-8")
        assert f"\tUsrPkg\tdeps\t{path}\tKeyError: 'a'\n" in log and f"\tUsrPkg\tcaptions\t{path}\tValueError: b\n" in log, log
        with patch.object(kinds, "build_item", lambda *given: (Item("csharp", summary="1 lines", error="x.cs:1: broken"), None)):
            entry = refreshed(package, rebuild=True)[0].schemas[path]
        assert entry["error"] == "x.cs:1: broken" and entry["summary"] == "1 lines" and not {"deps", "manager", "uid", "resources"} & entry.keys(), entry


def test_where_an_error_is():
    with tempfile.TemporaryDirectory() as temp:
        package = Path(temp)
        write(package / "Schemas/UsrX/metadata.json", '\ufeff{"MetaData": {"\u0416": 1,, }}')
        write(package / "Schemas/UsrX/body.js", b"var a = '\x98';")
        files = ["Schemas/UsrX/gone.json", "Schemas/UsrX/body.js", "Schemas/UsrX/metadata.json"]
        for fail, expected in ((lambda: json.loads((package / files[2]).read_text(encoding="utf-8-sig")), "Schemas/UsrX/metadata.json:25: JSONDecodeError: "),
                               (lambda: json.loads("{,}"), "JSONDecodeError: "), (lambda: read_text(package / files[1]), "Schemas/UsrX/body.js:9: UnicodeDecodeError: 'charmap'")):
            try:
                fail()
            except ValueError as error:
                assert index.located(package, files, error).startswith(expected), index.located(package, files, error)
        try:
            {}["ManagerName"]
        except KeyError as error:
            assert index.located(package, [], error) == f"KeyError: 'ManagerName' (raised at {Path(__file__).name}:{error.__traceback__.tb_lineno})"
        assert index.located(package, [], UnreadableFile(package / "x.sql", "UTF-16")) == "x.sql: UTF-16"


def test_folders_without_a_descriptor():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        before = find_schema(ws, kinds, "UsrOrder")
        for folder in ("Data/UsrDraft/UsrEmpty", "Schemas/UsrDraft/UsrEmpty"):
            (package / folder).mkdir(parents=True)
        assert find_schema(ws, kinds, "UsrOrder") == before and find_schema(ws, kinds, "UsrDraft").startswith("no schema named UsrDraft")
        write(package / "Schemas/UsrDraft/metadata.json", "{")
        said = find_schema(ws, kinds, "UsrDraft").splitlines()
        assert said[0] == f"skipped {package / 'Schemas/UsrDraft'}: no descriptor.json" and said[1].startswith("UsrDraft  cannot read, in UsrPkg: "), said
        write(package / "Schemas/UsrDraft/descriptor.json", '{"Descriptor": {"UId": "u", "Name": "UsrDraft"}}')
        entry = refreshed(package)[0].schemas["UsrDraft"]
        assert entry["kind"] == "?" and "missing ManagerName" in entry["error"] and "uid" not in entry, entry


# ---------- the store ----------

def test_a_store_that_cannot_be_written():
    with workspace(UsrPkg=PAGES) as ws:
        package, db = ws / "packages/UsrPkg", ws / ".creatio-index" / store.STORE_NAME
        Indexed(ws, kinds)
        shutil.copytree(package / "Schemas/UsrOrder", package / "Schemas/UsrOrder3")
        note = "(index stale: built from disk - the store cannot be written here: "
        if os.name == "nt" or os.geteuid():  # root writes a read-only file
            os.chmod(db, stat.S_IREAD)
            try:
                said = find_schema(ws, kinds, "UsrOrder3").splitlines()
                assert said[0].startswith(note) and said[1].startswith(f"UsrOrder3  object in UsrPkg  ({package})"), said
                assert "UsrOrder3" not in store.load_package(db, "UsrPkg")["schemas"]
            finally:
                os.chmod(db, stat.S_IREAD | stat.S_IWRITE)
        real = store.save_package

        def refuses(path, *given):
            if path == db:
                raise sqlite3.OperationalError("attempt to write a readonly database")
            real(path, *given)  # the throwaway store of the call

        with patch.object(store, "save_package", refuses):
            for said in (find_schema(ws, kinds, "UsrOrder3"), lookups(ws, kinds), find_text(ws, kinds, "UsrOrder")):
                assert said.startswith(note), said
        assert find_schema(ws, kinds, "UsrOrder3").startswith("UsrOrder3  object in UsrPkg")


def test_a_damaged_and_an_older_store_are_rebuilt():
    with workspace(UsrPkg=PAGES, UsrPkg2=PAGES) as ws:
        out = index_workspace(ws, kinds, kinds, stats=True).splitlines()
        db = ws / ".creatio-index" / store.STORE_NAME
        assert sum(line.startswith(f"{db}: ") and f"format {store.STORE_FORMAT}, FTS5 " in line for line in out) == 1 and any(line.startswith("  UsrPkg2: built ") for line in out), out
        assert "packages 2, nodes " in next(line for line in out if line.startswith("  rows: "))
        with patch.object(store, "connect", side_effect=store.connect) as opened:  # one reader for a whole call, not one a package
            assert find_schema(ws, kinds, "UsrOrder").startswith("UsrOrder  object in UsrPkg")
            assert [call.kwargs for call in opened.call_args_list] == [{"write": False}]

        def damage():
            for path in db.parent.glob(db.name + "-*"):
                path.unlink()
            db.write_bytes(b"not a database" * 100)

        damage()
        out = index_workspace(ws, kinds, kinds).splitlines()
        assert out[0] == f"{db}: not a store this toolkit reads (file is not a database); rebuilt from disk" and "added" in out[1] and sum("not a store" in line for line in out) == 1, out
        damage()
        assert find_schema(ws, kinds, "UsrOrder").startswith("UsrOrder  object in UsrPkg")  # a question mends it as well
        connection = sqlite3.connect(db)
        connection.execute("update meta set value = '3' where key = 'format'")
        connection.commit()
        connection.close()
        assert index_workspace(ws, kinds, kinds).splitlines()[0] == f"{db}: store format 3, this toolkit writes {store.STORE_FORMAT}; every package rebuilt"


# ---------- answers ----------

def test_lookups_follow_the_chain_of_parents():
    with workspace(UsrPkg=PAGES) as ws:
        out = lookups(ws, kinds)
        assert out.splitlines()[0].startswith("1 lookups in UsrPkg") and "  UsrOrderStatus" in out and "parent BaseLookup" in out, out
        assert "0 own columns" in out and "bindings: none" in out and "used by 1" in out and "not decided" not in out, out


def test_long_lists_are_cut_and_continued():
    with workspace(UsrPkg=PAGES) as ws:
        found = refreshed(ws / "packages/UsrPkg")[0]

        def entry(kind, parent, *refs):
            return {"kind": kind, "parent": parent, "caption": "", "summary": "", "files": {}, "refs": list(refs)}

        schemas = {f"UsrLookup{n}": entry("object", "BaseLookup", "UsrA", "UsrB", "UsrC") for n in range(3)} | {f"UsrUnknown{n}": entry("object", "UsrExternal") for n in range(3)}
        schemas |= {f"UsrUser{n}": entry("page", None, *(f"UsrLookup{m}" for m in range(3))) for n in range(3)}
        with patch.object(PackageIndex, "refresh"):
            store.save_package(found.path, "UsrPkg", {**found.data, "schemas": schemas})
            more = "  ... 2 more; next: offset=1; add limit=0 for all"
            first, whole = find_schema(ws, kinds, "UsrLookup0", 1), find_schema(ws, kinds, "UsrLookup0", 0)
            assert first.count(more) == 2 and "UsrB" not in first and "UsrUser1" not in first and "UsrC" in whole and "UsrUser2" in whole and "... " not in whole
            page = find_schema(ws, kinds, "UsrLookup0", 1, 1)
            assert "refers to: UsrB" in page and "UsrA" not in page and page.count("  ... 1 more; next: offset=2") == 2, page
            assert lookups(ws, kinds, 1).count(more) == 2 and "... " not in lookups(ws, kinds, 0)
            page = lookups(ws, kinds, 1, 1).splitlines()
            assert page[1].startswith("  UsrLookup1 ") and page[2] == "  ... 1 more; next: offset=2; add limit=0 for all" and page[-2].strip().startswith("UsrUnknown1 "), page


def test_cut():
    lines = [str(number) for number in range(5)]
    assert index.cut(lines, 0) == lines and index.cut(lines, 5) == lines and index.cut([], 1, offset=3) == []
    assert index.cut(lines, 2) == ["0", "1", "  ... 3 more; add limit=0 for all"]
    assert index.cut(lines, 2, offset=2) == ["2", "3", "  ... 1 more; next: offset=4; add limit=0 for all"] and index.cut(lines, 2, offset=4) == ["4"]
    assert index.cut(lines, 2, offset=9) == ["  (offset 9 is past the end: 5 lines)"]
    for wrong in ({"limit": -1}, {"offset": -1}):
        try:
            index.cut(lines, **wrong)
        except QueryError:
            continue
        raise AssertionError(wrong)


def test_text_in_the_indexed_files():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        script = package / "Schemas/UsrOrder_FormPage/UsrOrder_FormPage.js"
        write(script, script.read_bytes().replace(b"/**SCHEMA_HANDLERS*/[]", b'/**SCHEMA_HANDLERS*/[{request: "usr.ApproveOrderRequest"}]'))
        said = find_text(ws, kinds, r"usr\.ApproveOrderRequest").splitlines()
        assert said[0] == r"1 lines match /usr\.ApproveOrderRequest/ in 1 items" and said[1].startswith("UsrPkg/UsrOrder_FormPage (page) 29: handlers: "), said
        amount = '"A2": "UsrAmount"'
        assert find_text(ws, kinds, amount).splitlines()[1] == f"UsrPkg/UsrOrder (object) 56: {amount}," and find_text(ws, kinds, amount, "page").startswith("no line matches")
        around = find_text(package, kinds, amount, "object", 1).splitlines()
        assert [line.split(") ", 1)[1][:3] for line in around[1:4]] == ["55-", "56:", "57-"], around
        resource = package / "Resources/UsrOrder.Entity/resource.en-US.xml"
        write(resource, resource.read_bytes().replace(b'Value="Order"', b'Value="UsrOnlyInResources"', 1))
        assert find_text(ws, kinds, "UsrOnlyInResources").startswith("no line matches") and find_text(ws, kinds, "UsrOnlyInResources", "resource").startswith("1 lines match")
        assert len(find_text(ws, kinds, '"A2"', "object", limit=2).splitlines()) == 4 and find_text(ws, kinds, r"^\s+handlers:", "page").startswith("2 lines match")
        write(package / "Files/cs/UsrImage.cs", b"\0 UsrOnlyHere")  # binary: left alone
        write(package / "Files/cs/UsrLegacy.cs", f"// {HELLO} UsrOnlyHere".encode("cp1251"))
        assert find_text(ws, kinds, f"{HELLO} UsrOnlyHere").startswith("1 lines match") and find_text(ws, kinds, "UsrOnlyHere").startswith("1 lines match")
        write(package / "Files/cs/UsrBroken.cs", b"\x98 UsrOnlyHere")
        said = find_text(ws, kinds, "UsrNowhere")
        assert said.startswith("/UsrNowhere/ not found in what could be read") and "partial: skipped 1 unreadable items (UsrPkg/Files/cs/UsrBroken.cs)" in said, said
        assert "outside scope: skipped 1" in find_text(ws, kinds, "UsrNowhere", "page")
        for wrong in ({"pattern": "("}, {"pattern": "x", "context": -1}, {"pattern": "x", "limit": -1}):
            try:
                find_text(ws, kinds, **wrong)
            except QueryError:
                continue
            raise AssertionError(wrong)


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
