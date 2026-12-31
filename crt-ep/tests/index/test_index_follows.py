"""An item is made again when something it was made from is another now: one behaviour each, on small workspaces, through the door.

    python crt-ep/tests/index/test_index_follows.py

The judge (`test_index_oracle.py`) compares everything after everything; here each test says what is followed. After the last call the store has to be a new one,
row for row, and in line with the disk: the call after it makes nothing. Where a second process has to be there: `test_index_stops.py`.
"""

from __future__ import annotations

import io
import itertools
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import reach  # noqa: E402
import workspace as W  # noqa: E402

from creatio_schemas.entity.catalog import stock  # noqa: E402

from crt_ep.application.index import coordinator  # noqa: E402
from crt_ep.application.ports.site import SiteSchema  # noqa: E402
from crt_ep.infrastructure.files import workspace as disk  # noqa: E402
from crt_ep.infrastructure.files.workspace import Workspace  # noqa: E402
from crt_ep.infrastructure.index.store import SqliteStore  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402
from crt_ep.interfaces import index as door  # noqa: E402

_clock = itertools.count(1_900_000_000)
READER = "class UsrReader { UsrNew n; }"


# ---------- a workspace, a call, and what is wanted of it ----------

@contextmanager
def two_packages() -> Iterator[tuple[Path, Path, Path]]:
    with tempfile.TemporaryDirectory(prefix="crt-ep-follows-", ignore_cleanup_errors=True) as temp:
        ws = Path(temp) / "ws"
        yield ws, W.create_package(ws, "UsrBase"), W.create_package(ws, "UsrNext")


def put(path: Path, text: str) -> None:
    """Every writing has a time of its own."""
    W.write_text_raw(path, text)
    second = next(_clock)
    os.utime(path, ns=(second * 10**9, second * 10**9))


def edit(path: Path, old: str, new: str) -> None:
    text = W.read_text_raw(path)
    assert old in text, (path, old)
    put(path, text.replace(old, new))


def call(path: Path, **given) -> tuple[list[tuple[str, str]], str]:
    """(the items that were built, why the store does not have the answer)."""
    built, real = [], coordinator.build

    def counted(files, around, node, *rest):
        built.append((node.package, node.name))
        return real(files, around, node, *rest)

    with patch.object(coordinator, "build", counted):
        if given:
            door.index_workspace(path, **given)
            return built, ""
        with door.refreshed(path) as (_, done, _):
            return built, done.stale or "".join(done.unseen.values())


def entry(ws: Path, name: str, package: str = "UsrBase") -> dict:
    connection = sqlite3.connect(reach.store_path(ws))
    try:
        return json.loads(connection.execute("select entry from nodes where package = ? and name = ?", (package, name)).fetchone()[0])
    finally:
        connection.close()


def edges(ws: Path, name: str, package: str = "UsrBase") -> dict[str, list[str]]:
    return {edge["name"]: edge.get("detail", []) for edge in entry(ws, name, package).get("deps", [])}


def rows(ws: Path) -> dict:
    found = reach.read_store(reach.store_path(ws), ws)
    return {table: sorted(map(repr, found[table])) for table in reach.TABLES}


def is_as_new(ws: Path, *, calls: int = 0) -> None:
    """The store has the rows of a new one, after so many calls more and not before, and nothing is left to do."""
    fresh = ws.with_name(f"fresh-{next(_clock)}")
    shutil.copytree(ws, fresh, ignore=shutil.ignore_patterns(".creatio-index"))
    call(fresh)
    wanted = rows(fresh)
    for number in range(calls):
        assert rows(ws) != wanted, f"it was right after {number} calls"
        call(ws)
    found = rows(ws)
    assert found == wanted, [(table, sorted(set(found[table]) ^ set(wanted[table]))) for table in wanted if found[table] != wanted[table]]
    call(ws)
    assert call(ws) == ([], "") and rows(ws) == wanted, "the call after it makes something"


@contextmanager
def before(owner: object, name: str, act, when=lambda *given: True) -> Iterator[None]:
    """`act` runs once, right before the function does."""
    real, fired = getattr(owner, name), []

    def hooked(*given, **more):
        if not fired and when(*given):
            fired.append(True)
            act()
        return real(*given, **more)

    with patch.object(owner, name, hooked):
        yield
    assert fired, f"{name} was not reached"


@contextmanager
def closed(*names: str, error: type[OSError] = PermissionError, times: int = 99) -> Iterator[None]:
    """These files do not open, so many times. The descriptors of the schemas are read by a function of their own, and the readers behind the bridge by another."""
    real_text, real_read, left = Workspace.text, disk.read_text, {name: times for name in names}

    def refuse(path: str) -> None:
        for name in names:
            if path.endswith(name) and left[name]:
                left[name] -= 1
                raise error(f"{name} is closed")

    def text(self, package, path):
        refuse(f"{package}/{path}")
        return real_text(self, package, path)

    def read(path):
        refuse(Path(path).as_posix())
        return real_read(path)

    with patch.object(Workspace, "text", text), patch.object(disk, "read_text", read):
        yield
    assert all(count < times for count in left.values()), "nobody opened it"


# ---------- what an item was made from ----------

@contextmanager
def small() -> Iterator[Path]:
    """The workspace of the judge."""
    with tempfile.TemporaryDirectory(prefix="crt-ep-follows-", ignore_cleanup_errors=True) as temp:
        ws = W.build_small_workspace(Path(temp) / "ws")
        call(ws)
        yield ws


RULE = "UsrOrder_BasePageBusinessRule"


def test_a_rule_is_read_again_when_its_page_changes():
    """It names neither the object nor the column of the page: it says an attribute, and the page says of what."""
    with small() as ws:
        page = ws / "packages/UsrBase/Schemas/UsrOrder_BasePage/UsrOrder_BasePage.js"
        assert edges(ws, RULE)["UsrOrder"] == ["UsrCode"], edges(ws, RULE)
        edit(page, '"path": "PDS.UsrCode"', '"path": "PDS.UsrNote"')
        call(ws)
        assert edges(ws, RULE)["UsrOrder"] == ["UsrNote"]
        is_as_new(ws)
        W.delete_schema(ws / "packages/UsrBase", "UsrOrder")  # and the object of the page
        call(ws)
        assert "UsrNote" not in edges(ws, RULE).get("UsrOrder", [])
        is_as_new(ws)


def test_a_child_follows_a_lookup_its_parent_has():
    """The child of another package has the column of its parent, and nowhere a word of the object it points at."""
    with small() as ws:
        assert "UsrStatus" in edges(ws, "UsrOrderChild", "UsrNext")
        W.move_schema(ws / "packages/UsrBase", "UsrStatus", ws / "packages/UsrBase", "UsrState")
        call(ws)
        assert {"UsrStatus", "UsrState"} & set(edges(ws, "UsrOrderChild", "UsrNext")) == {"UsrState"}
        is_as_new(ws)


def test_a_layer_follows_its_base():
    with small() as ws:
        assert entry(ws, "UsrOrder", "UsrNext")["summary"].startswith("11 columns")
        W.delete_schema(ws / "packages/UsrBase", "UsrOrder")
        call(ws)
        assert entry(ws, "UsrOrder", "UsrNext")["summary"].startswith("1 columns")
        is_as_new(ws)


def test_a_page_follows_its_parent():
    with small() as ws:
        assert entry(ws, "UsrOrder_FormPage")["parent"] == "UsrOrder"
        edit(ws / "packages/UsrBase/Schemas/UsrOrder_BasePage/UsrOrder_BasePage.js", '"entitySchemaName": "UsrOrder"', '"entitySchemaName": "UsrStatus"')
        call(ws)
        assert entry(ws, "UsrOrder_FormPage")["parent"] == "UsrStatus"
        is_as_new(ws)


def test_a_fetched_base_written_again_is_seen():
    """It lies beside the packages, so no package changes: written, written again without the column, gone."""
    with two_packages() as (ws, base, _):
        W.create_replacing_object(base, "UsrOrder", W.uid("far order"), "Order")
        put(base / "Files/cs/UsrReader.cs", 'class UsrReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrFetched").From("UsrOrder"); } }')
        call(ws)
        fetched = ws / ".creatio-bases/UsrBase/UsrOrder.json"
        for column, said in (("UsrFetched", "UsrFetched"), ("UsrOther", "UsrFetched?"), (None, "UsrFetched?")):
            if column:
                put(fetched, json.dumps({"object": "UsrOrder", "schema": {"D2": [{"A2": column, "UId": W.uid(column)}]}}))
            else:
                fetched.unlink()
            call(ws)
            assert (edges(ws, "Files/cs/UsrReader.cs")["UsrOrder"] == ["UsrFetched"]) == (column == "UsrFetched"), (column, edges(ws, "Files/cs/UsrReader.cs"))
            is_as_new(ws)


def test_a_binding_finds_the_object_that_arrives():
    """The names say nothing of it: an item does not refer to itself, and the binding has the name of the object."""
    with two_packages() as (ws, base, other):
        W.create_binding(base, "UsrLate", "UsrLate")
        call(ws)
        assert not entry(ws, "Data/UsrLate")["deps"][0].get("uid")
        uid = W.create_object(other, "UsrLate", "Late")
        call(ws)
        assert entry(ws, "Data/UsrLate")["deps"][0]["uid"] == uid
        is_as_new(ws)


def test_a_parent_named_by_uid_alone_goes():
    with two_packages() as (ws, base, other):
        uid = W.create_object(base, "UsrParent", "Parent", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        W.create_object(other, "UsrChild", "Child", parent_name="", parent_uid=uid)
        put(other / "Files/cs/UsrReader.cs", 'class UsrReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrCode").From("UsrChild"); } }')
        call(ws)
        assert edges(ws, "Files/cs/UsrReader.cs", "UsrNext")["UsrChild"] == ["UsrCode"]
        W.delete_schema(base, "UsrParent")
        call(ws)
        assert edges(ws, "Files/cs/UsrReader.cs", "UsrNext")["UsrChild"] != ["UsrCode"]
        is_as_new(ws)


def test_a_binding_that_cannot_be_read_refers_to_nothing():
    """Also after the names changed, when the texts of all others are matched again."""
    with two_packages() as (ws, base, _):
        put(base / "Data/UsrBroken/data.json", '{"PackageData": [{"Name": "UsrNew"}]}')
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }")
        call(ws)
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }\nclass UsrNew { }\n")
        call(ws)
        assert entry(ws, "Data/UsrBroken")["refs"] == []
        is_as_new(ws)


# ---------- the names ----------

def test_a_type_that_arrives_is_found_in_every_package():
    with two_packages() as (ws, base, other):
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }\n")
        put(base / "Schemas/UsrLogic/descriptor.json", json.dumps({"Descriptor": {"UId": W.uid("source:UsrLogic"), "Name": "UsrLogic", "ManagerName": "SourceCodeSchemaManager"}}))
        put(base / "Schemas/UsrLogic/UsrLogic.cs", "class UsrLogic { }\n")
        for package in (base, other):
            put(package / "Files/cs/UsrReader.cs", "class UsrReader { UsrNew n; UsrSourceNew s; }\n")
        call(ws)
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }\nclass UsrNew { }\n")
        call(ws)
        assert [entry(ws, "Files/cs/UsrReader.cs", name)["refs"] for name in ("UsrBase", "UsrNext")] == [["Files/cs/UsrMade.cs"]] * 2
        put(base / "Schemas/UsrLogic/UsrLogic.cs", "class UsrLogic { }\nclass UsrSourceNew { }\n")
        call(ws)
        assert [entry(ws, "Files/cs/UsrReader.cs", name)["refs"] for name in ("UsrBase", "UsrNext")] == [["Files/cs/UsrMade.cs", "UsrLogic"]] * 2
        put(base / "Schemas/UsrLogic/UsrLogic.cs", "class UsrLogic { }\n")  # the class moves to another schema: the same names, of another item
        put(base / "Schemas/UsrMoved/descriptor.json", json.dumps({"Descriptor": {"UId": W.uid("source:UsrMoved"), "Name": "UsrMoved", "ManagerName": "SourceCodeSchemaManager"}}))
        put(base / "Schemas/UsrMoved/UsrMoved.cs", "class UsrMoved { }\n")
        call(ws)
        for one, two in (("UsrLogic", "UsrMoved"), ("UsrMoved", "UsrLogic")):
            put(base / f"Schemas/{one}/{one}.cs", f"class {one} {{ }}\nclass UsrSourceNew {{ }}\n")
            put(base / f"Schemas/{two}/{two}.cs", f"class {two} {{ }}\n")
            call(ws)
            assert [entry(ws, "Files/cs/UsrReader.cs", name)["refs"] for name in ("UsrBase", "UsrNext")] == [["Files/cs/UsrMade.cs", one]] * 2, one
        is_as_new(ws)


def test_a_culture_of_the_project_that_is_no_text_is_none():
    """Where no resource says one, that of the project stands in the head."""
    with two_packages() as (ws, base, other):
        put(base / "Files/cs/UsrReader.cs", READER)
        put(ws / "project.json", '{"culture": "\\ud800"}')
        call(ws)
        assert head(ws, "UsrBase")["culture"] == "en-US"
        is_as_new(ws)


def test_an_item_the_store_has_no_row_for_is_matched_as_it_is_built():
    """Its error stays, and what its text names arrives, and goes: each time as in a new store."""
    with two_packages() as (ws, base, other):
        for name, body, given in (("UsrOther", "-- UsrOrder", {"DependsOn": [{"UId": "\ud800", "Name": "UsrFar"}]}), ("UsrTable", 'select * from "UsrOrder"', {"DBEngineType": "\ud800"})):
            put(base / f"SqlScripts/{name}/{name}.sql", body)
            put(base / f"SqlScripts/{name}/descriptor.json", json.dumps({"SqlScript": {"UId": W.uid(name), "Name": name, "DBEngineType": 2, "InstallType": 1} | given}))
        call(ws)
        assert entry(ws, "UsrOther")["error"] and entry(ws, "UsrTable")["error"] and entry(ws, "UsrOther")["refs"] == []
        W.create_object(other, "UsrOrder", "Order")
        call(ws)
        assert [entry(ws, name)["refs"] for name in ("UsrOther", "UsrTable")] == [["UsrOrder"]] * 2 and "no text" in entry(ws, "UsrOther")["error"]
        is_as_new(ws)
        W.delete_schema(other, "UsrOrder")
        call(ws)
        assert entry(ws, "UsrOther")["refs"] == [] and "no text" in entry(ws, "UsrOther")["error"]
        is_as_new(ws)


def test_two_schemas_exchange_their_uids():
    """No item comes or goes, and yet a UId in a text means another one."""
    with two_packages() as (ws, base, other):
        uids = [W.create_page(base, name, name, parent_name="BasePage", parent_uid=W.uid("page"), js_body="define('x', [], function() { return {}; });") for name in ("UsrOnePage", "UsrTwoPage")]
        put(other / "Files/cs/UsrReader.cs", f"class UsrReader {{ /* {uids[0]} */ }}")
        call(ws)
        assert entry(ws, "Files/cs/UsrReader.cs", "UsrNext")["refs"] == ["UsrOnePage"]
        for name, uid in zip(("UsrOnePage", "UsrTwoPage"), reversed(uids)):
            W.change_uid(base, name, uid)
        call(ws)
        assert entry(ws, "Files/cs/UsrReader.cs", "UsrNext")["refs"] == ["UsrTwoPage"]
        is_as_new(ws)


def test_a_descriptor_comes_back():
    """The item was there all the time, without a name."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrNew", "New")
        put(other / "Files/cs/UsrReader.cs", READER)
        path = base / "Schemas/UsrNew/descriptor.json"
        kept = W.read_text_raw(path)
        path.unlink()
        call(ws)
        put(path, kept)
        call(ws)
        assert entry(ws, "Files/cs/UsrReader.cs", "UsrNext")["refs"] == ["UsrNew"]
        is_as_new(ws)


def test_a_descriptor_without_a_uid_gets_one():
    with two_packages() as (ws, base, _):
        uid = W.create_object(base, "UsrOrder", "Order")
        W.create_binding(base, "UsrRows", "UsrOrder")
        path = base / "Schemas/UsrOrder/descriptor.json"
        whole = json.loads(W.read_text_raw(path))
        put(path, json.dumps({"Descriptor": {key: value for key, value in whole["Descriptor"].items() if key != "UId"}}))
        call(ws)
        put(path, json.dumps(whole))
        call(ws)
        assert entry(ws, "Data/UsrRows")["deps"][0]["uid"] == uid
        is_as_new(ws)


# ---------- what did not open, and what was there for a moment ----------

def test_a_file_closed_once_is_tried_again():
    """Closed for the whole call, or for its first reading alone. The answer of that call is without it, and the next one is whole."""
    for path in ("UsrBase/Files/cs/UsrMade.cs", "UsrNext/Files/cs/UsrReader.cs", "UsrBase/Schemas/UsrOrder/descriptor.json", "UsrBase/Resources/UsrOrder.Entity/resource.en-US.xml",
                 "UsrBase/Data/UsrRows/data.json"):
        for times in (99, 1):
            for error in (PermissionError, FileNotFoundError):
                for is_known in (False, True):
                    with two_packages() as (ws, base, other):
                        W.create_object(base, "UsrOrder", "Order")
                        W.create_binding(base, "UsrRows", "UsrOrder")
                        put(base / "Files/cs/UsrMade.cs", "class UsrNew { }")
                        put(other / "Files/cs/UsrReader.cs", READER + " class UsrFar { UsrOrder o; }")
                        if is_known:
                            call(ws)
                            put(ws / "packages" / path, W.read_text_raw(ws / "packages" / path) + " ")
                        with closed(path, error=error, times=times):
                            call(ws)
                        call(ws)
                        assert entry(ws, "Files/cs/UsrReader.cs", "UsrNext")["refs"] == ["Files/cs/UsrMade.cs", "UsrOrder"], (path, times, error, is_known)
                        is_as_new(ws)


@contextmanager
def shut(folder: Path) -> Iterator[None]:
    """The folder does not say what is in it, and what lies in it cannot be asked for or opened, as one that is denied to us. All of it below the bridge, which
    has its own functions in place of those of `pathlib`."""
    scandir, stat, is_there = os.scandir, os.stat, {name: getattr(os.path, name) for name in ("exists", "isfile")}
    text = Workspace.text

    def is_in(path) -> bool:
        return folder in Path(path).parents

    def refuse(path=".") -> object:
        if Path(path) == folder or is_in(path):
            raise PermissionError(f"{folder.name} is closed")
        return scandir(path)

    def no_stat(path, *given, **more):
        if not isinstance(path, int) and is_in(path):
            raise PermissionError(f"{path} is closed")
        return stat(path, *given, **more)

    def no_text(self, package, path):
        if is_in(self.folder / package / path):
            raise PermissionError(f"{path} is closed")
        return text(self, package, path)

    with (patch.object(os, "scandir", refuse), patch.object(os, "stat", no_stat), patch.object(Workspace, "text", no_text),
          patch.object(os.path, "exists", lambda path: not is_in(path) and is_there["exists"](path)), patch.object(os.path, "isfile", lambda path: not is_in(path) and is_there["isfile"](path))):
        yield


def test_a_provider_that_was_closed_when_the_others_were_built():
    """The others are saved without its types all the same, so the names they were matched with have to say so when it opens again: on a new store, and with a reader
    that was edited meanwhile."""
    for is_known in (False, True):
        with two_packages() as (ws, base, other):
            put(base / "Files/cs/UsrReader.cs", READER)
            put(other / "Files/cs/UsrMade.cs", "class UsrNew { }")
            if is_known:
                call(ws)
                put(base / "Files/cs/UsrReader.cs", READER + " ")
            with shut(other / "Files/cs"):
                assert call(ws)[1], "it has to be said"
                assert entry(ws, "Files/cs/UsrReader.cs")["refs"] == []
            call(ws)
            assert entry(ws, "Files/cs/UsrReader.cs")["refs"] == ["Files/cs/UsrMade.cs"], is_known
            is_as_new(ws)


def test_a_base_in_a_closed_folder_is_not_gone():
    """Nothing says whether it is there. The item is tried again until the folder opens, and nobody else is."""
    with two_packages() as (ws, base, other):
        W.create_replacing_object(base, "UsrOrder", W.uid("far order"), "Order")
        put(other / "Files/cs/UsrFar.cs", "class UsrFar { }")
        fetched = ws / ".creatio-bases/UsrBase"
        put(fetched / "UsrOrder.json", json.dumps({"object": "UsrOrder", "schema": {"D2": [{"A2": "UsrFetched", "UId": W.uid("fetched")}]}}))
        with shut(fetched):
            call(ws)
            assert entry(ws, "UsrOrder")["summary"].startswith("0 columns") and call(ws)[0] == [("UsrBase", "UsrOrder")]
        call(ws)
        assert entry(ws, "UsrOrder")["summary"].startswith("1 columns"), entry(ws, "UsrOrder")
        is_as_new(ws)


def test_a_file_that_is_there_only_during_the_call_is_no_row():
    """It comes after the look and goes again: rows of a binding, strings of a culture, a type, a schema."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order")
        W.create_binding(base, "UsrRows", "UsrOrder")
        put(base / "Files/cs/UsrReader.cs", READER)
        brief = [base / "Data/UsrRows/UsrAux/data.json", base / "Resources/UsrOrder.Entity/resource.uk-UA.xml", other / "Files/cs/UsrMade.cs"]

        def come():
            put(brief[0], W.read_text_raw(base / "Data/UsrRows/data.json"))
            put(brief[1], W.resource_xml("uk-UA", {f"UsrS{number}": "x" for number in range(9)}))
            put(brief[2], "class UsrNew { }")
            W.create_object(other, "UsrNew", "New")

        with before(Workspace, "schemas", come):
            call(ws)
        for path in brief:
            path.unlink()
        W.delete_schema(other, "UsrNew")
        assert entry(ws, "Data/UsrRows")["rows"] == 2 and entry(ws, "Files/cs/UsrReader.cs")["refs"] == []
        is_as_new(ws)


def test_a_file_that_is_away_only_during_the_call_is_missed_once():
    """It has its old time when it is back, so nothing on the disk says that it was away."""
    for is_schema in (False, True):
        with two_packages() as (ws, base, other):
            put(base / "Files/cs/UsrReader.cs", READER)
            if is_schema:
                W.create_object(other, "UsrNew", "New")
            else:
                put(other / "Files/cs/UsrMade.cs", "class UsrNew { }")
            call(ws)
            put(base / "Files/cs/UsrReader.cs", READER + " ")
            path = other / ("Schemas/UsrNew/descriptor.json" if is_schema else "Files/cs/UsrMade.cs")
            with before(Workspace, "schemas", lambda: path.rename(path.with_name("away.tmp"))):
                call(ws)
            path.with_name("away.tmp").rename(path)
            call(ws)
            assert entry(ws, "Files/cs/UsrReader.cs")["refs"], is_schema
            is_as_new(ws)


def opens(act) -> object:
    """What the readers behind the bridge open: `act` gives the stream of a path. It goes below the bridge, which keeps the last word."""
    return patch.object(kinds.old_files, "open", kinds._opening(act))


class FailsOnce(io.BytesIO):
    """The file with this end opens, and the first reading of it fails after that."""

    def __init__(self, end: str):
        super().__init__()
        self.end, self.is_done = end, False

    def __call__(self, path, *mode):
        if self.is_done or not Path(path).as_posix().endswith(self.end):
            return open(path, *mode)
        self.is_done = True
        return self

    def read(self, *_size):
        raise OSError("the disk stopped")


def test_a_file_that_opens_and_then_fails_is_tried_again():
    """Its own descriptor, a base that was fetched, and a file of another item whose error a reader catches."""
    for end, name in (("Schemas/UsrOrder/descriptor.json", "UsrOrder"), (".creatio-bases/UsrBase/UsrOrder.json", "UsrOrder"), ("Schemas/UsrOrder/metadata.json", "Files/cs/UsrReader.cs")):
        with two_packages() as (ws, base, _):
            W.create_replacing_object(base, "UsrOrder", W.uid("far order"), "Order", columns=[("UsrCode", W.SHORT_TEXT_UID)])
            put(ws / ".creatio-bases/UsrBase/UsrOrder.json", json.dumps({"object": "UsrOrder", "schema": {"D2": [{"A2": "UsrFetched", "UId": W.uid("fetched")}]}}))
            call(ws)
            if name == "UsrOrder":
                edit(base / "Schemas/UsrOrder/properties.json", "{", "{ ")
            else:
                put(base / "Files/cs/UsrReader.cs", 'class UsrReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrCode").From("UsrOrder"); } }')
            fails = FailsOnce(end)
            with opens(fails):
                call(ws)
            assert fails.is_done, f"nobody read {end}"
            assert {"error", "deps_error"} & set(entry(ws, name)), (end, entry(ws, name))
            assert call(ws)[0] == [("UsrBase", name)], end
            is_as_new(ws)


def test_a_file_that_was_there_and_then_was_not_is_tried_again():
    """Asked for, it was there; opened, it was gone. The look never had it, so only the item can say that it got two answers."""
    with two_packages() as (ws, base, _):
        W.create_replacing_object(base, "UsrOrder", W.uid("far order"), "Order")
        fetched = ws / ".creatio-bases/UsrBase/UsrOrder.json"
        fetched.parent.mkdir(parents=True)

        def goes(path, *mode):
            if Path(path).name == fetched.name:
                fetched.unlink()
            return open(path, *mode)

        with before(Workspace, "schemas", lambda: put(fetched, "{}")), opens(goes):
            call(ws)
        assert not fetched.exists() and "error" in entry(ws, "UsrOrder")
        assert call(ws)[0] == [("UsrBase", "UsrOrder")]
        is_as_new(ws)


def test_an_own_file_that_is_away_only_while_its_item_is_built_is_tried_again():
    """The look, the table of schemas and the texts had it: only the reader was told that it is not there."""
    for name in ("descriptor.json", "metadata.json"):
        with two_packages() as (ws, base, _):
            W.create_object(base, "UsrOrder", "Order", columns=[("UsrCode", W.SHORT_TEXT_UID)])
            path, real = base / "Schemas/UsrOrder" / name, kinds.CurrentReaders.build_item

            def away(self, *given):
                path.rename(ws / "away.tmp")
                try:
                    return real(self, *given)
                finally:
                    (ws / "away.tmp").rename(path)

            with patch.object(kinds.CurrentReaders, "build_item", away):
                call(ws)
            assert entry(ws, "UsrOrder").get("caption") != "Order" or "error" in entry(ws, "UsrOrder"), name
            assert call(ws)[0] == [("UsrBase", "UsrOrder")], name
            is_as_new(ws)


def test_a_store_that_may_not_be_asked_about_is_not_away():
    """Not to be seen for the first head and when the reading begins, and then again: it keeps its version. Closed for good, the question is answered from the disk."""
    late = sorted(set(stock("").entities) - set(stock("8.2.3").entities))[0]
    is_file = os.path.isfile
    for times in (3, 99):  # the first head of each package, and the reading of the first one
        with two_packages() as (ws, base, _):
            W.create_binding(base, "UsrRows", late)
            put(ws / "project.json", json.dumps({"environment": {"platformVersion": "8.2.3"}}))
            call(ws, project=str(ws / "project.json"))
            wanted, asked = rows(ws), []

            def hidden(path):
                return False if Path(path) == reach.store_path(ws) and (asked.append(path), len(asked))[1] <= times else is_file(path)

            with patch.object(os.path, "isfile", hidden), door.refreshed(ws) as (_, done, _):
                assert done.stale and "UsrBase" not in done.unseen and [node.name for node in done.store.entries("UsrBase")] == ["UsrRows"], times
            assert rows(ws) == wanted, times
            call(ws)
            assert rows(ws) == wanted and call(ws) == ([], ""), times


def test_the_stock_objects_of_an_answer_are_those_of_its_rows():
    """Another process brings a lookup of a newer version of the platform, and makes the store for that version, right before the first statement about the objects."""
    late = sorted(set(stock("").lookups) - set(stock("8.2.3").lookups))[0]
    with two_packages() as (ws, base, _):
        W.create_object(base, "UsrOrder", "Order")
        project = ws / "project.json"
        put(project, json.dumps({"environment": {"platformVersion": "8.2.3"}}))
        call(ws, project=str(project))
        wanted = door.lookups(ws)

        def newer():
            W.create_object(base, "UsrKind", "Kind", parent_name=late, parent_uid=stock("").entities.get(late, W.uid(late)))
            put(project, json.dumps({"environment": {"platformVersion": stock_version}}))
            call(ws, project=str(project))

        stock_version = "8.3.2"
        with before(SqliteStore, "objects", newer):
            assert door.lookups(ws) == wanted
        assert "UsrKind" in door.lookups(ws)


def test_a_closed_package_that_another_process_brought_is_in_the_answer():
    """There was no store when this call read its heads. The other process may look at the package, and saves it."""
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        with shut(other), before(Workspace, "look", lambda: reach.cli_call({"op": "refresh_workspace", "workspace": str(ws)})):
            first, second, *_ = door.find_schema(ws, "UsrStatus").splitlines()
        assert first.startswith("(index stale: UsrNext is as it was last seen") and second.startswith("UsrStatus  object in UsrNext"), (first, second)


def lock(ws: Path) -> sqlite3.Connection:
    """The store in the mode where a reader can be locked out, and the connection that will do it."""
    connection = sqlite3.connect(reach.store_path(ws), isolation_level=None)
    connection.execute("pragma journal_mode = delete")
    return connection


def test_a_store_that_is_locked_while_a_package_is_asked_for_is_not_empty():
    """Else the package is made for the newest version of the platform and says that it is in line. Each question of the reading, really locked by another connection.
    Nothing is saved, and the answer of that call is made from the disk for the version that is known."""
    late = sorted(set(stock("").entities) - set(stock("8.2.3").entities))[0]
    for question, number in (("head", 2), ("files", 1), ("made_from", 1), ("entries", 1)):
        with two_packages() as (ws, base, other):
            W.create_binding(base, "UsrRows", late)
            put(ws / "project.json", json.dumps({"environment": {"platformVersion": "8.2.3"}}))
            call(ws, project=str(ws / "project.json"))
            put(base / "Files/cs/UsrMade.cs", "class UsrMade { }")
            connection, wanted, asked, real = lock(ws), rows(ws), [], getattr(SqliteStore, question)

            def locked(store, package):
                if package != "UsrBase" or store.path != reach.store_path(ws) or (asked.append(package), len(asked))[1] != number:
                    return real(store, package)
                store._reader().execute("pragma busy_timeout = 1")
                if question != "head":  # the reading has its state already: only an error of the disk can stop it
                    raise sqlite3.OperationalError("disk I/O error")
                connection.execute("begin exclusive")
                try:
                    return real(store, package)
                finally:
                    connection.execute("rollback")

            with patch.object(SqliteStore, question, locked), door.refreshed(ws) as (_, done, _):
                said = {node.name: entry for node, entry in done.store.entries("UsrBase").items()}
            connection.close()
            assert done.stale and "UsrBase" not in done.unseen and set(said) == {"UsrRows", "Files/cs/UsrMade.cs"} and not said["UsrRows"]["deps"][0].get("uid"), (question, done.stale, said)
            assert [row for row in rows(ws)["nodes"] if "UsrBase" in row] == [row for row in wanted["nodes"] if "UsrBase" in row], question
            call(ws)
            assert not entry(ws, "Data/UsrRows")["deps"][0].get("uid") and entry(ws, "Files/cs/UsrMade.cs") and call(ws) == ([], ""), question


def test_a_store_that_is_locked_for_the_whole_call_is_answered_from_the_disk():
    with two_packages() as (ws, base, _):
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }")
        call(ws)
        connection, real = lock(ws), SqliteStore._reader

        def at_once(store):
            found = real(store)
            if found:
                found.execute("pragma busy_timeout = 1")
            return found

        connection.execute("begin exclusive")
        with patch.object(SqliteStore, "_reader", at_once), door.refreshed(ws) as (_, done, _):
            assert "locked" in done.stale and [node.name for node in done.store.entries("UsrBase")] == ["Files/cs/UsrMade.cs"]
        connection.close()
        is_as_new(ws)


# ---------- the head ----------

def test_the_cultures_of_a_package_are_those_of_its_look():
    """Strings that belong to no item, an empty folder, and more strings in another culture: then every caption is another."""
    with two_packages() as (ws, base, _):
        W.create_object(base, "UsrOrder", "Order", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        call(ws)
        put(base / "Resources/UsrNobody.Entity/resource.uk-UA.xml", W.resource_xml("uk-UA", {"Caption": "x"}))
        call(ws)
        is_as_new(ws)
        (base / "Resources/UsrOrder.Unknown").mkdir()
        call(ws)
        is_as_new(ws)
        put(base / "Resources/UsrNobody.Entity/resource.uk-UA.xml", W.resource_xml("uk-UA", {f"UsrS{number}": "x" for number in range(9)}))
        assert entry(ws, "UsrOrder")["columns"] == {"UsrCode": "UsrCode"}
        call(ws)
        assert entry(ws, "UsrOrder")["columns"] == {"UsrCode": None}
        is_as_new(ws)


def test_an_empty_package_takes_what_the_call_names():
    """Else it is behind in every call that names this version of the platform, and each of them looks at the whole workspace."""
    with two_packages() as (ws, base, _):
        W.create_object(base, "UsrOrder", "Order")
        for version in ("8.2.3", "8.3.2"):
            put(ws / "project.json", json.dumps({"environment": {"platformVersion": version}}))
            call(ws, project=str(ws / "project.json"))
            connection = sqlite3.connect(reach.store_path(ws))
            platforms = [json.loads(head)["platform"] for (head,) in connection.execute("select head from packages")]
            connection.close()
            assert platforms == [version] * 2


def head(ws: Path, package: str) -> dict:
    connection = sqlite3.connect(reach.store_path(ws))
    try:
        return json.loads(connection.execute("select head from packages where name = ?", (package,)).fetchone()[0])
    finally:
        connection.close()


def test_the_head_follows_the_descriptor_of_its_package():
    """Of an empty package as well, and of one that is asked for alone. No item is made again for it."""
    for is_alone in (False, True):
        with two_packages() as (ws, base, other):
            W.create_object(base, "UsrOrder", "Order")
            call(ws)
            for package in (base, other):
                W.set_pkg_descriptor(package, PackageVersion="8.3.0", DependsOn=[{"UId": W.uid("far"), "Name": "UsrFar", "PackageVersion": "1"}])
                assert call(package if is_alone else ws) == ([], "")
                assert (head(ws, package.name)["version"], head(ws, package.name)["depends_on"]) == ("8.3.0", ["UsrFar"]), (package.name, is_alone)
            call(ws)
            is_as_new(ws)


def test_a_descriptor_of_a_package_that_cannot_be_read_is_said_until_it_can():
    """Closed, or no descriptor any more: the head stays as it was, the others go on, and the next call tries again."""
    for is_closed in (True, False):
        with two_packages() as (ws, base, other):
            W.create_object(base, "UsrOrder", "Order")
            call(ws)
            path = base / "descriptor.json"
            whole = W.read_text_raw(path).replace("8.2.3", "8.3.0")
            put(path, whole if is_closed else "{")
            put(other / "Files/cs/UsrFar.cs", "class UsrFar { }")
            with closed("UsrBase/descriptor.json") if is_closed else nullcontext():
                for _ in range(2):
                    with door.refreshed(ws) as (_, done, _):
                        assert set(done.unseen) == {"UsrBase"} and not done.stale and len(done.store.entries("UsrBase")) == 1, is_closed
            assert head(ws, "UsrBase")["version"] == "8.2.3" and entry(ws, "Files/cs/UsrFar.cs", "UsrNext")
            put(path, whole)
            assert call(ws) == ([], "") and head(ws, "UsrBase")["version"] == "8.3.0"
            is_as_new(ws)


def test_what_a_descriptor_says_of_the_wrong_kind_is_an_error_of_its_package():
    """The others are answered; `index` makes them, and then says which file it is."""
    for says in ('{"DependsOn": [null]}', '{"PackageVersion": {}}', '{"DependsOn": [{"Name": 7}]}', '{"Name": null}', '{"DependsOn": 7}', "[]", None,
                 '{"DependsOn": [{"Name": 0}]}', '{"DependsOn": [{"UId": false}]}', '{"DependsOn": false}', '{"DependsOn": {}}',  # what the model would fill in
                 r'{"PackageVersion": "\ud800"}', r'{"Name": "\ud800"}', r'{"DependsOn": [{"Name": "\ud800"}]}'):  # and a text that is none in UTF-8
        with two_packages() as (ws, base, other):
            W.create_object(base, "UsrOrder", "Order")
            W.set_pkg_descriptor(base, DependsOn=[{"UId": W.uid("next"), "Name": "UsrNext"}])
            call(ws)
            whole = W.read_text_raw(base / "descriptor.json")
            put(base / "descriptor.json", "{" if says is None else f'{{"Descriptor": {says}}}')
            put(other / "Files/cs/UsrFar.cs", "class UsrFar { }")
            try:
                door.index_workspace(ws)
                raise AssertionError(says)
            except ValueError as error:
                assert str(error).startswith("packages/UsrBase/descriptor.json: "), (says, error)
            assert entry(ws, "Files/cs/UsrFar.cs", "UsrNext") and head(ws, "UsrBase")["depends_on"] == ["UsrNext"], says
            put(other / "Files/cs/UsrFar.cs", "class UsrFar { int edited; }")
            first, second, *_ = door.find_schema(ws, "UsrFar").splitlines()
            assert first.startswith("(index stale: UsrBase is as it was last seen - it cannot be looked at: packages/UsrBase/descriptor.json: ") and second.startswith("Files/cs/UsrFar.cs"), (says, first)
            put(base / "descriptor.json", whole)
            call(ws)
            is_as_new(ws)


def test_the_strings_of_a_package_asked_for_alone_are_followed():
    """Those that belong to no item, so no item changed: three more in another culture, or a tie that the project decides since the last call."""
    for keys, project in ((3, None), (2, "uk-UA")):
        with two_packages() as (ws, base, _):
            W.create_object(base, "UsrOrder", "Order", columns=[("UsrCode", W.SHORT_TEXT_UID)])
            call(ws)
            if project:
                put(ws / "project.json", json.dumps({"culture": project}))
            put(base / "Resources/UsrNobody.Entity/resource.uk-UA.xml", W.resource_xml("uk-UA", {f"UsrS{number}": "x" for number in range(keys)}))
            call(base)
            assert head(ws, "UsrBase")["culture"] == "uk-UA" and entry(ws, "UsrOrder")["columns"] == {"UsrCode": None}, keys
            call(ws)
            is_as_new(ws)


def test_the_culture_of_the_project_is_followed():
    """Where it decides a tie, for the workspace and for a package alone; the other package has more strings in one culture, and stays."""
    for is_alone in (False, True):
        with two_packages() as (ws, base, other):
            W.create_object(base, "UsrOrder", "Order", columns=[("UsrCode", W.SHORT_TEXT_UID)], extra_cultures={"uk-UA": {"Caption": "Zamovlennya", "Columns.UsrCode.Caption": "Kod"}})
            W.create_object(other, "UsrFar", "Far")
            call(ws)
            for culture, caption in (("uk-UA", "Kod"), ("en-US", "UsrCode")):
                put(ws / "project.json", json.dumps({"culture": culture}))
                assert call(base if is_alone else ws)[0] == [("UsrBase", "UsrOrder")], (culture, is_alone)
                assert head(ws, "UsrBase")["culture"] == culture and entry(ws, "UsrOrder")["columns"] == {"UsrCode": caption}
                assert call(ws) == ([], "")
                is_as_new(ws)


# ---------- a package that went ----------

def packages_in_store(ws: Path) -> set[str]:
    """In any table; the captions as well."""
    connection = sqlite3.connect(reach.store_path(ws))
    try:
        return {name for table, column in (("packages", "name"), *((table, "package") for table in ("nodes", "files", "edges", "refs", "captions"))) for (name,) in connection.execute(f"select {column} from {table}")}
    finally:
        connection.close()


def with_a_guest(base: Path, other: Path) -> None:
    """The second package has a lookup, a binding of it, and a reader of the object of the first one."""
    W.create_object(base, "UsrOrder", "Order")
    W.create_object(other, "UsrStatus", "Status", parent_name="BaseLookup", parent_uid=W.BASE_LOOKUP_UID)
    W.create_binding(other, "UsrRows", "UsrStatus")
    put(other / "Files/cs/UsrReader.cs", 'class UsrReader { void Run(UserConnection uc) { var s = new Select(uc).Column("Id").From("UsrOrder"); } }')
    put(base / "Files/cs/UsrNear.cs", "class UsrNear { UsrStatus s; }")


def test_a_package_that_went_leaves_nothing():
    """Its folder, or only its descriptor. Nobody finds it, its lookup or its reader, and what an installation and a site brought stays."""
    for is_folder in (True, False):
        with two_packages() as (ws, base, other):
            with_a_guest(base, other)
            call(ws)
            store = SqliteStore(reach.store_path(ws), ())
            store.save_platform({"platform_version": "8.3.2"}, [("UsrNext", "UsrStatus", "Caption", "en-US", "Status")])
            store.save_site("dev", "2026-12-30T00:00:00Z", [], [SiteSchema("UsrFar", "aa", "object", "UsrNext", None)])
            store.close()
            assert "UsrStatus" in door.lookups(ws) and "UsrReader.cs" in door.find_schema(ws, "UsrOrder")
            if is_folder:
                shutil.rmtree(other)
            else:
                (other / "descriptor.json").unlink()
            call(ws)
            assert packages_in_store(ws) == {"UsrBase"}
            assert "in UsrNext" not in door.find_schema(ws, "UsrStatus") and "UsrStatus" not in door.lookups(ws) and "UsrReader.cs" not in door.find_schema(ws, "UsrOrder")
            assert (not entry(ws, "Files/cs/UsrNear.cs")["refs"]) == is_folder  # without a descriptor it is no package, and its schemas have names all the same
            store = SqliteStore(reach.store_path(ws), ("UsrBase",))
            assert store.platform() == ({"platform_version": "8.3.2"}, 1) and len(store.on_sites("UsrFar")) == 1
            store.close()
            is_as_new(ws)


def test_a_call_for_one_package_deletes_nothing():
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        shutil.rmtree(other)
        W.create_package(ws, "UsrThird")
        call(base)
        assert packages_in_store(ws) == {"UsrBase", "UsrNext"}
        call(ws)
        assert packages_in_store(ws) == {"UsrBase", "UsrThird"}
        is_as_new(ws)


def test_a_package_that_cannot_be_looked_at_did_not_go():
    """Its folder does not say whether it still has a descriptor: it is named, and what was known of it is the answer. Or only the first asking gets no: then nothing is
    wrong with it."""
    is_file = os.path.isfile
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        wanted = rows(ws)
        with shut(other):
            for ask in (lambda: door.find_schema(ws, "UsrStatus"), lambda: door.lookups(ws)):
                first, *answer = ask().splitlines()
                assert first.startswith("(index stale: UsrNext is as it was last seen") and "UsrStatus" in "".join(answer), (first, answer)
            assert rows(ws)["nodes"] == wanted["nodes"]
        with patch.object(os.path, "isfile", lambda path: Path(path) != other / "descriptor.json" and is_file(path)):
            assert door.find_schema(ws, "UsrStatus").startswith("UsrStatus  object in UsrNext")
        call(ws)
        assert rows(ws) == wanted
        is_as_new(ws)


def test_a_package_whose_folder_is_spelled_otherwise_now_is_one():
    if os.name != "nt":
        return
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        other.rename(other.with_name("away"))
        other.with_name("away").rename(other.with_name("USRNEXT"))
        call(ws)
        assert packages_in_store(ws) == {"UsrBase", "USRNEXT"}
        is_as_new(ws)


def test_a_store_that_refuses_loses_a_package_with_the_next_call():
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        shutil.rmtree(other)
        refused = []
        with patch.object(SqliteStore, "forget", lambda *given: refused.append(1)):
            assert call(ws)[1] == ""
        assert refused and packages_in_store(ws) == {"UsrBase", "UsrNext"}
        assert call(ws) == ([], "") and packages_in_store(ws) == {"UsrBase"}  # though nothing else is to be done
        is_as_new(ws)


def test_a_package_that_arrives_while_another_goes():
    """After our list was made another call finds it and saves it. It stays; and when it is the one that went, the worst is that it is built once more."""
    for name in ("UsrLate", "UsrNext"):
        with two_packages() as (ws, base, other):
            with_a_guest(base, other)
            call(ws)
            shutil.rmtree(other)

            def arrive():
                put(W.create_package(ws, name) / "Files/cs/UsrLate.cs", "class UsrLate { UsrOrder o; }")
                call(ws)

            for moment in ("packages", "forget"):
                with before(SqliteStore, moment, arrive):
                    call(ws)
                if moment == "packages":
                    assert name in packages_in_store(ws)
                call(ws)
                assert packages_in_store(ws) == {"UsrBase", name}
                is_as_new(ws)
                shutil.rmtree(ws / "packages" / name)


def test_a_package_that_comes_back_before_the_last_look_did_not_go():
    """Our list and the list of the disk were without it."""
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        shutil.move(other, ws / "away")
        lists, all_packages = [], Workspace.all_packages

        def listed(self):
            lists.append(all_packages(self))
            return lists[-1]

        def back():
            shutil.move(ws / "away", other)

        with patch.object(Workspace, "all_packages", listed), before(Workspace, "look", back, when=lambda *given: len(lists) == 2):
            door.lookups(ws)
        assert packages_in_store(ws) == {"UsrBase", "UsrNext"}
        call(ws)
        is_as_new(ws)


def test_a_folder_that_may_not_be_asked_about_is_not_guessed_at():
    """The one the caller names: is it a package, or has it packages? Taken for the wrong one it would be a workspace of its own, over the same store."""
    real = os.stat
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        wanted = rows(ws)
        for asked, refused in ((ws / "packages", ws / "packages/descriptor.json"), (ws, ws / "descriptor.json"), (ws, ws / "packages"), (base, base / "descriptor.json")):
            for ask in (door.lookups, door.index_workspace):
                left = [refused]

                def stat(path, *given, **more):
                    if not isinstance(path, int) and left and Path(path) == refused:
                        raise PermissionError(f"{left.pop().name} is closed")
                    return real(path, *given, **more)

                with patch.object(os, "stat", stat):
                    try:
                        ask(asked)
                        raise AssertionError((asked, refused))
                    except PermissionError as error:
                        assert str(error) == f"{refused.name} is closed"
                assert rows(ws) == wanted, (asked, refused)
        assert "UsrStatus" in door.lookups(ws / "packages") and rows(ws) == wanted


def test_a_folder_of_packages_among_the_packages():
    """It is one folder more, empty or not: the workspace is not looked for a second time."""
    for has_guest in (False, True):
        with two_packages() as (ws, base, other):
            with_a_guest(base, other)
            call(ws)
            shutil.rmtree(other)
            (ws / "packages/packages").mkdir()
            if has_guest:
                W.create_object(W.create_package(ws / "packages", "UsrGuest"), "UsrFar", "Far")
            call(ws)
            assert packages_in_store(ws) == {"UsrBase"}, has_guest
            call(base)
            is_as_new(ws)


def test_the_last_package_goes():
    """No call reaches the store: the folder is no workspace any more. Its rows go with the first call for all packages there are again."""
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        for package in (base, other):
            shutil.rmtree(package)
        for ask in (door.lookups, door.index_workspace):
            try:
                ask(ws)
                raise AssertionError("there is nothing to ask")
            except FileNotFoundError as error:
                assert str(error) == f"{ws} is neither a package nor a folder with packages"
        assert packages_in_store(ws) == {"UsrBase", "UsrNext"}
        W.create_package(ws, "UsrThird")
        call(ws)
        assert packages_in_store(ws) == {"UsrThird"}
        is_as_new(ws)


# ---------- the orders of events ----------

def provider(package: Path, name: str = "UsrNew") -> None:
    put(package / "Files/cs/UsrMade.cs", f"class {name} {{ }}")


def world(base: Path, other: Path, name: str = "UsrOld") -> None:
    """A type in the first package, a reader in each."""
    provider(base, name)
    for package in (base, other):
        put(package / "Files/cs/UsrReader.cs", READER)


def test_a_package_refreshed_alone_and_the_workspace_later():
    """The provider alone, also with a rebuild; the reader alone, and then the declaration is taken back, also with its old time."""
    for alone, given in (("UsrBase", {}), ("UsrBase", {"rebuild": True}), ("UsrNext", {})):
        with two_packages() as (ws, base, other):
            world(base, other)
            call(ws)
            made, old = base / "Files/cs/UsrMade.cs", W.read_text_raw(base / "Files/cs/UsrMade.cs")
            stamp = made.stat().st_mtime_ns
            provider(base)
            put(other / "Files/cs/UsrReader.cs", READER + " ")
            call(ws / "packages" / alone, **given)
            if alone == "UsrNext":
                assert entry(ws, "Files/cs/UsrReader.cs", "UsrNext")["refs"] == ["Files/cs/UsrMade.cs"]
                made.write_text(old, encoding="utf-8", newline="")
                os.utime(made, ns=(stamp, stamp))
            call(ws)
            is_as_new(ws)


def test_a_save_that_was_refused():
    """After a type moved, and when the others were made from what was not saved and is taken back."""
    for is_taken_back in (False, True):
        with two_packages() as (ws, base, other):
            world(base, other)
            call(ws)
            provider(base)
            real = SqliteStore.save

            def save(store, package, *given):
                if package == "UsrBase" and store.path == reach.store_path(ws):
                    raise sqlite3.OperationalError("database is locked")
                real(store, package, *given)

            with patch.object(SqliteStore, "save", save):
                assert call(ws)[1] == "database is locked"
            if is_taken_back:
                provider(base, "UsrOld")
            call(ws)
            is_as_new(ws)


def test_a_file_written_at_any_moment_of_the_call():
    """Before the names, before its first reading, before each save, before the last write: the call or the next one has it."""
    is_made = lambda self, package, path: path.endswith("UsrMade.cs")  # noqa: E731
    for owner, name, when in ((Workspace, "schemas", None), (coordinator, "symbols", None), (Workspace, "text", is_made), (coordinator, "build", None),
                              (SqliteStore, "save", lambda self, package, *given: package == "UsrBase"), (SqliteStore, "save", lambda self, package, *given: package == "UsrNext")):
        with two_packages() as (ws, base, other):
            world(base, other)
            call(ws)
            for package in (base, other):  # work for each
                put(package / "Files/cs/UsrReader.cs", READER + " ")
            with before(owner, name, lambda: provider(base), when or (lambda *given: True)):
                call(ws)
            call(ws)
            assert entry(ws, "Files/cs/UsrReader.cs", "UsrNext")["refs"] == ["Files/cs/UsrMade.cs"], name
            is_as_new(ws)


def test_a_call_that_ends_between_two_saves():
    for package in ("UsrBase", "UsrNext"):
        with two_packages() as (ws, base, other):
            world(base, other)
            call(ws)
            provider(base)
            real = SqliteStore.save

            def save(store, name, *given):
                if name == package:
                    raise reach.InjectedStopError("the end")
                real(store, name, *given)

            with patch.object(SqliteStore, "save", save):
                try:
                    call(ws)
                    raise AssertionError("it did not end")
                except reach.InjectedStopError:
                    pass
            call(ws)
            is_as_new(ws)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
