"""The index over workspaces on disk, with the current tree behind the bridge:  python tests/interfaces/test_index.py  (crt-ep on PYTHONPATH)

Most of these came from the describe tests of the current tree; parity compares the same answers. They ask the door and look at the rows of the store."""

import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT.parent / "creatio-knowledge-base/no-code/tools"
sys.path += [str(TOOLS), str(ROOT / "parity")]  # the bridge needs the current tree

from creatio_schemas.describe import index as old_index  # noqa: E402
from creatio_schemas.describe import store as old_store  # noqa: E402
from creatio_schemas.entity import EntitySchema  # noqa: E402
from creatio_schemas.page import PageSchema  # noqa: E402
from creatio_schemas.workspace import Workspace as OldWorkspace  # noqa: E402
from workspaces import add_nameless, break_files, fixture_workspace, shapes_workspace  # noqa: E402

from crt_ep.application.index.coordinator import Refreshed, State  # noqa: E402
from crt_ep.application.ports.kinds import Inputs, Item  # noqa: E402
from crt_ep.domain.schema.identity import NodeId  # noqa: E402
from crt_ep.infrastructure.files.workspace import Workspace  # noqa: E402
from crt_ep.infrastructure.index import store  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402
from crt_ep.interfaces import index as door  # noqa: E402
from crt_ep.interfaces.text import index as words  # noqa: E402
from crt_ep.interfaces.index import find_schema, find_text, index_workspace, lookups, package_lines  # noqa: E402
from crt_ep.shared.errors import QueryError  # noqa: E402

PAGES, RULES, PROCESSES, SCRIPTS, DATA, OBJECTS, CODE = (
    TOOLS / kit / "tests/fixtures/UsrPkg" for kit in ("pages", "rules", "process", "sqlscripts", "data", "objects", "describe"))
SAME = {"added": [], "changed": [], "removed": []}
NOTHING = Inputs(frozenset(), frozenset(), frozenset(), frozenset(), {}, {}, True)  # what an item was made from that asked for nothing
HELLO = "\u041f\u0440\u0438\u0432\u0435\u0442"


@contextmanager
def workspace(**packages):
    """A workspace with these fixtures as its packages."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for name, source in packages.items():
            shutil.copytree(source, Path(temp) / "ws/packages" / name, ignore=shutil.ignore_patterns(".creatio-index"))
        yield Path(temp) / "ws"


def schemas_of(ws):
    found = Workspace(ws)
    return list(found.schemas(found.look())[0].values())


def ask(ws):
    """Any question: it brings the index in line with the disk first."""
    assert find_schema(ws, "UsrNobody")


def refreshed(package, rebuild=False):
    """(what the store holds of the package, what changed in it) after a refresh of this package alone."""
    said = index_workspace(package, rebuild=rebuild)
    named = {title: names for title, names in re.findall(r"^    (added|changed|removed): (.*)$", said, re.M)}
    return stored(package), {title: named[title].split(", ") if title in named else [] for title in SAME}


def stored(package):
    """The head and the entries of a package, bindings under `Data/<name>`."""
    ws, name = package.parents[1], package.name
    (head,), entries = rows(ws, f"select head from packages where name = '{name}'", f"select name, entry from nodes where package = '{name}'")
    return SimpleNamespace(head=json.loads(head[0]), entries={key: json.loads(entry) for key, entry in entries})


def rows(ws, *selects):
    connection = sqlite3.connect(ws / ".creatio-index" / store.STORE_NAME)
    try:
        return [connection.execute(select).fetchall() for select in selects]
    finally:
        connection.close()


def in_line(ws):
    """Every package says that it is in line with the disk as it is now, and with the same names."""
    heads = [json.loads(head) for (head,) in rows(ws, "select head from packages")[0]]
    return {head["seen"] for head in heads} == {Workspace(ws).look().digest} and len({head["names"] for head in heads}) == 1


def changed(ws, *statements):
    """Rows as another version could have left them."""
    connection = sqlite3.connect(ws / ".creatio-index" / store.STORE_NAME)
    with connection:
        [connection.execute(statement) for statement in statements]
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
        first = index_workspace(ws)
        assert "UsrPkg: 5 schemas" in first and "+5 added" in first and (ws / ".creatio-index/crt-ep.sqlite").is_file()
        assert "up to date" in index_workspace(ws)
        shutil.copytree(RULES / "Schemas/UsrPkgBusinessRule", package / "Schemas/UsrPkgBusinessRule")  # as after a pull
        again = index_workspace(ws)
        assert "+1 added" in again and "UsrPkgBusinessRule" in again
        path = package / "Schemas/UsrOrder/metadata.json"
        path.write_bytes(path.read_bytes() + b" ")
        assert "~1 changed" in index_workspace(ws)
        where = find_schema(ws, "UsrPkg")
        assert "object in UsrPkg" in where and "Schemas/UsrPkg/metadata.json" in where and "UsrTests_FormPage (page, metadata)" in where and "UsrPkgBusinessRule (rules, uid)" in where
        assert "cultures" in where  # the resource files are one line
        assert "UsrOrderStatus" in stored(package).entries["UsrOrder"]["refs"]  # a lookup column refers by UId
        assert "no schema named Nope" in find_schema(ws, "Nope")


def test_an_unchanged_package_is_not_loaded_and_every_change_is_seen():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        (package / "Data/UsrEmpty").mkdir(parents=True)  # a binding folder without files is up to date too
        assert refreshed(package)[1]["added"] and refreshed(package)[1] == SAME
        files = "select node, path, size, mtime from files order by node, path"
        assert any(path.startswith("Resources/UsrOrder.Entity/") for node, path, _, _ in rows(ws, files)[0] if node == "UsrOrder")
        with patch.object(store.SqliteStore, "entries", side_effect=AssertionError("loaded")):
            assert find_schema(ws, "UsrOrder").startswith("UsrOrder  object in UsrPkg")
        resource = next((package / "Resources/UsrOrder.Entity").glob("*.xml"))
        resource.write_bytes(resource.read_bytes() + b"\n")  # a resource file is a file of its item
        shutil.copytree(package / "Schemas/UsrOrderStatus", package / "Schemas/UsrOrderStatus2")
        shutil.rmtree(package / "Schemas/UsrTests_FormPage")
        assert refreshed(package)[1] == {"added": ["UsrOrderStatus2"], "changed": ["UsrOrder"], "removed": ["UsrTests_FormPage"]}
        after = rows(ws, files)
        refreshed(package, rebuild=True)
        assert rows(ws, files) == after


def test_two_calls_in_one_process_both_see_an_edit():
    """An improvement on purpose: an edit inside a descriptor moves no folder time, and the current tree does not see it in the same process."""
    with workspace(UsrPkg=PAGES, UsrNext=PROCESSES) as ws:
        package = ws / "packages/UsrPkg"
        write(ws / "packages/UsrNext/Data/UsrRows/descriptor.json", json.dumps({"Descriptor": {"Schema": {"Name": "UsrOrderStatus"}}}))
        for number, call in enumerate((lambda: index_workspace(ws), lambda: ask(ws))):
            call()
            path, uid = package / "Schemas/UsrOrderStatus/descriptor.json", f"5d2a1c3e-0000-4000-8000-00000000000{number}"
            before = json.loads(path.read_text(encoding="utf-8-sig"))["Descriptor"]["UId"].lower()
            path.write_bytes(path.read_bytes().replace(before.encode(), uid.encode()))
            os.utime(path, (1_900_000_000 + number,) * 2)  # the size is the same, and the clock of the file may stand still between two writes
            call()
            assert rows(ws, "select uid from nodes where name = 'UsrOrderStatus' and package = 'UsrPkg'")[0] == [(uid,)]
            assert rows(ws, "select to_uid from edges where node = 'Data/UsrRows'")[0] == [(uid,)]  # and the readers behind the bridge see it as well


def test_side_by_side_with_the_current_tree():
    with workspace(UsrPkg=PAGES) as ws:
        for _ in range(2):  # neither takes the store of the other for a broken one of its own
            assert "rebuilt" not in index_workspace(ws) + old_index.index_workspace(ws)
        assert "up to date" in index_workspace(ws) and "up to date" in old_index.index_workspace(ws)
        assert {"crt-ep.sqlite", "index.sqlite"} <= {path.name for path in (ws / ".creatio-index").iterdir()}


def test_a_store_outside_the_workspace_leaves_it_untouched():
    with workspace(UsrPkg=PAGES, UsrData=DATA) as ws:
        write(ws / "packages/UsrData/Data/UsrStatus/data.json", " ")  # an error, so the log is written as well
        before = sorted(ws.rglob("*"))
        db = ws.parent / "elsewhere/x.sqlite"
        out = index_workspace(ws, stats=True, db=db)
        assert f"-> {db}" in out and sorted(ws.rglob("*")) == before and {path.name for path in db.parent.iterdir()} >= {"x.sqlite", store.LOG_NAME}, out


# ---------- what an item was made from ----------

def test_no_item_is_behind_right_after_its_build():
    """On a disk that stands still the look answers as the disk does, whatever lies there. That is what lets a later refresh ask the look alone."""
    def shapes(target):
        workspace = shapes_workspace(target)
        write(workspace / ".creatio-bases/UsrShapes/UsrOrder.json", "{}")
        return workspace

    def nameless(target):
        add_nameless(shapes_workspace(target))

    def flat(target):
        shapes_workspace(target / "far")
        shutil.move(target / "far/packages", target / "flat")

    for make, folder, count in ((fixture_workspace, "", 54), (lambda target: break_files(fixture_workspace(target)), "", 54), (shapes, "", 32), (nameless, "", 36), (flat, "flat", 32)):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            make(Path(temp) / "ws")
            ws = Path(temp) / "ws" / folder
            for _ in range(2):  # the folder of the store is there the second time
                index_workspace(ws, rebuild=True)
                assert in_line(ws) and rows(ws, "select count(*), count(made_from) from nodes")[0] == [(count, count)], folder
            with patch.object(kinds.CurrentReaders, "build_item", side_effect=AssertionError("built")), patch.object(kinds.CurrentReaders, "object_named", side_effect=AssertionError("built")):
                assert "up to date" in index_workspace(ws)


def test_a_package_typed_in_another_case_is_the_same_package():
    """Through the door, on a new store and on one that has it: one package in the store, whole, and the answer has the spelling of the disk."""
    if os.name != "nt":
        return
    for is_known in (False, True):
        with workspace(UsrBase=PAGES, UsrNext=PROCESSES) as ws:
            write(ws / "packages/UsrBase/Files/cs/UsrProvider.cs", "class UsrProvided { }")
            write(ws / "packages/UsrBase/Files/cs/UsrReader.cs", "class UsrReader { UsrProvided p; }")
            if is_known:
                index_workspace(ws)
                write(ws / "packages/UsrBase/Files/cs/UsrProvider.cs", "class UsrProvided { int edited; }")
            for typed in ("usrbase", "USRBASE"):
                said = index_workspace(ws / "packages" / typed)
                assert said.startswith("UsrBase: ") and "usrbase" not in said, said
                assert find_schema(ws / "packages" / typed, "UsrReader").count(str(ws / "packages/UsrBase"))
            names, held = rows(ws, "select name from packages order by 1", "select distinct package from nodes union select distinct package from files union select distinct package from refs order by 1")
            assert names == held == ([("UsrBase",), ("UsrNext",)] if is_known else [("UsrBase",)]), (names, held)
            entries = stored(ws / "packages/UsrBase").entries
            assert entries["Files/cs/UsrReader.cs"]["refs"] == ["Files/cs/UsrProvider.cs"]
            index_workspace(ws)
            assert rows(ws, "select name from packages order by 1")[0] == [("UsrBase",), ("UsrNext",)]


def test_a_closed_folder_the_index_has_no_use_for_stops_nothing():
    """And one where items lie does, when its package is asked for; to another package alone it is said: the names in it are missing in every package."""
    real = os.scandir

    def closing(folder):
        def scandir(path):
            if Path(path) == folder:
                raise PermissionError(f"closed: {folder.name}")
            return real(path)
        return patch("crt_ep.infrastructure.files.look.os.scandir", scandir)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        ws = shapes_workspace(Path(temp) / "ws")
        write(ws / ".creatio-bases/UsrShapes/UsrOrder.json", "{}")
        for folder in ("packages/UsrNoPackage", "packages/UsrNoPackage/deep", ".creatio-bases", "packages/UsrShapes/Files/obj"):
            write(ws / "packages/UsrShapes/Files/cs/UsrMade.cs", f"class UsrMade {{ /* {folder} */ }}")
            with closing(ws / folder):
                assert "UsrMade.cs" in index_workspace(ws), folder
        write(ws / "packages/UsrShapes/Files/cs/UsrMade.cs", "class UsrMade { }")
        with closing(ws / "packages/UsrCased/schemas"):
            for asked in (ws, ws / "packages/UsrCased"):
                try:
                    index_workspace(asked)
                    raise AssertionError(asked)
                except PermissionError as error:
                    assert str(error) == "closed: schemas"
            said = index_workspace(ws / "packages/UsrShapes")
            assert said.startswith(words.UNSEEN.format("UsrCased", "closed: schemas") + "\nUsrShapes: "), said
        assert "changed" not in index_workspace(ws) and in_line(ws)  # the others were made before it was said


def test_an_empty_folder_of_resources_is_an_input_whatever_its_suffix():
    with workspace(UsrPkg=PAGES) as ws:
        for name in ("UsrOrder.Entity", "UsrOrder.Unknown", "UsrOrder.Other.Entity"):
            shutil.rmtree(ws / "packages/UsrPkg/Resources" / name, ignore_errors=True)
        index_workspace(ws)
        assert "resources" not in stored(ws / "packages/UsrPkg").entries["UsrOrder"]
        for name in ("UsrOrder.Unknown", "UsrOrder.Other.Entity"):
            (ws / "packages/UsrPkg/Resources" / name).mkdir(parents=True)
            index_workspace(ws)
            assert in_line(ws) and stored(ws / "packages/UsrPkg").entries["UsrOrder"]["resources"] == {"cultures": [], "keys": 0, "missing": {}}, name
            (ws / "packages/UsrPkg/Resources" / name).rmdir()
            index_workspace(ws)
            assert "resources" not in stored(ws / "packages/UsrPkg").entries["UsrOrder"], name


def test_what_is_not_in_line_is_said():
    """By `index`, with the path; by a question when a package cannot be seen at all: it is named, and the store is not to blame."""
    with workspace(UsrPkg=PAGES, UsrNext=PROCESSES) as ws:
        write(ws / "packages/UsrPkg/Files/cs/UsrMade.cs", "class UsrMade { }")
        real, scandir = Workspace.text, os.scandir

        def text(self, package, path):
            if path.endswith("UsrMade.cs"):
                raise PermissionError("closed")
            return real(self, package, path)

        note = "(index incomplete: 1 file could not be read, so references to what they declare may be missing: packages/UsrPkg/Files/cs/UsrMade.cs)"
        with patch.object(Workspace, "text", text):
            for asked in (ws, ws, ws / "packages/UsrNext"):  # one package that has no such file as well
                said = index_workspace(asked).splitlines()
                assert said[0] == note and said.count(note) == 1, said
                assert find_schema(asked, "UsrOrder").splitlines()[0] == note == lookups(asked).splitlines()[0]
        assert "incomplete" not in find_schema(ws, "UsrOrder")
        assert "in line" not in index_workspace(ws) and in_line(ws)

        def closing(path="."):
            if Path(path) == ws / "packages/UsrPkg/Schemas":
                raise PermissionError("Access is denied")
            return scandir(path)

        with patch.object(os, "scandir", closing):
            first, second, *_ = find_schema(ws, "UsrOrder").splitlines()
        assert first == words.UNSEEN.format("UsrPkg", "Access is denied") and second.startswith("UsrOrder  object in UsrPkg"), (first, second)
        assert find_schema(ws, "UsrOrder").startswith("UsrOrder  object in UsrPkg")
        (ws / "packages/UsrPkg/SqlScripts").mkdir()
        ask(ws)
        with patch.object(os, "scandir", lambda path=".": closing(ws / "packages/UsrPkg/Schemas") if Path(path) == ws / "packages/UsrPkg/SqlScripts" else scandir(path)):
            assert find_schema(ws / "packages/UsrPkg", "UsrOrder").startswith("(index stale: UsrPkg cannot be looked at, ")  # nothing of it is gone, and nobody knows what came


def test_a_descriptor_that_says_nobody_is_an_error_of_its_own_item_alone():
    """The current tree ends the whole refresh at one of them; at `0811a5c` every other item lost its edges."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        ws = shapes_workspace(Path(temp) / "ws")
        index_workspace(ws)
        others = {name: entry for name, entry in stored(ws / "packages/UsrShapes").entries.items()}
        add_nameless(ws)
        for rebuild in (False, True):
            index_workspace(ws, rebuild=rebuild)
            found = stored(ws / "packages/UsrShapes").entries
            said = {name: re.sub(r" \(raised at build\.py:\d+\)", "", found.pop(name)["error"]) for name in ("UsrNoUId", "UsrNoName", "UsrNull", "UsrNothing")}
            assert said == {"UsrNoUId": "ValueError: descriptor.json: missing UId", "UsrNull": "ValueError: descriptor.json: missing UId", "UsrNoName": "ValueError: descriptor.json: missing Name",
                            "UsrNothing": "ValueError: descriptor.json: missing ManagerName"} and found == others, rebuild


# ---------- incremental and rebuilt ----------

TABLES = ("select package, kind, name, uid, caption, summary, parent from nodes order by 1, 2, 3", "select * from edges order by 1, 2, 3, 4, 5, 6, 7, 8",
          "select * from refs order by 1, 2, 3")


def rebuilt(ws, name):
    """The rows of a new index over the same files."""
    fresh = ws.parent / name
    shutil.copytree(ws, fresh, ignore=shutil.ignore_patterns(".creatio-index"))
    ask(fresh)
    return rows(fresh, *TABLES)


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
        ask(origin)
        assert "UsrInherited" in str(rows(origin, TABLES[1])) and "UsrInherited?" not in str(rows(origin, TABLES[1]))
        for change, edit in (("rename", renamed), ("delete", shutil.rmtree)):
            for first, call in (("workspace", lambda ws: None), ("base package", one("UsrBasePkg")), ("both packages", one("UsrBasePkg", "UsrOtherPkg")),
                                ("index", lambda ws: index_workspace(ws / "packages"))):
                ws = Path(temp) / f"{change}-{first}"
                shutil.copytree(origin, ws)
                edit(ws / "packages/UsrBasePkg/Schemas/UsrLabBase")
                call(ws)
                ask(ws)
                found = rows(ws, *TABLES)
                assert found == rebuilt(ws, f"{change}-{first}-fresh"), (change, first)
                assert change == "delete" or str(found[1]).count("UsrInherited?") == 2, (first, found[1])  # the reader of each package
                assert in_line(ws), (change, first)


def test_two_writers_on_one_workspace():
    with workspace(UsrPkg=PAGES, UsrProc=PROCESSES) as ws:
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
            assert found.entries and changes == SAME


def test_a_new_version_of_the_platform_beside_any_other_change():
    """The rows are those of a rebuild, whichever package changed, whichever comes first, and also when a package was refreshed alone before."""
    def renamed(folder):
        path = folder / "Schemas/UsrOrderStatus/descriptor.json"
        path.write_bytes(path.read_bytes().replace(b'"UsrOrderStatus"', b'"UsrOrderState"'))

    def another(folder):
        shutil.copytree(folder / "Schemas/UsrOrder", folder / "Schemas/UsrOrder9")

    def gone(folder):
        shutil.rmtree(folder / "Schemas/UsrOrderStatus")

    for order in (("UsrA", "UsrB", "UsrC"), ("UsrC", "UsrA", "UsrB"), ("UsrB", "UsrC", "UsrA")):
        fixtures = dict(zip(order, (PAGES, DATA, PROCESSES)))
        objects = next(name for name, source in fixtures.items() if source == PAGES)
        for change in (renamed, another, gone):
            for is_alone in (False, True):
                with workspace(**fixtures) as ws:
                    write(ws / f"packages/{order[2]}/Files/cs/UsrReader.cs", 'class UsrReader { void Run() { var s = new Select(uc).Column("Id").From("UsrOrderStatus") as Select; UsrOrder9 o; } }')
                    ask(ws)
                    if is_alone:
                        shutil.copytree(ws / f"packages/{objects}/Schemas/UsrOrderStatus", ws / f"packages/{objects}/Schemas/UsrOrder8")
                        ask(ws / "packages" / objects)
                    change(ws / "packages" / objects)
                    write(ws / "project.json", '{"environment": {"platformVersion": "8.2.3.1"}}')
                    index_workspace(ws, project=str(ws / "project.json"))
                    found = rows(ws, *TABLES)
                    index_workspace(ws, project=str(ws / "project.json"), rebuild=True)
                    assert found == rows(ws, *TABLES), (order, change.__name__, is_alone)
                    assert in_line(ws)


# ---------- what an entry holds ----------

def test_bindings_resources_and_an_older_format():
    with workspace(UsrPkg=DATA) as ws:
        package = ws / "packages/UsrPkg"
        assert [key["value"] for key in refreshed(package)[0].entries["Data/UsrStatus"]["keys"]] == ["New", "In progress", "Done"]
        columns = [{"ColumnName": "Code", "ColumnUId": "usr-code"}, {"ColumnName": "Name", "ColumnUId": "usr-name"}]
        values = [{"Row": [{"SchemaColumnUId": "usr-code", "Value": value}]} for value in ("UsrFirst", "UsrSecond")]
        bind(package, "UsrStatus", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": columns}, data=values)
        write(package / "Data/UsrStatus/Localization/data.json", json.dumps({"PackageData": values}))  # no rows of its own
        entry = refreshed(package)[0].entries["Data/UsrStatus"]
        assert (entry["rows"], entry["columns"], [key["value"] for key in entry["keys"]]) == (2, ["Code", "Name"], ["UsrFirst", "UsrSecond"])
        write(package / "Resources/UsrOrderStatus.Entity/resource.uk-UA.xml", strings("uk-UA", {"Caption": "x", "UsrOnlyHere": "y"}))
        found, _ = refreshed(package)
        resources = found.entries["UsrOrderStatus"]["resources"]
        assert resources["cultures"][-1] == "uk-UA" and resources["missing"]["uk-UA"] == resources["keys"] - 1 > 0, resources
        said = find_schema(package, "UsrOrderStatus")
        assert "resources:" in said and "Data/UsrStatus (2 rows, UsrPkg)" in said
        with patch.object(Workspace, "text", side_effect=AssertionError("unexpected file read")):
            assert "Data/UsrStatus (2 rows)" in lookups(package)
        changed(ws, "update packages set head = replace(head, '\"format\": 9', '\"format\": 1')", "update nodes set entry = replace(entry, '\"rows\": 2', '\"rows\": 99')")
        assert stored(package).head["format"] == 1 and stored(package).entries["Data/UsrStatus"]["rows"] == 99
        again, _ = refreshed(package)
        assert again.head["format"] == 9 and again.entries["Data/UsrStatus"]["rows"] == 2


def test_captions_in_the_culture_with_the_most_keys():
    with workspace(UsrPkg=OBJECTS) as ws:
        package = ws / "packages/UsrPkg"
        page = PageSchema.create(package, "UsrOrder_FormPage", "UsrOrder")
        page.add_field("UsrName")
        page.save()

        def captions(found):
            field = next(element for element in found.entries["UsrOrder_FormPage"]["elements"] if element["type"] == "crt.Input")
            assert field["parent"] and field["control"].startswith("$"), field
            columns = found.entries["UsrOrder"]["columns"]
            return found.head["culture"], columns["UsrName"], columns["UsrDueDate"], field["caption"]

        assert captions(refreshed(package)[0]) == ("en-US", "Name", "Due date", "Name")
        path = package / "Resources/UsrOrder.Entity/resource.uk-UA.xml"
        write(path, strings("uk-UA", {"Columns.UsrName.Caption": "Nazva", **{f"Columns.UsrFiller{number}.Caption": "x" for number in range(80)}}))
        found, changes = refreshed(package)
        assert captions(found) == ("uk-UA", "Nazva", None, "Nazva") and "UsrOrder_FormPage" in changes["changed"]  # every item is read again
        assert refreshed(package)[1] == SAME
        path.unlink()
        assert captions(refreshed(package)[0]) == ("en-US", "Name", "Due date", "Name")


def test_the_culture_of_the_project_decides_a_tie():
    with workspace(UsrPkg=OBJECTS) as ws:
        package = ws / "packages/UsrPkg"
        for path in sorted(package.glob("Resources/*/resource.en-US.xml")):
            shutil.copy(path, path.with_name("resource.uk-UA.xml"))
        assert refreshed(package)[0].head["culture"] == "en-US"
        for settings, culture in (('{"culture": "uk-UA"}', "uk-UA"), ("{", "en-US")):
            write(ws / "project.json", settings)
            assert refreshed(package)[0].head["culture"] == culture, settings


def test_the_values_of_a_lookup_have_their_captions():
    with workspace(UsrPkg=DATA) as ws:
        package = ws / "packages/UsrPkg"
        columns = [{"ColumnName": "Code", "ColumnUId": "usr-code", "IsKey": True}, {"ColumnName": "Name", "ColumnUId": "usr-name"}]

        def row(code, name=None):
            return {"Row": [{"SchemaColumnUId": "USR-CODE", "Value": code}] + ([{"SchemaColumnUId": "usr-name", "Value": name}] if name else [])}

        def keys():
            return refreshed(package)[0].entries["Data/UsrStatus"]["keys"]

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
            assert done in index_workspace(package, project=str(project)) and stored(package).head["platform"] == version
        assert "up to date" in index_workspace(package) and stored(package).head["platform"] == "8.2.3"
        with patch.object(kinds.CurrentKinds, "stock_lookups", return_value=frozenset()) as asked:
            lookups(package)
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
        assert found.entries["Files/cs/UsrLegacy.cs"]["summary"].endswith(" (cp1251)") and package_lines(package, "object") and not package_lines(package, "page")
        errors = package_lines(package, "error").splitlines()
        assert len(errors) == 3 and "Files/cs/UsrBroken.cs" in errors[0] and "cannot read: UnicodeDecodeError: 'charmap'" in errors[0], errors
        assert "Data/UsrEmpty/data.json: empty file (raised at " in errors[1] and "Data/UsrNoDescriptor/descriptor.json: missing" in errors[2], errors
        tail = f"3 items unreadable (package({package.as_posix()!r}, kind='error') lists them)"
        where = find_schema(package, "UsrOrderStatus")
        assert "bindings: Data/UsrStatus (3 rows" in where and where.endswith(tail) and lookups(package).endswith(tail), where
        assert find_schema(package, "UsrBroken.cs").startswith("Files/cs/UsrBroken.cs  cannot read, in UsrPkg: UnicodeDecodeError")
        log = (ws / ".creatio-index" / store.LOG_NAME).read_text(encoding="utf-8").splitlines()
        assert len(log) == 3 and any("\tUsrPkg\tdata\tData/UsrEmpty\t" in line for line in log), log
        write(package / "Data/UsrEmpty/data.json", '{"PackageData": []}')
        assert "2 items unreadable" in find_schema(package, "UsrOrderStatus")
        answer = index_workspace(package, rebuild=True)
        assert "    unreadable (2): Files/cs/UsrBroken.cs - UnicodeDecodeError" in answer and f"; errors.log: {ws / '.creatio-index' / store.LOG_NAME}" in answer, answer


def test_bindings_without_rows_are_no_errors():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        says = {"Schema": {"Name": "UsrOrderStatus"}, "Columns": [{"ColumnName": "Name", "ColumnUId": "n"}]}
        bind(package, "UsrNull", says, data='{"PackageData": null}')
        bind(package, "UsrNoKey", says, data="{}")
        bind(package, "UsrZero", says, data=b"")
        bind(package, "UsrNoFile", says)
        found = refreshed(package)[0].entries
        assert {key.removeprefix("Data/"): entry["rows"] for key, entry in found.items() if key.startswith("Data/")} == {"UsrNoFile": 0, "UsrNoKey": 0, "UsrNull": 0, "UsrZero": 0}
        assert "bindings: Data/UsrNoFile (0 rows)" in lookups(package)
        bind(package, "UsrZero", says, data="{")
        assert "skipped 1 unreadable items (UsrPkg/Data/UsrZero)" in lookups(package)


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
        assert found.entries[name]["error"] == f"SqlScripts/{name}/{script.name}: {wide}" and found.entries["Files/cs/UsrWide.cs"]["error"] == f"Files/cs/UsrWide.cs: {wide}"
        assert found.entries["UsrWideObject"]["error"] == f"Schemas/UsrWideObject/descriptor.json: {wide}"  # and not what a reader said of its nonsense
        assert found.entries["Data/UsrStates"]["error"] == f"Data/UsrStates/filter.json: {wide}" and "(cp1251)" not in str(found.entries)
        assert seen.entries["UsrOrderStatus"]["error"] == f"Resources/UsrOrderStatus.Entity/resource.mk-MK.xml: {wide}" and "mk-MK" not in seen.head["cultures"]
        assert seen.entries["UsrOrder_FormPage"]["error"].startswith("Schemas/UsrOrder_FormPage/UsrOrder_FormPage.less:15: UnicodeDecodeError: 'charmap'")
        assert find_schema(ws, name).startswith(f"{name}  cannot read, in ")
        write(script, text)
        assert "error" not in refreshed(package)[0].entries[name]


def test_a_mended_file_loses_its_label_in_the_same_process():
    """On purpose: the current tree keeps `(cp1251)` for the life of the process."""
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        path = package / "Files/cs/UsrOld.cs"
        for encoding, labelled, refused in (("cp1251", True, False), ("utf-16", False, True), ("utf-8", False, False)):
            write(path, f"// {HELLO}\nclass UsrOld {{ }}".encode(encoding))
            entry = refreshed(package)[0].entries["Files/cs/UsrOld.cs"]
            assert (entry["summary"].endswith(" (cp1251)"), "error" in entry) == (labelled, refused), encoding


def test_what_a_reader_could_not_say():
    with workspace(UsrPkg=PAGES) as ws:
        package, path = ws / "packages/UsrPkg", "Files/cs/UsrOld.cs"
        write(package / path, f"// {HELLO}".encode("cp1251"))
        with patch.object(kinds.CurrentReaders, "build_item", lambda *given: (Item("object", "Old", "2 columns", None, "M", "u", (), {}, "", "KeyError: 'a'", "ValueError: b"), NOTHING)):
            entry = refreshed(package)[0].entries[path]
        assert (entry["deps"], entry["deps_error"], entry["captions_error"], entry["uid"]) == ([], "KeyError: 'a'", "ValueError: b", "u") and "error" not in entry
        log = (ws / ".creatio-index" / store.LOG_NAME).read_text(encoding="utf-8")
        assert f"\tUsrPkg\tdeps\t{path}\tKeyError: 'a'\n" in log and f"\tUsrPkg\tcaptions\t{path}\tValueError: b\n" in log, log
        with patch.object(kinds.CurrentReaders, "build_item", lambda *given: (Item("csharp", summary="1 lines", error="x.cs:1: broken"), NOTHING)):
            entry = refreshed(package, rebuild=True)[0].entries[path]
        assert entry["error"] == "x.cs:1: broken" and entry["summary"] == "1 lines" and not {"deps", "manager", "uid", "resources"} & entry.keys(), entry


def test_where_an_error_is():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        write(package / "Schemas/UsrOrder/metadata.json", '\ufeff{"MetaData": {"\u0416": 1,, }}')  # the reader's own error: the byte in the file
        write(package / "Schemas/UsrOrderStatus/note.js", b"var a = '\x98';")
        bind(package, "UsrStates", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": [{"IsKey": True}]})  # one of the index: the line that raised
        entries = refreshed(package)[0].entries
        assert re.match(r"Schemas/UsrOrder/metadata\.json:2\d: \w*DecodeError: ", entries["UsrOrder"]["error"]), entries["UsrOrder"]["error"]
        assert entries["UsrOrderStatus"]["error"].startswith("Schemas/UsrOrderStatus/note.js:9: UnicodeDecodeError: 'charmap'")
        assert re.fullmatch(r"KeyError: 'ColumnName' \(raised at build\.py:\d+\)", entries["Data/UsrStates"]["error"]), entries["Data/UsrStates"]["error"]


def test_a_binding_with_two_broken_files_names_the_same_one_after_a_refresh():
    """On purpose: after a refresh that matched the texts again it named the other one."""
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        bind(package, "UsrStates", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": []}, data="{", filter="{}".encode("utf-16"))
        said = refreshed(package)[0].entries["Data/UsrStates"]["error"]
        assert said.startswith("ValueError: Data/UsrStates/data.json: not JSON ("), said
        shutil.copytree(package / "Schemas/UsrOrderStatus", package / "Schemas/UsrOrderStatus2")
        path = package / "Schemas/UsrOrderStatus/metadata.json"
        path.write_bytes(path.read_bytes() + b"\n")
        for rebuild in (False, True):
            assert refreshed(package, rebuild=rebuild)[0].entries["Data/UsrStates"]["error"] == said, rebuild


def test_a_package_whose_dependencies_are_said_badly():
    """On purpose: a refresh ended with a KeyError or a TypeError here. It equals a rebuild."""
    with workspace(UsrPkg=PAGES) as ws:
        path = ws / "packages/UsrPkg/descriptor.json"
        says = json.loads(path.read_text(encoding="utf-8-sig"))
        for number, (given, expected) in enumerate((([{"UId": "1"}, {"Name": "CrtBase"}], ["", "CrtBase"]), (None, []))):
            says["Descriptor"]["DependsOn"] = given
            write(path, json.dumps(says))
            assert refreshed(ws / "packages/UsrPkg")[0].head["depends_on"] == expected
            assert rows(ws, *TABLES) == rebuilt(ws, f"fresh{number}")


def test_folders_without_a_descriptor():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        before = find_schema(ws, "UsrOrder")
        for folder in ("Data/UsrDraft/UsrEmpty", "Schemas/UsrDraft/UsrEmpty"):
            (package / folder).mkdir(parents=True)
        assert find_schema(ws, "UsrOrder") == before and find_schema(ws, "UsrDraft").startswith("no schema named UsrDraft")
        write(package / "Schemas/UsrDraft/metadata.json", "{")
        said = find_schema(ws, "UsrDraft").splitlines()
        assert said[0] == f"skipped {package / 'Schemas/UsrDraft'}: no descriptor.json" and said[1].startswith("UsrDraft  cannot read, in UsrPkg: "), said
        write(package / "Schemas/UsrDraft/descriptor.json", '{"Descriptor": {"UId": "u", "Name": "UsrDraft"}}')
        entry = refreshed(package)[0].entries["UsrDraft"]
        assert entry["kind"] == "?" and "missing ManagerName" in entry["error"] and "uid" not in entry, entry


# ---------- the store ----------

def test_a_store_that_cannot_be_written():
    with workspace(UsrPkg=PAGES) as ws:
        package, db = ws / "packages/UsrPkg", ws / ".creatio-index" / store.STORE_NAME
        ask(ws)
        shutil.copytree(package / "Schemas/UsrOrder", package / "Schemas/UsrOrder3")
        note = "(index stale: built from disk - the store cannot be written here: "
        if os.name == "nt" or os.geteuid():  # root writes a read-only file
            os.chmod(db, stat.S_IREAD)
            try:
                said = find_schema(ws, "UsrOrder3").splitlines()
                assert said[0].startswith(note) and said[1].startswith(f"UsrOrder3  object in UsrPkg  ({package})"), said
                assert "UsrOrder3" not in stored(package).entries
            finally:
                os.chmod(db, stat.S_IREAD | stat.S_IWRITE)
        real = store.SqliteStore.save

        def refuses(self, *given):
            if self.path == db:
                raise sqlite3.OperationalError("attempt to write a readonly database")
            real(self, *given)  # the throwaway store of the call

        with patch.object(store.SqliteStore, "save", refuses):
            made = []
            with patch.object(store.SqliteStore, "throwaway", side_effect=lambda packages, make=store.SqliteStore.throwaway: made.append(make(packages)) or made[-1]):
                for said in (find_schema(ws, "UsrOrder3"), lookups(ws), find_text(ws, "UsrOrder")):
                    assert said.startswith(note), said
            assert len(made) == 3 and not any(one.path.parent.exists() for one in made)  # gone with their calls, and not when Python gets to it
        assert find_schema(ws, "UsrOrder3").startswith("UsrOrder3  object in UsrPkg")


def test_a_damaged_and_an_older_store_are_rebuilt():
    with workspace(UsrPkg=PAGES, UsrPkg2=PAGES) as ws:
        out = index_workspace(ws, stats=True).splitlines()
        db = ws / ".creatio-index" / store.STORE_NAME
        assert sum(line.startswith(f"{db}: ") and f"format {store.STORE_FORMAT}, FTS5 " in line for line in out) == 1 and any(line.startswith("  UsrPkg2: built ") for line in out), out
        assert "packages 2, nodes " in next(line for line in out if line.startswith("  rows: "))
        with patch.object(store, "connect", side_effect=store.connect) as opened:  # one reader for a whole call, not one a package
            assert find_schema(ws, "UsrOrder").startswith("UsrOrder  object in UsrPkg")
            assert [call.kwargs for call in opened.call_args_list] == [{"write": False}]

        def damage():
            for path in db.parent.glob(db.name + "-*"):
                path.unlink()
            db.write_bytes(b"not a database" * 100)

        def damage_the_pages():
            connection = sqlite3.connect(db)
            connection.execute("pragma wal_checkpoint(truncate)")
            connection.execute("pragma journal_mode = delete")
            connection.close()
            raw = db.read_bytes()
            db.write_bytes(raw[:4096] + b"\x55" * (len(raw) - 4096))

        damage()
        out = index_workspace(ws).splitlines()
        assert out[0] == f"{db}: not a store this toolkit reads (file is not a database); rebuilt from disk" and "added" in out[1] and sum("not a store" in line for line in out) == 1, out
        damage()
        assert find_schema(ws, "UsrOrder").startswith("UsrOrder  object in UsrPkg")  # a question mends it as well
        for number, mends in enumerate((lambda: find_schema(ws, "UsrOrder"), lambda: index_workspace(ws))):  # a good header over damaged pages; a question gave up here before, on purpose
            damage_the_pages()
            said = mends()
            assert said.startswith("UsrOrder  object in UsrPkg") if number == 0 else "(database disk image is malformed); rebuilt from disk" in said.splitlines()[0], said
            assert "UsrOrder" in stored(ws / "packages/UsrPkg").entries
        old_index.index_workspace(ws)
        for mends in (find_schema, index_workspace):  # a real store of format 4: that of the current tree has the same tables
            for path in db.parent.glob(db.name + "*"):
                path.unlink()
            shutil.copyfile(db.with_name("index.sqlite"), db)
            said = mends(ws, "UsrOrder").splitlines() if mends is find_schema else mends(ws).splitlines()
            assert said[0].startswith("UsrOrder  object in UsrPkg") if mends is find_schema else said[0] == f"{db}: store format 4, this toolkit writes {store.STORE_FORMAT}; every package rebuilt", said
            assert "up to date" in index_workspace(ws).splitlines()[0] and "UsrOrder" in stored(ws / "packages/UsrPkg2").entries, mends
        old_store.connect(db).close()  # a program of format 4 that was not restarted writes its number, and nothing else changes
        said = index_workspace(ws, stats=True).splitlines()
        assert "up to date" in said[0] and any(f"KB, format {store.STORE_FORMAT}, FTS5 " in line for line in said) and not any("rebuil" in line for line in said), said


def test_an_object_and_a_script_of_one_name():
    """Both are answers, each with what is its own; who uses the name is the same for both, and the answer says so."""
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        alone = find_schema(ws, "UsrOrder", 0).splitlines()
        write(package / "SqlScripts/UsrOrder/descriptor.json", '{"SqlScript": {"UId": "5d2a1c3e-0000-4000-8000-000000000001", "Name": "UsrOrder", "DBEngineType": 2, "InstallType": 1}}')
        write(package / "SqlScripts/UsrOrder/UsrOrder.sql", 'select 1 from "UsrOrderStatus";')
        assert "added: UsrOrder" in index_workspace(ws)
        said = find_schema(ws, "UsrOrder", 0).splitlines()
        script = next(at for at, line in enumerate(said) if line.startswith("UsrOrder  sql in UsrPkg"))
        assert said[0].startswith("UsrOrder is both a schema and an SQL script. ") and said[1:script] == alone  # the object as if it were alone
        used = [line for line in alone if line.startswith(("  dependents: ", "  used by: ", "  mentioned by, uncertain: "))]
        own = [line.strip() for line in said[script + 1:] if line not in used]
        assert len(used) >= 2 and all(line in said[script:] for line in used) and "refers to: UsrOrderStatus (metadata)" in own and not any("Schemas/" in line or line.startswith("resources") for line in own), own
        assert len([line for line in own if "/SqlScripts/UsrOrder/" in line]) == 2
        shutil.rmtree(package / "SqlScripts")
        assert "removed: UsrOrder" in index_workspace(ws) and find_schema(ws, "UsrOrder", 0).splitlines() == alone


def test_a_name_in_two_spellings():
    """A binding, a child and a script name an object otherwise than it spells itself, and a script of another package has its name: one name. Who names it twice counts once."""
    for latin, kind, other, child in ((True, "UsrKind", "usrkind", "UsrSubKind"), (False, "\u0423\u0441\u0440\u0412\u0438\u0434", "\u0443\u0441\u0440\u0432\u0438\u0434", "\u0423\u0441\u0440\u041f\u043e\u0434\u0432\u0438\u0434")):
        with workspace(UsrPkg=PAGES, UsrFar=SCRIPTS) as ws:
            package, far = ws / "packages/UsrPkg", ws / "packages/UsrFar"
            for number, name, parent in ((1, kind, {"UId": "11ab4bcb-9b23-4b6d-9c86-520fae925d75", "Name": "BaseLookup"}), (2, child, {"UId": "5d2a1c3e-0000-4000-8000-000000000001", "Name": other})):
                says = {"UId": f"5d2a1c3e-0000-4000-8000-00000000000{number}", "Name": name, "ManagerName": "EntitySchemaManager", "Parent": parent}
                write(package / "Schemas" / name / "descriptor.json", json.dumps({"Descriptor": says}))
                write(package / "Schemas" / name / "metadata.json", '{"MetaData": {"Schema": {}}}')
            columns = [{"ColumnUId": "5d2a1c3e-0000-4000-8000-000000000009", "ColumnName": "Name", "IsKey": True}]
            bind(package, "UsrKinds", {"Name": "UsrKinds", "Schema": {"Name": other}, "Columns": columns}, data=[{"Row": [{"ColumnName": "Name", "Value": kind}]}])
            write(far / "SqlScripts/UsrView/descriptor.json", '{"SqlScript": {"UId": "5d2a1c3e-0000-4000-8000-000000000003", "Name": "UsrView", "DBEngineType": 2}}')
            write(far / "SqlScripts/UsrView/UsrView.sql", f"select 1 from {kind} union select 2 from {other};")
            index_workspace(ws)

            def block(said):
                assert said.startswith(f"{kind}  object in UsrPkg"), said
                return dict(line.strip().split(": ", 1) for line in said.splitlines() if line.startswith(("  bindings: ", "  dependents: ", "  used by: ")))

            uses = {"bindings": "Data/UsrKinds (1 rows, UsrPkg)", "dependents": f"data Data/UsrKinds (binds); object {child} (parent); sql UsrView, UsrFar (table)",
                    "used by": f"{'UsrView (sql, UsrFar, metadata), ' * latin}{child} (object, uid), UsrKinds (data, metadata)"}  # a text is searched for UIds and Latin names; the child says the UId
            assert all(block(find_schema(ws, asked)) == uses for asked in (kind, other, kind.upper())), block(find_schema(ws, kind))
            said = {line.split()[0]: line for line in lookups(ws, 0).splitlines()[1:]}
            assert said[kind].endswith(f"bindings: Data/UsrKinds (1 rows)  used by {2 + latin}") and f"parent {other} -> BaseLookup" in said[child] and "not" not in said, said

            write(far / "SqlScripts" / other / "descriptor.json", json.dumps({"SqlScript": {"UId": "5d2a1c3e-0000-4000-8000-000000000004", "Name": other, "DBEngineType": 2}}))
            write(far / "SqlScripts" / other / "x.sql", "select 1;")
            said = find_schema(ws, kind).splitlines()  # now the names of the workspace spell it as the script does: nobody is lost, and the object is no user of itself
            assert said[0].startswith(f"{kind} and {other} are one name, of a schema and an SQL script. ")
            assert [line.split("  ")[:2] for line in said[1:] if not line.startswith(" ")] == [[other, "sql in UsrPkg"], [kind, "object in UsrPkg"]], said

            def users(line):  # each block names the packages of the others
                return set(re.split("[;,] ", re.sub(", Usr(Pkg|Far)", "", line)))

            assert all([users(line) for line in said if line.startswith(f"  {title}: ")] == [users(f"  {title}: {named}")] * 2 for title, named in uses.items()), said


def test_a_name_that_begins_another_one():
    """On purpose: a folder of resources that two items claim ends the refresh of the current tree."""
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        write(package / "SqlScripts/UsrOrder.Entity/descriptor.json", '{"SqlScript": {"UId": "5d2a1c3e-0000-4000-8000-000000000001", "Name": "UsrOrder.Entity"}}')
        write(package / "Resources/UsrOrder.Entity.Sql/resource.uk-UA.xml", strings("uk-UA", {"UsrA": "a"}))
        index_workspace(ws)
        entries = stored(package).entries
        assert entries["UsrOrder.Entity"]["resources"]["cultures"] == ["uk-UA"] and "uk-UA" not in entries["UsrOrder"]["resources"]["cultures"]
        assert {node for node, path in rows(ws, "select node, path from files where path like 'Resources/UsrOrder.Entity%'")[0]} == {"UsrOrder", "UsrOrder.Entity"} and "up to date" in index_workspace(ws)


def test_the_scan_and_the_store_name_the_same_schemas():
    """One process, whatever happens to the packages: the schemas a look-up finds are those of the store, with the same UIds."""
    def says(package, name, number, **more):
        write(package / "Schemas" / name / "descriptor.json", json.dumps({"Descriptor": {"UId": f"5D2A1C3E-0000-4000-8000-0000000000{number:02}", "Name": name, "ManagerName": "EntitySchemaManager", **more}}))
        write(package / "Schemas" / name / "metadata.json", '{"MetaData": {"Schema": {}}}')

    def same(ws, *names):
        index_workspace(ws)
        scanned = sorted((schema.name, schema.uid.lower()) for schema in schemas_of(ws))
        assert scanned == rows(ws, "select name, uid from nodes where collection = 'Schemas' order by 1, 2")[0] and [name for name, _ in scanned] == sorted(names), scanned

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        first, second = Path(temp) / "ws", Path(temp) / "other"
        package, far = first / "packages/UsrPkg", first / "packages/UsrFar"
        for folder in (package, far):
            write(folder / "descriptor.json", json.dumps({"Descriptor": {"UId": "u", "Name": folder.name}}))
        says(package, "UsrOrder", 1)
        says(far, "UsrFarOne", 2)
        same(first, "UsrOrder", "UsrFarOne")
        before = schemas_of(first)
        says(package, "UsrOrder", 3, Caption="Order")  # in place: no time of a folder moves
        same(first, "UsrOrder", "UsrFarOne")
        assert schemas_of(first) != before
        says(package, "UsrLine", 4)
        same(first, "UsrOrder", "UsrLine", "UsrFarOne")
        shutil.rmtree(package / "Schemas/UsrOrder")
        same(first, "UsrLine", "UsrFarOne")
        (package / "Schemas/UsrLine").rename(package / "Schemas/UsrRow")
        says(package, "UsrRow", 4)
        same(first, "UsrRow", "UsrFarOne")
        shutil.copytree(first, second, ignore=shutil.ignore_patterns(".creatio-index"))
        shutil.rmtree(far / "Schemas")  # the folder of a package replaced, as a pull does
        says(far, "UsrFarOne", 5)
        says(far, "UsrFarTwo", 6)
        same(first, "UsrRow", "UsrFarOne", "UsrFarTwo")
        same(second, "UsrRow", "UsrFarOne")  # another workspace with the same names, one with another UId
        same(first, "UsrRow", "UsrFarOne", "UsrFarTwo")


# ---------- what lies outside the workspace ----------

def test_the_captions_of_an_installation_are_read_once():
    with workspace(UsrPkg=PAGES) as ws:
        write(ws / "install/CrtBase/Resources/BaseEntity.Entity/resource.en-US.xml", strings("en-US", {"Columns.CreatedOn.Caption": "Created on"}))
        write(ws / "install/CrtBase/Resources/BaseEntity.Entity/resource.uk-UA.xml", strings("uk-UA", {"Columns.CreatedOn.Caption": "x"}))  # no culture of the workspace
        write(ws / "install/CrtCore/descriptor.json", '{"Descriptor": {"PackageVersion": "8.3.2.0"}}')
        (ws / "install/CrtCore/Resources").mkdir()
        write(ws / "project.json", '{"paths": {"platform": "install"}}')
        said = index_workspace(ws).splitlines()
        assert re.fullmatch(r"platform 8\.3\.2\.0: 1 captions of 1 packages \(en-US\) in \d+\.\d s", said[-1]), said
        assert index_workspace(ws / "packages/UsrPkg").splitlines()[-1] == "platform 8.3.2.0: 1 captions, up to date"
        write(ws / "project.json", '{"paths": {"platform": "nowhere"}}')
        said = index_workspace(ws).splitlines()
        assert said[0].startswith("UsrPkg: 5 schemas") and said[-1].startswith("platform: ") and "nowhere: no <Package>.gz archives" in said[-1], said


def test_a_site_beyond_the_workspace():
    def answers(sql):
        if "information_schema" in sql:
            return [{"object": "UsrOrder", "column": "UsrExtraId", "type": "uuid", "length": None}]
        return [] if "with recursive" in sql else [{"name": "UsrFar", "uid": "AA", "manager": "EntitySchemaManager", "package": "UsrFarPkg", "caption": "Far"}]

    def unknown(environment):
        raise RuntimeError(f"no environment {environment}")

    with workspace(UsrPkg=PAGES) as ws:
        with patch.object(door, "site_rows", lambda environment: answers):
            said = index_workspace(ws, env="dev").splitlines()
        assert re.fullmatch(r"site dev \(\d{4}-\d\d-\d\d\): 1 columns beyond the workspace in 1 objects, 1 package not found; no table on the site: UsrOrderStatus, UsrPkg", said[-2]), said
        assert re.fullmatch(r"site dev \(\d{4}-\d\d-\d\d\): 1 schemas beyond the workspace in 1 packages \(prefixes Usr\)", said[-1]), said
        assert re.fullmatch(r"UsrFar  object 'Far'  site: UsrFarPkg \(not in workspace\)  \(dev, \d{4}-\d\d-\d\d\)", find_schema(ws, "usrfar"))
        with patch.object(door, "site_rows", unknown):
            assert index_workspace(ws, env="dev").splitlines()[-1] == "site dev: no environment dev"
        assert find_schema(ws, "UsrFar").startswith("UsrFar  object 'Far'")  # what the last pass found stays


def test_the_prefixes_of_a_flat_folder_of_packages():
    """On purpose: they come from the project.json everything else is read from, and no longer from the folder above."""
    with workspace(UsrPkg=PAGES) as ws:
        flat = ws.parent / "flat"
        shutil.copytree(ws / "packages", flat)
        for folder, prefix in ((ws.parent, "Above"), (flat, "Beside")):
            write(folder / "project.json", json.dumps({"prefixes": [prefix]}))
        with patch.object(door, "site_rows", lambda environment: lambda sql: []):
            assert index_workspace(flat, env="dev").endswith("(prefixes Beside)") and index_workspace(flat / "UsrPkg", env="dev").endswith("(prefixes Beside)")


# ---------- answers ----------

def test_lookups_follow_the_chain_of_parents():
    with workspace(UsrPkg=PAGES) as ws:
        out = lookups(ws)
        assert out.splitlines()[0].startswith("1 lookups in UsrPkg") and "  UsrOrderStatus" in out and "parent BaseLookup" in out, out
        assert "0 own columns" in out and "bindings: none" in out and "used by 1" in out and "mentioned by" not in out and "not decided" not in out, out


def test_the_lines_of_one_package_or_of_all():
    with workspace(UsrB=PAGES, UsrA=SCRIPTS) as ws:
        one, other = (package_lines(ws / "packages" / name) for name in ("UsrA", "UsrB"))
        assert one and other and package_lines(ws) == f"{one}\n{other}" and package_lines(ws, "page").count("\n") == 1 and package_lines(ws, "error") == ""
        shutil.rmtree(ws / "packages/UsrB/Schemas/UsrOrder")
        assert "  object    UsrOrder " in other and "  object    UsrOrder " not in package_lines(ws)  # it looks at the disk first, as every question


def test_long_lists_are_cut_and_continued():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        found = refreshed(package)[0]

        def entry(kind, parent, *refs):
            return {"kind": kind, "parent": parent, "caption": "", "summary": "", "files": {}, "refs": list(refs), "reasons": dict.fromkeys(refs, "uid")}

        schemas = {f"UsrLookup{n}": entry("object", "BaseLookup", "UsrA", "UsrB", "UsrC") for n in range(3)} | {f"UsrUnknown{n}": entry("object", "UsrExternal") for n in range(3)}
        schemas |= {f"UsrUser{n}": entry("page", None, *(f"UsrLookup{m}" for m in range(3))) for n in range(3)}
        entries = {NodeId("UsrPkg", "Schemas", name): entry for name, entry in schemas.items()}
        store.SqliteStore(ws / ".creatio-index" / store.STORE_NAME, ()).save("UsrPkg", found.head, entries)
        states = [State("UsrPkg", found.head)]
        with patch.object(door, "refresh", lambda parts, **given: Refreshed(states, parts.store)):  # the rows are made up: no disk has them
            more = "  ... 2 more; next: offset=1; add limit=0 for all"
            first, whole = find_schema(ws, "UsrLookup0", 1), find_schema(ws, "UsrLookup0", 0)
            assert first.count(more) == 2 and "UsrB" not in first and "UsrUser1" not in first and "UsrC" in whole and "UsrUser2" in whole and "... " not in whole
            page = find_schema(ws, "UsrLookup0", 1, 1)
            assert "refers to: UsrB (uid)" in page and "UsrA" not in page and page.count("  ... 1 more; next: offset=2") == 2, page
            assert lookups(ws, 1).count(more) == 2 and "... " not in lookups(ws, 0)
            page = lookups(ws, 1, 1).splitlines()
            assert page[1].startswith("  UsrLookup1 ") and page[2] == "  ... 1 more; next: offset=2; add limit=0 for all" and page[-2].strip().startswith("UsrUnknown1 "), page


def test_text_in_the_indexed_files():
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        script = package / "Schemas/UsrOrder_FormPage/UsrOrder_FormPage.js"
        write(script, script.read_bytes().replace(b"/**SCHEMA_HANDLERS*/[]", b'/**SCHEMA_HANDLERS*/[{request: "usr.ApproveOrderRequest"}]'))
        said = find_text(ws, r"usr\.ApproveOrderRequest").splitlines()
        assert said[0] == r"1 lines match /usr\.ApproveOrderRequest/ in 1 items" and said[1].startswith("UsrPkg/UsrOrder_FormPage (page) 29: handlers: "), said
        amount = '"A2": "UsrAmount"'
        assert find_text(ws, amount).splitlines()[1] == f"UsrPkg/UsrOrder (object) 56: {amount}," and find_text(ws, amount, "page").startswith("no line matches")
        around = find_text(package, amount, "object", 1).splitlines()
        assert [line.split(") ", 1)[1][:3] for line in around[1:4]] == ["55-", "56:", "57-"], around
        resource = package / "Resources/UsrOrder.Entity/resource.en-US.xml"
        write(resource, resource.read_bytes().replace(b'Value="Order"', b'Value="UsrOnlyInResources"', 1))
        assert find_text(ws, "UsrOnlyInResources").startswith("no line matches") and find_text(ws, "UsrOnlyInResources", "resource").startswith("1 lines match")
        assert len(find_text(ws, '"A2"', "object", limit=2).splitlines()) == 4 and find_text(ws, r"^\s+handlers:", "page").startswith("2 lines match")
        write(package / "Files/cs/UsrImage.cs", b"\0 UsrOnlyHere")  # binary: left alone
        write(package / "Files/cs/UsrLegacy.cs", f"// {HELLO} UsrOnlyHere".encode("cp1251"))
        assert find_text(ws, f"{HELLO} UsrOnlyHere").startswith("1 lines match") and find_text(ws, "UsrOnlyHere").startswith("1 lines match")
        write(package / "Files/cs/UsrBroken.cs", b"\x98 UsrOnlyHere")
        said = find_text(ws, "UsrNowhere")
        assert said.startswith("/UsrNowhere/ not found in what could be read") and "partial: skipped 1 unreadable items (UsrPkg/Files/cs/UsrBroken.cs)" in said, said
        assert "outside scope: skipped 1" in find_text(ws, "UsrNowhere", "page")
        for wrong in ({"pattern": "("}, {"pattern": "x", "context": -1}, {"pattern": "x", "limit": -1}):
            try:
                find_text(ws, **wrong)
            except QueryError:
                continue
            raise AssertionError(wrong)


def test_three_states_table():
    """Each of the four questions across complete, counting broken, non-counting broken, unread file, closed package, and healthy package asked alone."""
    def make_ws():
        ctx = workspace(UsrPkg=PAGES, UsrOther=PROCESSES)
        ws = ctx.__enter__()
        shutil.copytree(ws / "packages/UsrPkg/Schemas/UsrOrder", ws / "packages/UsrPkg/Schemas/UsrUnused")
        path = ws / "packages/UsrPkg/Schemas/UsrUnused/descriptor.json"
        raw = path.read_text(encoding="utf-8-sig").replace("UsrOrder", "UsrUnused")
        raw = re.sub(r'"UId":\s*"[^"]+"', '"UId": "5d2a1c3e-0000-4000-8000-000000000099"', raw, count=1)
        write(path, raw)
        write(ws / "packages/UsrPkg/Schemas/UsrUnused/metadata.json", '{"MetaData": {"Schema": {"A2": "UsrUnused"}}}')
        return ctx, ws

    def ask_all(target, text_kind="", pkg_kind=""):
        return {
            "find_missing": find_schema(target, "UsrNobody"),
            "find_unused": find_schema(target, "UsrUnused"),
            "lookups": lookups(target),
            "find_text": find_text(target, "UsrNowhere", text_kind),
            "package": package_lines(target, pkg_kind),
        }

    # 1. complete
    ctx, ws = make_ws()
    try:
        ans = ask_all(ws)
        assert ans["find_missing"].startswith("no schema named UsrNobody") and "partial:" not in ans["find_missing"], ans["find_missing"]
        assert "used by: nothing in the workspace" in ans["find_unused"] and "partial:" not in ans["find_unused"], ans["find_unused"]
        assert "lookups in UsrOther, UsrPkg" in ans["lookups"] and "skipped" not in ans["lookups"], ans["lookups"]
        assert ans["find_text"].startswith("no line matches /UsrNowhere/") and "skipped" not in ans["find_text"], ans["find_text"]
        assert "UsrUnused" in ans["package"] and "cannot read" not in ans["package"], ans["package"]
    finally:
        ctx.__exit__(None, None, None)

    # 2. one broken item that counts
    ctx, ws = make_ws()
    try:
        write(ws / "packages/UsrPkg/Files/cs/UsrBroken.cs", b"\x98\xff")
        ans = ask_all(ws)
        for key, out in ans.items():
            assert "nothing" not in out.lower() and "no schema named" not in out.lower(), (key, out)
        assert "UsrNobody: not found in what could be read" in ans["find_missing"] and "partial: skipped 1" in ans["find_missing"], ans["find_missing"]
        assert "used by: not found in what could be read" in ans["find_unused"] and "partial: skipped 1" in ans["find_unused"], ans["find_unused"]
        assert "partial: skipped 1" in ans["lookups"], ans["lookups"]
        assert "/UsrNowhere/ not found in what could be read" in ans["find_text"] and "partial: skipped 1" in ans["find_text"], ans["find_text"]
        assert "cannot read:" in ans["package"], ans["package"]
    finally:
        ctx.__exit__(None, None, None)

    # 3. one broken item that does not count (csharp broken while asking page / object)
    ctx, ws = make_ws()
    try:
        write(ws / "packages/UsrPkg/Files/cs/UsrBroken.cs", b"\x98\xff")
        ans = ask_all(ws, text_kind="page", pkg_kind="object")
        assert ans["find_text"].startswith("no line matches /UsrNowhere/") and "outside scope: skipped 1" in ans["find_text"], ans["find_text"]
        assert "UsrUnused" in ans["package"] and "cannot read" not in ans["package"], ans["package"]
        # For find_schema and lookups, any unreadable item can hold a reference so it still counts as partial.
        assert "partial: skipped 1" in ans["find_missing"] and "partial: skipped 1" in ans["lookups"], ans
    finally:
        ctx.__exit__(None, None, None)

    # 4. a file that did not open (Refreshed.unread)
    ctx, ws = make_ws()
    try:
        write(ws / "packages/UsrPkg/Files/cs/UsrMade.cs", "class UsrMade { }")
        real_text = Workspace.text

        def closed_text(self, package, path):
            if path.endswith("UsrMade.cs"):
                raise PermissionError("closed")
            return real_text(self, package, path)

        with patch.object(Workspace, "text", closed_text):
            ans = ask_all(ws)
        for key, out in ans.items():
            assert "(index incomplete:" in out, (key, out)
            assert "nothing" not in out.lower() and "no schema named" not in out.lower(), (key, out)
        assert "UsrNobody: not found in what could be read" in ans["find_missing"], ans["find_missing"]
        assert "used by: not found in what could be read" in ans["find_unused"], ans["find_unused"]
        assert "/UsrNowhere/ not found in what could be read" in ans["find_text"], ans["find_text"]
    finally:
        ctx.__exit__(None, None, None)

    # 5. a package that is closed (Refreshed.unseen)
    ctx, ws = make_ws()
    try:
        ask(ws)
        real_scandir = os.scandir

        def closed_pkg(path="."):
            if Path(path) == ws / "packages/UsrOther/Schemas":
                raise PermissionError("Access is denied")
            return real_scandir(path)

        with patch.object(os, "scandir", closed_pkg):
            ans = ask_all(ws)
        for key, out in ans.items():
            assert "(index stale: UsrOther cannot be looked at, " in out, (key, out)
            assert "nothing" not in out.lower() and "no schema named" not in out.lower(), (key, out)
        assert "UsrNobody: not found in what could be read" in ans["find_missing"], ans["find_missing"]
        assert "used by: not found in what could be read" in ans["find_unused"], ans["find_unused"]
        assert "/UsrNowhere/ not found in what could be read" in ans["find_text"], ans["find_text"]
    finally:
        ctx.__exit__(None, None, None)

    # 6. the package asked for alone while another one is broken
    ctx, ws = make_ws()
    try:
        write(ws / "packages/UsrOther/Files/cs/UsrBroken.cs", b"\x98\xff")
        ans = ask_all(ws / "packages/UsrPkg")
        assert ans["find_missing"] == words.ALONE.format("UsrPkg") + "\nno schema named UsrNobody in UsrPkg", ans["find_missing"]
        assert "used by: nothing in UsrPkg" in ans["find_unused"] and "skipped" not in ans["find_unused"], ans["find_unused"]
        assert "lookups in UsrPkg" in ans["lookups"] and "skipped" not in ans["lookups"], ans["lookups"]
        assert ans["find_text"] == "no line matches /UsrNowhere/ in UsrPkg", ans["find_text"]
        assert "UsrUnused" in ans["package"] and "cannot read" not in ans["package"], ans["package"]
    finally:
        ctx.__exit__(None, None, None)


def test_object_null_or_list_metadata_and_malformed_descriptors():
    """An object whose metadata is `null` or `[]` is an error, not an object without columns; malformed descriptors are skipped without stopping the scan."""
    with workspace(UsrPkg=OBJECTS) as ws:
        package = ws / "packages/UsrPkg"
        for bad in ("null", "[]"):
            write(package / "Schemas/UsrOrder/metadata.json", bad)
            entry = refreshed(package)[0].entries["UsrOrder"]
            assert entry["kind"] == "object" and "expected a JSON object" in entry["error"] and entry["parent"] is None and "deps" not in entry, (bad, entry)
            assert find_schema(ws, "UsrOrder").startswith("UsrOrder  cannot read, in UsrPkg: "), bad
    with workspace(UsrPkg=OBJECTS) as ws:
        package = ws / "packages/UsrPkg"
        for number, raw in enumerate(("null", "[]", '{"Descriptor": null}', '{"Descriptor": []}')):
            write(package / f"Schemas/UsrBad{number}/descriptor.json", raw)
            write(package / f"Schemas/UsrBad{number}/metadata.json", '{"MetaData": {"Schema": {}}}')
        found = refreshed(package)[0].entries
        assert "error" not in found["UsrOrder"] and all("error" in found[f"UsrBad{number}"] for number in range(4)), found
        where = find_schema(ws, "UsrOrder")
        assert where.startswith("UsrOrder  object in UsrPkg") and "partial: skipped 4 unreadable items" in where, where


def test_store_format_10_rebuilds_null_metadata_object():
    with workspace(UsrPkg=OBJECTS) as ws:
        package, db = ws / "packages/UsrPkg", ws / ".creatio-index" / store.STORE_NAME
        assert store.STORE_FORMAT == "14"
        write(package / "Schemas/UsrOrder/metadata.json", "null")
        index_workspace(ws)
        assert "expected a JSON object" in stored(package).entries["UsrOrder"]["error"]
        # Simulate a store written under format 10 that kept UsrOrder as a good object under the current `seen`.
        changed(
            ws,
            "pragma user_version = 10",
            "update meta set value = '10' where key = 'format'",
            "update packages set unreadable = 0, head = replace(head, '\"store\": \"14\"', '\"store\": \"10\"')",
            "update nodes set summary = '6 columns (0 own), parent BaseEntity', parent = 'BaseEntity', "
            "entry = json_remove(entry, '$.error') where name = 'UsrOrder'",
        )
        assert find_schema(ws, "UsrOrder").startswith("UsrOrder  cannot read, in UsrPkg: ")
        assert "expected a JSON object" in stored(package).entries["UsrOrder"]["error"]
        assert rows(ws, "pragma user_version")[0] == [(14,)]


def test_matched_again_gives_the_same_reasons_as_a_build_over_all_fixtures():
    """The names changed and nothing else: every existing item is matched again, and its reasons equal a full rebuild."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        ws = fixture_workspace(Path(temp) / "ws")
        index_workspace(ws)
        pkg = sorted((ws / "packages").iterdir())[0]
        write(pkg / "Files/cs/UsrBrandNewUnusedType.cs", "namespace Usr { public class UsrBrandNewUnusedType { } }\n")
        real_build, built_nodes = kinds.CurrentReaders.build_item, []

        def spy(self, node, *args):
            built_nodes.append(node.name)
            return real_build(self, node, *args)

        with patch.object(kinds.CurrentReaders, "build_item", spy):
            index_workspace(ws)
        assert built_nodes == ["Files/cs/UsrBrandNewUnusedType.cs"], built_nodes  # no existing item was rebuilt
        inc_refs = rows(ws, "select package, collection, node, to_name, reason from refs order by 1, 2, 3, 4")[0]
        inc_reasons = {
            (pkg_name, col, name): (json.loads(entry)["refs"], json.loads(entry)["reasons"])
            for pkg_name, col, name, entry in rows(ws, "select package, collection, name, entry from nodes order by 1, 2, 3")[0]
        }
        assert len(inc_reasons) >= 54 and inc_refs  # all fixture items covered
        index_workspace(ws, rebuild=True)
        ref_refs = rows(ws, "select package, collection, node, to_name, reason from refs order by 1, 2, 3, 4")[0]
        ref_reasons = {
            (pkg_name, col, name): (json.loads(entry)["refs"], json.loads(entry)["reasons"])
            for pkg_name, col, name, entry in rows(ws, "select package, collection, name, entry from nodes order by 1, 2, 3")[0]
        }
        assert inc_refs == ref_refs and inc_reasons == ref_reasons


def test_guessed_edge_and_duplicate_type_stay_uncertain():
    """M1: a bare string in C# stays `literal` (`string [text]`), while SQL `table [text]` in `.sql` or a C# SQL string confirms `metadata`. S2: a type declared in two C# files is never `type`."""
    with workspace(UsrPkg=PAGES, UsrFar=SCRIPTS) as ws:
        pkg, far = ws / "packages/UsrPkg", ws / "packages/UsrFar"
        write(pkg / "Files/cs/UsrSaid.cs", 'namespace Usr { public class UsrSaid { string s = "UsrOrder"; } }\n')
        write(pkg / "Files/cs/UsrSqlInCode.cs", 'namespace Usr { public class UsrSqlInCode { string q = "SELECT 1 FROM \\"UsrOrder\\""; } }\n')
        write(pkg / "SqlScripts/UsrOrderSql/descriptor.json", '{"SqlScript": {"UId": "5d2a1c3e-0000-4000-8000-000000000099", "Name": "UsrOrderSql", "DBEngineType": 2, "InstallType": 1}}')
        write(pkg / "SqlScripts/UsrOrderSql/UsrOrderSql.sql", 'INSERT INTO "UsrOrder" ("Id") VALUES (1);\n')
        write(pkg / "Files/cs/UsrConstants.cs", "namespace Usr.One {\n    public class UsrConstants { public const int Max = 1; }\n}\n")
        write(far / "Files/cs/UsrConstants.cs", "namespace Usr.Two {\n    public class UsrConstants { public const int Max = 2; }\n}\n")
        write(far / "Files/cs/UsrUse.cs", "namespace Usr.Two {\n    public class UsrUse { int n = UsrConstants.Max; }\n}\n")
        index_workspace(ws)
        said_out = find_schema(ws, "Files/cs/UsrSaid.cs", 0)
        assert "object UsrOrder  string  [text]" in said_out and "  mentions, uncertain: UsrOrder (literal)" in said_out and "  refers to:" not in said_out, said_out
        sql_code_out = find_schema(ws, "Files/cs/UsrSqlInCode.cs", 0)
        assert "object UsrOrder  table  [text]" in sql_code_out and "  refers to: UsrOrder (metadata)" in sql_code_out and "  mentions, uncertain:" not in sql_code_out, sql_code_out
        sql_script_out = find_schema(ws, "UsrOrderSql", 0)
        assert "object UsrOrder  table  [text]" in sql_script_out and "  refers to: UsrOrder (metadata)" in sql_script_out and "  mentions, uncertain:" not in sql_script_out, sql_script_out
        order_out = find_schema(ws, "UsrOrder", 0)
        assert "  mentioned by, uncertain: Files/cs/UsrSaid.cs (csharp, literal)" in order_out and "UsrSaid.cs (csharp, metadata)" not in order_out, order_out
        assert "Files/cs/UsrSqlInCode.cs (csharp, metadata)" in order_out and "UsrOrderSql (sql, metadata)" in order_out, order_out
        const_out = find_schema(ws, "Files/cs/UsrConstants.cs", 0)
        assert "  used by: nothing confirmed" in const_out and "  mentioned by, uncertain: Files/cs/UsrUse.cs (csharp, UsrFar, text)" in const_out and "(csharp, type)" not in const_out, const_out
        use_out = find_schema(ws, "Files/cs/UsrUse.cs", 0)
        assert "  mentions, uncertain: Files/cs/UsrConstants.cs (text)" in use_out and "  refers to:" not in use_out, use_out


def test_source_schema_class_used_by_another_item():
    """T12B: a C# class declared under another name in a `SourceCodeSchemaManager` schema is found in exact spelling only; comments declare nothing."""
    with workspace(UsrPkg=PAGES) as ws:
        pkg = ws / "packages/UsrPkg"
        write(pkg / "Schemas/UsrLogic/descriptor.json", '{"Descriptor": {"UId": "5d2a1c3e-0000-4000-8000-000000000077", "Name": "UsrLogic", "ManagerName": "SourceCodeSchemaManager"}}')
        write(pkg / "Schemas/UsrLogic/UsrLogic.cs", "namespace Usr {\n    // the class that matters\n    public static class UsrCalculator { public static int Calc() => 1; }\n    public class Type { }\n}\n")
        write(pkg / "Files/cs/UsrCaller.cs", "namespace Usr {\n    public class UsrCaller { int n = UsrCalculator.Calc(); }\n}\n")
        write(pkg / "Schemas/UsrJsonLower/descriptor.json", '{"Descriptor": {"UId": "5d2a1c3e-0000-4000-8000-000000000078", "Name": "UsrJsonLower", "ManagerName": "EntitySchemaManager"}}')
        write(pkg / "Schemas/UsrJsonLower/metadata.json", '{"MetaData": {"Schema": {"type": "that"}}}')
        write(pkg / "Schemas/UsrJsonExact/descriptor.json", '{"Descriptor": {"UId": "5d2a1c3e-0000-4000-8000-000000000079", "Name": "UsrJsonExact", "ManagerName": "EntitySchemaManager"}}')
        write(pkg / "Schemas/UsrJsonExact/metadata.json", '{"MetaData": {"Schema": {"Type": "ok"}}}')
        index_workspace(ws)
        logic_out = find_schema(ws, "UsrLogic", 0)
        assert "  used by: Files/cs/UsrCaller.cs (csharp, type)" in logic_out, logic_out
        assert "  mentioned by, uncertain: UsrJsonExact (object, literal)" in logic_out and "UsrJsonLower" not in logic_out, logic_out
        caller_out = find_schema(ws, "Files/cs/UsrCaller.cs", 0)
        assert "  refers to: UsrLogic (type)" in caller_out, caller_out


# ---------- wrong or silent (checkpoint D) ----------

def closed_at(name, reading):
    """The file opens until its reading of this number, for this call alone."""
    real, seen = Workspace.text, []

    def text(self, package, path):
        seen.extend([path] if path.endswith(name) else [])
        if path.endswith(name) and len(seen) == reading:
            raise PermissionError(path)
        return real(self, package, path)
    return patch.object(Workspace, "text", text)


def test_a_value_that_is_no_text_costs_its_item_and_no_other():
    """M8, and every other value that goes into a column as it is said."""
    half, ordinary = "\ud800", {"Schema": {"Name": "UsrOrderStatus"}, "Columns": [{"ColumnName": "Name", "ColumnUId": "1", "IsKey": True}]}
    odd = ([1], {"a": 1}, 10**30, half)
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"

        def bound(columns, caption):
            bind(package, "UsrOdd", ordinary | columns, data=json.dumps({"PackageData": [{"Row": [{"ColumnName": "Name", "Value": caption}]}]}))

        def named(field, value, name="UsrOddPage"):
            says = {"UId": "5d2a1c3e-0000-4000-8000-000000000055", "Name": name, "ManagerName": "EntitySchemaManager" if field == "Parent" else "SourceCodeSchemaManager", "Caption": "Odd", "Parent": {"UId": "", "Name": "UsrBase"}}
            write(package / "Schemas/UsrOddPage/descriptor.json", json.dumps({"Descriptor": says | {field: value}}))
            write(package / "Schemas/UsrOddPage/UsrOddPage.cs", "class UsrOddPage { UsrOrder order; }")
            write(package / "Schemas/UsrOddPage/metadata.json", '{"MetaData": {"Schema": {}}}')

        cases = [(f"caption {value!r}", bound, ({}, value), "Data/UsrOdd") for value in odd]
        cases += [("name of an object", bound, ({"Schema": {"Name": half}}, "x"), "Data/UsrOdd"), ("name of a column", bound, ({"Columns": [{"ColumnName": half}]}, "x"), "Data/UsrOdd")]
        cases += [(f"{field} {value!r}", named, (field, {"UId": "", "Name": value} if field == "Parent" else value), "UsrOddPage") for field in ("Caption", "Parent") for value in odd]
        cases += [(f"half a {field}", named, (field, half), "UsrOddPage") for field in ("UId", "Name", "ManagerName")]
        for what, make, given, item in cases:
            make(*given)
            said, entry = find_schema(ws, "UsrOrder"), stored(package).entries[item]
            assert "partial: skipped 1 unreadable items (UsrPkg/" + item in said and said.startswith("UsrOrder  object in UsrPkg"), (what, said)
            assert entry["error"] and (half in given or "no text: " in entry["error"] or "Name" in entry["error"]), (what, entry)
            shutil.rmtree(package / item if item.startswith("Data/") else package / "Schemas" / item)
        for name in ({}, {"name": []}, {"name": 2**70}, {"name": "UsrA", "caption": [1]}, [], 2**70, half):  # a descriptor without rows: no row is read that would stop at the name first
            bind(package, "UsrOdd", {"Columns": [{"ColumnName": name}]})
            said, entry = find_schema(ws, "UsrOrder"), stored(package).entries["Data/UsrOdd"]
            assert "partial: skipped 1 unreadable items (UsrPkg/Data/UsrOdd" in said and entry["error"].startswith("ValueError: Data/UsrOdd/descriptor.json: the name of a column is no text: "), (name, entry)
        shutil.rmtree(package / "Data/UsrOdd")
        bound({}, 5)  # a key that is a number is shown as one
        assert "partial" not in find_schema(ws, "UsrOrder") and stored(package).entries["Data/UsrOdd"]["keys"] == [{"value": 5, "caption": 5}]


def test_an_answer_says_whose_file_did_not_open():
    """M4: when the item is made, and when its texts are only matched again."""
    with workspace(UsrPkg=PAGES) as ws:
        package, item = ws / "packages/UsrPkg", "Files/cs/UsrUse.cs"
        write(package / item, "class UsrUse { UsrOrder value; UsrLater later; }")
        found, lost = f"  used by: {item} (csharp, type)", f"partial: 1 items not read whole (UsrPkg/{item})"
        with closed_at("UsrUse.cs", 2):  # the first is for the table of the names
            said = find_schema(ws, "UsrOrder")
        assert item not in said.split("  used by: ")[1].split("partial")[0] and "nothing" not in said and lost in said, said
        said = find_schema(ws, "UsrOrder")
        assert item in said.split("  used by: ")[1] and "partial" not in said, said
        write(package / "Files/cs/UsrLater.cs", "class UsrLater { }")
        with closed_at("UsrUse.cs", 2):
            said = find_schema(ws, "UsrLater")
        assert "  used by: not found in what could be read" in said and lost in said, said
        with closed_at("UsrUse.cs", 2):
            write(package / "Files/cs/UsrLater.cs", "class UsrLater { } class UsrMore { }\nclass UsrMost { }")
            assert f"  csharp    {item:<36} {'':<34} not read: packages/UsrPkg/{item}" in package_lines(ws, "error")
        assert found in find_schema(ws, "UsrLater") and package_lines(ws, "error") == ""


def test_what_did_not_open_qualifies_the_users_of_a_lookup_and_is_in_the_log():
    """For its text, or for the table of the names."""
    with workspace(UsrPkg=PAGES) as ws:
        item, log = "Files/cs/UsrUse.cs", ws / ".creatio-index" / store.LOG_NAME
        write(ws / "packages/UsrPkg" / item, "class UsrUse { UsrOrderStatus value; }")
        with closed_at("UsrUse.cs", 2):
            said = index_workspace(ws)
        assert f"    not read whole (1): {item} - not read: packages/UsrPkg/{item}; errors.log: " in said and log.read_text(encoding="utf-8").endswith(f"\tUsrPkg\tunread\t{item}\tpackages/UsrPkg/{item}\n"), said
        for number in (2, 1):
            write(ws / "packages/UsrPkg" / item, "class UsrUse { UsrOrderStatus value; }" + "\n" * number)
            with closed_at("UsrUse.cs", number):
                said = lookups(ws)
            assert re.search(r"  bindings: none  used by \d+ in what could be read$", said, re.M), (number, said)
        assert " in what could be read" not in lookups(ws)


def test_edges_that_could_not_be_taken_are_missing_in_an_answer():
    """M9: what a schema is used by, how often a lookup is, and the list of errors. The text of the item is read all the same."""
    with workspace(UsrPkg=PAGES) as ws:
        package = ws / "packages/UsrPkg"
        script = {"UId": "5d2a1c3e-0000-4000-8000-000000000066", "Name": "UsrOther", "DBEngineType": 2, "InstallType": 1}
        write(package / "SqlScripts/UsrOther/UsrOther.sql", 'select * from "UsrOrderStatus"')
        write(package / "SqlScripts/UsrOther/descriptor.json", json.dumps({"SqlScript": script | {"DependsOn": [None]}}))
        lost = "partial: 1 items not read whole (UsrPkg/UsrOther) - 1 items not read whole ("
        assert lost in find_schema(ws, "UsrOrderStatus") and lost in lookups(ws)
        listed = package_lines(ws, "error")
        assert listed.startswith(f"  sql       {'UsrOther':<36} {'':<34} its references: ") and "\n" not in listed, listed
        assert re.search(r"^    not read whole \(1\): UsrOther - its references: .+; errors\.log: ", index_workspace(ws, rebuild=True), re.M)
        write(package / "SqlScripts/UsrBad/descriptor.json", "{")
        assert re.search(r"^    unreadable \(1\): UsrBad - .+; not read whole \(1\): UsrOther - its references: .+; errors\.log: ", index_workspace(ws), re.M)
        shutil.rmtree(package / "SqlScripts/UsrBad")
        assert find_text(ws, "UsrNowhere") == "no line matches /UsrNowhere/ in UsrPkg"
        write(package / "SqlScripts/UsrOther/descriptor.json", json.dumps({"SqlScript": script | {"DependsOn": []}}))
        assert "partial" not in find_schema(ws, "UsrOrderStatus") + lookups(ws) and package_lines(ws, "error") == "" and "UsrOther (sql, metadata)" in find_schema(ws, "UsrOrderStatus")


def test_the_bindings_of_a_lookup_are_those_of_every_package():
    """M6."""
    with workspace(UsrPkg=PAGES, UsrOther=SCRIPTS) as ws:
        says, data = {"Schema": {"Name": "UsrOrderStatus"}, "Columns": []}, json.dumps({"PackageData": [{"Row": []}, {"Row": []}]})
        bind(ws / "packages/UsrOther", "UsrRows", says, data=data)
        assert "  bindings: Data/UsrRows (2 rows, UsrOther)  used by" in lookups(ws)
        bind(ws / "packages/UsrPkg", "UsrOwn", says, data=data)
        assert "  bindings: Data/UsrRows (2 rows, UsrOther), Data/UsrOwn (2 rows)  used by" in lookups(ws)
        bind(ws / "packages/UsrPkg", "UsrOwn", says, data="{")
        assert "  bindings: Data/UsrRows (2 rows, UsrOther)  used by" in lookups(ws) and "partial: skipped 1 unreadable items (UsrPkg/Data/UsrOwn)" in lookups(ws)
        shutil.rmtree(ws / "packages/UsrOther/Data/UsrRows")
        assert "  bindings: not found in what could be read  used by" in lookups(ws)
        shutil.rmtree(ws / "packages/UsrPkg/Data/UsrOwn")
        assert "  bindings: none  used by" in lookups(ws)


def test_a_class_in_a_comment_and_a_uid_in_one():
    """M1 and M3, in a file and in a source code schema."""
    with workspace(UsrPkg=PAGES) as ws:
        package, uid = ws / "packages/UsrPkg", next(schema.uid for schema in schemas_of(ws) if schema.name == "UsrOrder")
        write(package / "Files/cs/UsrGuide.cs", "/*\npublic class UsrGhost {}\n*/\n")
        write(package / "Schemas/UsrLogic/descriptor.json", '{"Descriptor": {"UId": "5d2a1c3e-0000-4000-8000-000000000077", "Name": "UsrLogic", "ManagerName": "SourceCodeSchemaManager"}}')
        write(package / "Schemas/UsrLogic/UsrLogic.cs", "/*\npublic class UsrSpirit {}\n*/\nclass UsrReal { }\n")
        write(package / "Files/cs/UsrLabel.cs", '#region """\nclass UsrLive {}\n#endregion\n')
        write(package / "Files/cs/UsrUse.cs", "class UsrUse { UsrGhost value; UsrSpirit other; UsrLive live; }")
        assert "  used by: Files/cs/UsrUse.cs (csharp, type)" in find_schema(ws, "Files/cs/UsrLabel.cs")
        for name in ("Files/cs/UsrGuide.cs", "UsrLogic"):
            assert "  used by: nothing in the workspace" in find_schema(ws, name), name
        for text, line in ((f"// {uid}a", ""), (f"// a{uid}", ""), (f"// {uid}", "  mentioned by, uncertain: "), (f'class UsrOne {{ string id = "{uid}"; }}', "  used by: ")):
            write(package / "Files/cs/UsrLong.cs", text)
            said = [where for where in find_schema(ws, "UsrOrder", 0).splitlines() if "UsrLong.cs" in where]
            assert (len(said) == 1 and said[0].startswith(line)) if line else not said, (text, said)


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
