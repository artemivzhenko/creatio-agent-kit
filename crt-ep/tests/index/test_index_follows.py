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
import re
import shutil
import sqlite3
import subprocess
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
from crt_ep.application.ports.store import REFERENCES  # noqa: E402
from crt_ep.domain.package.dependencies import reach as reach_of  # noqa: E402
from crt_ep.domain.schema.identity import NodeId  # noqa: E402
from crt_ep.infrastructure.files import workspace as disk  # noqa: E402
from crt_ep.infrastructure.files.workspace import Workspace  # noqa: E402
from crt_ep.infrastructure.index import store  # noqa: E402
from crt_ep.infrastructure.index.store import STORE_FORMAT, SqliteStore  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402
from crt_ep.interfaces import index as door  # noqa: E402
from crt_ep.interfaces.text.index import ALONE, UNSEEN  # noqa: E402
from crt_ep.shared.errors import QueryError  # noqa: E402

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
        is_as_new(ws, calls=1)  # the reader of the object opened the strings that came, and the object says so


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
        assert first == UNSEEN.format("UsrNext", "UsrNext is closed") and second.startswith("UsrStatus  object in UsrNext"), (first, second)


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
    for says in ('{"DependsOn": [null]}', '{"PackageVersion": {}}', '{"DependsOn": [{"Name": 7}]}', '{"Name": null}', '{"DependsOn": 7}', "[]", None, "[" * 200_000 + "]" * 200_000,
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
            assert first.startswith(UNSEEN.split("{}.")[0].format("UsrBase") + "packages/UsrBase/descriptor.json: ") and second.startswith("Files/cs/UsrFar.cs"), (says, first)
            put(base / "descriptor.json", whole)
            call(ws)
            is_as_new(ws)


def of_package(ws: Path, package: str) -> dict:
    """Everything the store has of it, its head as it was saved."""
    connection = sqlite3.connect(reach.store_path(ws))
    try:
        return {table: connection.execute(f"select * from {table} where {'name' if table == 'packages' else 'package'} = ? order by rowid", (package,)).fetchall()
                for table in ("packages", "nodes", "files", "edges", "refs", "captions")}
    finally:
        connection.close()


def test_a_package_asked_for_alone_is_held_against_the_others():
    """Its base changed in another package, and nothing of its own. The rows of the others stay as they are, also of one that went."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        put(other / "Files/cs/UsrReader.cs", 'class UsrReader { void Run(UserConnection uc) { var s = new Select(uc).Column("UsrCode").From("UsrOrder"); } }')
        put(W.create_package(ws, "UsrThird") / "Files/cs/UsrFar.cs", "class UsrFar { }")
        call(ws)
        assert edges(ws, "Files/cs/UsrReader.cs", "UsrNext") == {"UsrOrder": ["UsrCode"]}
        edit(base / "Schemas/UsrOrder/metadata.json", '"UsrCode"', '"UsrOther"')
        shutil.rmtree(ws / "packages/UsrThird")
        kept = {package: of_package(ws, package) for package in ("UsrBase", "UsrThird")}
        assert call(other) == ([("UsrNext", "Files/cs/UsrReader.cs")], "") and edges(ws, "Files/cs/UsrReader.cs", "UsrNext") == {"UsrOrder": ["UsrCode?"]}
        assert call(other) == ([], "") and {package: of_package(ws, package) for package in kept} == kept
        assert call(ws)[0] == [("UsrBase", "UsrOrder")] and not of_package(ws, "UsrThird")["packages"]
        is_as_new(ws)


def test_an_empty_folder_of_resources_is_seen_in_a_package_asked_for_alone():
    """No file and no stamp says that it came or went."""
    with two_packages() as (ws, base, _):
        W.create_object(base, "UsrOrder", "Order", with_resources=False)
        call(ws)
        assert "resources:" not in door.find_schema(base, "UsrOrder")
        folder = base / "Resources/UsrOrder.Entity"
        for is_there in (True, False):
            folder.mkdir(parents=True) if is_there else folder.rmdir()
            assert ("resources:" in door.find_schema(base, "UsrOrder")) == is_there and call(base) == ([], ""), is_there


def test_a_neighbour_that_cannot_be_looked_at_is_said_and_stops_nothing():
    """Of a package asked for alone: every question answers, says which one it did not see, and never says "nothing"; `index` makes the package and says it as well."""
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        W.create_object(base, "UsrKind", "Kind", parent_name="BaseLookup", parent_uid=W.BASE_LOOKUP_UID)
        call(ws)
        kept, unseen = of_package(ws, "UsrNext"), UNSEEN.format("UsrNext", "UsrNext is closed")
        with shut(other):
            for turn in range(2):
                put(base / "Files/cs/UsrNew.cs", f"class UsrNew{turn} {{ }}")
                lost = "not found in what could be read"
                for said, words in ((door.find_schema(base, "UsrOrder"), f"  used by: {lost}"), (door.find_schema(base, "UsrNobody"), f"UsrNobody: {lost}"), (door.lookups(base), f"  bindings: {lost}  used by 0 in what could be read"),
                                    (door.find_text(base, "UsrNowhere"), f"/UsrNowhere/ {lost}"), (door.package_lines(base), "Files/cs/UsrNew.cs")):
                    assert said.splitlines()[0] == unseen and words in said, said
                said = door.index_workspace(base).splitlines()
                assert unseen in said and any(line.startswith("UsrBase: ") for line in said) and not any(line.startswith("UsrNext: ") for line in said), said
                assert entry(ws, "Files/cs/UsrNew.cs") and entry(ws, "Files/cs/UsrNear.cs")["refs"] == ["UsrStatus"] and call(base) == ([], "UsrNext is closed"), turn
            assert of_package(ws, "UsrNext") == kept
            try:
                door.index_workspace(ws)
                raise AssertionError("the package itself was asked for")
            except PermissionError as error:
                assert str(error) == "UsrNext is closed"
        call(ws)
        is_as_new(ws)


def test_one_process_with_the_package_and_one_with_the_workspace_leave_each_other_in_line():
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        for asked in (other, base):
            path = base / "Schemas/UsrOrder/metadata.json" if asked is other else other / "Files/cs/UsrReader.cs"
            put(path, W.read_text_raw(path) + "\n")
            call(asked)
            assert reach.cli_call({"op": "refresh_workspace", "workspace": str(ws)})["ok"]
            kept = [of_package(ws, package) for package in ("UsrBase", "UsrNext")]
            for path in (base, other, ws, base):
                assert call(path) == ([], "") and reach.cli_call({"op": "refresh_workspace", "workspace": str(ws if path is base else base)})["ok"]
            assert [of_package(ws, package) for package in ("UsrBase", "UsrNext")] == kept, asked.name
        is_as_new(ws)


def test_an_answer_about_one_package_says_that_it_is_of_it_alone():
    """The rows of the others are not asked, so nothing is said of them. Not where there are no others, and not of the workspace."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order")
        W.create_object(base, "UsrKind", "Kind", parent_name="UsrStatus", parent_uid=W.uid("schema:UsrNext:UsrStatus"))
        W.create_object(base, "UsrStage", "Stage", parent_name="BaseLookup", parent_uid=W.BASE_LOOKUP_UID)
        W.create_object(other, "UsrStatus", "Status", parent_name="BaseLookup", parent_uid=W.BASE_LOOKUP_UID)
        W.create_binding(other, "UsrRows", "UsrStage")
        put(other / "Files/cs/UsrReader.cs", 'class UsrReader { void Run(UserConnection uc) { var s = new Select(uc).Column("Id").From("UsrOrder"); } }')
        call(ws)
        alone = ALONE.format("UsrBase")
        assert "  used by: Files/cs/UsrReader.cs (csharp, UsrNext, metadata)" in door.find_schema(ws, "UsrOrder") and ALONE[:10] not in door.find_schema(ws, "UsrOrder") + door.lookups(ws)
        said = door.find_schema(base, "UsrOrder").splitlines()
        assert said[0] == alone and said[-1] == "  used by: nothing in UsrBase", said
        assert door.find_schema(base, "UsrNobody").splitlines() == [alone, "no schema named UsrNobody in UsrBase"]
        said = door.lookups(base).splitlines()
        assert said[:2] == [alone, "1 lookups in UsrBase"] and said[2].endswith("  bindings: none  used by 0") and "  not decided (1; their chain of parents leaves UsrBase and the stock list):" in said and "    UsrKind (parent UsrStatus, UsrBase)" in said, said
        shutil.rmtree(other)
        assert not any("alone" in line for line in (door.find_schema(base, "UsrOrder") + door.lookups(base)).splitlines()) and "used by: nothing in the workspace" in door.find_schema(base, "UsrOrder")


@contextmanager
def standing_in(folder: Path) -> Iterator[None]:
    before = os.getcwd()
    os.chdir(folder)
    try:
        yield
    finally:
        os.chdir(before)


def test_the_layers_of_every_schema_are_in_the_store():
    """Of an item that cannot be read as well, for its descriptor says whose it is. One that says nobody has none: those the look says so of, and one without a manager."""
    with two_packages() as (ws, base, other):
        W.set_pkg_descriptor(other, DependsOn=[{"UId": W.uid("pkg:UsrBase"), "Name": "UsrOldName"}])
        W.create_object(base, "UsrOrder", "Order")
        W.create_object(other, "UsrOrder", "Order")
        W.create_object(other, "UsrBroken", "Broken")
        path, origin = other / "Schemas/UsrOrder/descriptor.json", W.uid("schema:UsrBase:UsrOrder")
        says = json.loads(W.read_text_raw(path))
        says["Descriptor"] |= {"ExtendParent": True, "Parent": {"UId": origin.upper(), "Name": "UsrOrder"}}
        put(path, json.dumps(says))
        put(other / "Schemas/UsrBroken/metadata.json", "{")
        put(other / "Schemas/UsrBare/note.js", "x")
        put(other / "Schemas/UsrNobody/descriptor.json", "{")
        put(other / "Schemas/UsrLost/descriptor.json", '{"Descriptor": {"UId": "u", "Name": "UsrLost"}}')

        def layers() -> dict:
            with door.refreshed(ws) as (parts, done, _):
                said, look = done.store.inventory(), parts.files.look()
                nobody = parts.files.schemas(look)[2]
                assert {look.path(one.node.package, f"Schemas/{one.node.name}/descriptor.json") for one in said.items if one.node.collection == "Schemas" and not one.layer} == nobody | {"packages/UsrNext/Schemas/UsrLost/descriptor.json"}
                assert reach_of(said.packages) == {"UsrBase": set(), "UsrNext": {"UsrBase"}}
                return {one.node.name if one.node.package == "UsrNext" else "own": one.layer and one.layer[1:] for one in said.items}

        manager, own = "EntitySchemaManager", lambda name: W.uid(f"schema:UsrNext:{name}")
        expected = {"own": (origin, manager, None), "UsrOrder": (own("UsrOrder"), manager, origin), "UsrBroken": (own("UsrBroken"), manager, None), "UsrBare": None, "UsrNobody": None, "UsrLost": None}
        assert layers() == expected
        del says["Descriptor"]["ExtendParent"]
        put(path, json.dumps(says))
        assert layers() == expected | {"UsrOrder": (own("UsrOrder"), manager, None)}
        is_as_new(ws)


def inventory(ws: Path):
    with door.refreshed(ws) as (_, done, _):
        return done.store.inventory()


def test_an_item_that_says_whose_it_is_in_no_words_we_know_has_no_layer():
    """A manager that is no text, `ExtendParent` that is no truth value: nothing is made of them, and who it is stands."""
    for key, value in (("ManagerName", ["EntitySchemaManager"]), ("ExtendParent", "false")):
        with two_packages() as (ws, base, _):
            uid = W.create_object(base, "UsrOrder", "Order")
            path = base / "Schemas/UsrOrder/descriptor.json"
            says = json.loads(W.read_text_raw(path))
            says["Descriptor"][key] = value
            put(path, json.dumps(says))
            [item] = inventory(ws).items
            assert (item.layer, item.uid, item.name) == (None, uid, "UsrOrder"), key


def test_a_package_that_cannot_be_given_is_named():
    """Its descriptor is none on the first call, or is none now: what was known of it is no fact of today. Or another process forgot it before the question."""
    for is_known in (False, True):
        with two_packages() as (ws, base, other):
            W.create_object(base, "UsrOrder", "Order")
            put(other / "Files/cs/UsrFar.cs", "class UsrFar { UsrOrder o; }")
            whole = W.read_text_raw(base / "descriptor.json")
            if is_known:
                assert inventory(ws).withheld == ()
            put(base / "descriptor.json", "{")
            said = inventory(ws)
            assert said.withheld == ("UsrBase",) and list(said.packages) == ["UsrNext"] and {item.node.package for item in said.items} == {"UsrNext"} and said.edges == [] and len(said.mentions) == 1
            put(base / "descriptor.json", whole)
            said = inventory(ws)
            assert said.withheld == () and list(said.packages) == ["UsrBase", "UsrNext"] and len(said.items) == 2
            is_as_new(ws)
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order")
        call(ws)
        with before(coordinator, "_forget_gone", lambda: SqliteStore(reach.store_path(ws), ()).forget({"UsrBase"})):
            said = inventory(ws)
        assert said.withheld == ("UsrBase",) and list(said.packages) == ["UsrNext"] and said.items == []
        call(ws)
        put(other / "descriptor.json", "{")  # and both in one call
        with before(coordinator, "_forget_gone", lambda: SqliteStore(reach.store_path(ws), ()).forget({"UsrBase"})):
            assert inventory(ws) == ({}, [], [], [], ("UsrBase", "UsrNext"))


def test_a_layer_is_of_the_descriptor_its_item_was_made_from():
    """It changes after the look, after the schemas were read, or when the item is made: no layer in this call, and the item is behind. The next one has it."""
    for owner, name in ((Workspace, "schemas"), (coordinator, "symbols"), (coordinator, "build"), (kinds.CurrentReaders, "build_item")):
        for is_known in (False, True):
            with two_packages() as (ws, base, other):
                origin = W.create_object(base, "UsrOrder", "Order")
                W.create_object(other, "UsrOrder", "Order")
                path = other / "Schemas/UsrOrder/descriptor.json"
                if is_known:
                    call(ws)
                    put(path, W.read_text_raw(path) + " ")
                says = json.loads(W.read_text_raw(path))
                says["Descriptor"] |= {"UId": W.uid("another"), "ExtendParent": True, "Parent": {"UId": origin, "Name": "UsrOrder"}}
                with before(owner, name, lambda: put(path, json.dumps(says))):
                    first = {item.node.package: item for item in inventory(ws).items}
                assert first["UsrBase"].layer and not first["UsrNext"].layer and first["UsrNext"].missing == REFERENCES, (name, first)
                second = {item.node.package: item for item in inventory(ws).items}["UsrNext"]
                assert second.layer[1:] == (second.uid, "EntitySchemaManager", origin) and second.uid == W.uid("another") and not second.missing
                is_as_new(ws)


def test_two_suppliers_of_one_name_are_told_apart():
    """Two scripts that exchange their UIds: the edge says which one is needed. And a schema says its name, which its folder need not have."""
    with two_packages() as (ws, base, other):
        mine, theirs = W.create_sql(base, "UsrDo", "select 1"), W.create_sql(other, "UsrDo", "select 1")
        W.create_sql(other, "UsrAfter", "select 2", [("UsrDo", mine)])
        uid = W.create_object(base, "UsrItem", "Item")
        (base / "Schemas/UsrItem").rename(base / "Schemas/UsrOrder")
        put(other / "Files/cs/UsrReader.cs", "class UsrReader { UsrItem value; }")

        def supplier() -> list[str]:
            said = inventory(ws)
            [edge] = [edge.edge for edge in said.edges if edge.node.name == "UsrAfter"]
            assert [item.node for item in said.items if item.name in [one.name for one in said.mentions if one.node.name == "Files/cs/UsrReader.cs"]] == [NodeId("UsrBase", "Schemas", "UsrOrder")]
            assert {item.node.name: (item.uid, item.name) for item in said.items if item.node.collection != "SqlScripts"} == {"UsrOrder": (uid, "UsrItem"), "Files/cs/UsrReader.cs": ("", "")}
            return [item.node.package for item in said.items if item.uid == edge.to_uid and item.name == "UsrDo"]

        assert supplier() == ["UsrBase"]
        for package, now in ((base, theirs), (other, mine)):
            path = package / "SqlScripts/UsrDo/descriptor.json"
            edit(path, mine if now == theirs else theirs, now)
        assert supplier() == ["UsrNext"]
        for package in (base, other):
            edit(package / "SqlScripts/UsrDo/descriptor.json", '"Name": "UsrDo"', '"Title": "UsrDo"')
        assert [(item.node.package, item.uid, item.name) for item in inventory(ws).items if item.node.name == "UsrDo"] == [("UsrBase", theirs, ""), ("UsrNext", mine, "")]  # each of the two is kept by itself
        is_as_new(ws)


def test_a_store_in_what_is_looked_at_is_refused():
    """It would be a change of the workspace at every call. Its own folder is left out of the look, and so is one outside."""
    with two_packages() as (ws, base, _):
        W.create_object(base, "UsrOrder", "Order")
        flat = ws.parent / "flat"
        shutil.copytree(ws / "packages", flat)
        for asked, folder in ((ws, base / "Schemas/UsrOrder/UsrStore"), (ws, ws / "UsrStore"), (base, ws), (flat, flat / "UsrStore"), (ws, ws / "UsrStore/../packages/UsrStore")):
            try:
                door.index_workspace(asked, store_folder=folder)
                raise AssertionError(folder)
            except QueryError as error:
                assert str(error) == f"{folder}: the store cannot lie in the workspace, for every call would change what the next one looks at; a folder outside, or {ws if asked != flat else flat}{os.sep}.creatio-index", error
        assert not list(ws.parent.rglob("*.sqlite")) and not list(ws.parent.rglob("UsrStore"))
        for folder in (ws / ".creatio-index", ws / ".creatio-index/UsrStore", ws.parent / "UsrStore", Path(f"{ws}Store")):
            assert "+1 added" in door.index_workspace(ws, store_folder=folder) and "up to date" in door.index_workspace(ws, store_folder=folder), folder


def test_a_package_is_the_same_one_however_its_path_is_typed():
    """Each from a new store: its name, and the folder it lies in, are those of the disk."""
    for at, typed in (("packages/UsrBase", "."), ("packages/UsrBase", "Schemas/.."), ("packages", "UsrBase"), ("packages/UsrNext", "../UsrBase"), ("", "packages/UsrBase/Schemas/.."), ("", "packages/UsrBase")):
        with two_packages() as (ws, base, other):
            W.create_object(base, "UsrOrder", "Order", parent_name="BaseLookup", parent_uid=W.BASE_LOOKUP_UID)
            put(other / "Files/cs/UsrReader.cs", "class UsrReader { UsrOrder f; }")
            with standing_in(ws / at):
                found, listed = door.find_schema(typed, "UsrOrder").splitlines(), door.lookups(typed).splitlines()
            assert found[0] == listed[0] == ALONE.format("UsrBase") and found[-1] == "  used by: nothing in UsrBase" and listed[1] == "1 lookups in UsrBase", (at, typed, found)
            assert sorted(path.parent.relative_to(ws).as_posix() for path in ws.rglob(".creatio-index")) == ["."], (at, typed)
    for at, typed in (("packages", "."), ("packages/UsrBase", ".."), ("packages/UsrBase", "../.."), ("", "."), ("", "packages")):
        with two_packages() as (ws, base, other):
            with standing_in(ws / at):
                assert door.package_lines(typed) == "" and [path.parent for path in ws.rglob(".creatio-index")] == [ws], (at, typed)


def test_a_path_inside_a_package_is_refused_before_a_store_is_made():
    """An item has a descriptor as a package has one, and a folder of items looks like one of packages."""
    with two_packages() as (ws, base, _):
        W.create_object(base, "UsrOrder", "Order")
        W.create_binding(base, "UsrRows", "UsrOrder")
        for inside in ("Schemas/UsrOrder", "Schemas", "Schemas/UsrOrder/metadata.json", "Data/UsrRows", "Data", "Resources", "schemas/usrorder" if os.name == "nt" else "Schemas"):
            for ask in (lambda path: door.find_schema(path, "UsrOrder"), door.lookups, door.index_workspace):
                try:
                    ask(base / inside)
                    raise AssertionError(inside)
                except FileNotFoundError as error:
                    assert str(error) == f"{base / inside} lies in the package UsrBase: ask for the package, {base}, or for its workspace", error
        assert not list(ws.rglob(".creatio-index"))
        nested = ws / "Data/UsrInner"  # a folder of that name that lies in no package is a folder like any other
        shutil.copytree(base, nested / "packages/UsrBase")
        assert "UsrOrder" in door.package_lines(nested)


def test_a_chain_of_parents_that_leaves_the_package_higher_up():
    with two_packages() as (ws, base, other):
        W.create_object(other, "UsrTop", "Top", parent_name="BaseLookup", parent_uid=W.BASE_LOOKUP_UID)
        W.create_object(base, "UsrParent", "Parent", parent_name="UsrTop", parent_uid=W.uid("schema:UsrNext:UsrTop"))
        W.create_object(base, "UsrChild", "Child", parent_name="UsrParent", parent_uid=W.uid("schema:UsrBase:UsrParent"))
        assert door.lookups(base).splitlines()[2:] == ["  not decided (2; their chain of parents leaves UsrBase and the stock list):", "    UsrChild (parent UsrParent, UsrBase)", "    UsrParent (parent UsrTop, UsrBase)"]
        assert door.lookups(ws).startswith("3 lookups in ")


def test_a_call_for_one_package_forgets_none():
    """Though it is the only one left: its path was given, and not that of the workspace. A folder of packages without a name of its own is no other case."""
    for inside in ("ws", "ws/packages"):
        with two_packages() as (ws, base, other):
            for package in (base, other):
                put(package / "Files/cs/UsrMade.cs", f"class {package.name}Made {{ }}")
            if inside == "ws/packages":  # the packages lie in a folder of another name, which is then the workspace
                shutil.move(ws / "packages", ws / "UsrLoose")
                ws, base, other = ws / "UsrLoose", ws / "UsrLoose/UsrBase", ws / "UsrLoose/UsrNext"
            call(ws)
            kept = of_package(ws, "UsrNext")
            shutil.move(other, ws.parent / "away")
            for asked in (lambda: door.index_workspace(base), lambda: door.find_schema(base, "UsrOrder")):
                asked()
                assert kept["packages"] and of_package(ws, "UsrNext") == kept, inside
            shutil.move(ws.parent / "away", other)
            assert call(ws) == ([], ""), inside
            shutil.rmtree(other)
            call(ws)
            assert packages_in_store(ws) == {"UsrBase"}, inside


def test_index_does_not_call_up_to_date_what_it_could_not_check():
    """The neighbour is closed, and a reference to a type of it is dropped meanwhile."""
    with two_packages() as (ws, base, other):
        put(base / "Files/cs/UsrCaller.cs", "class UsrCaller { UsrTarget value; }")
        put(other / "Files/cs/UsrProvider.cs", "class UsrTarget { }")
        call(ws)
        with shut(other):
            for _ in range(2):
                said = door.index_workspace(base)
                assert "UsrBase: 1 schemas, 0 data bindings; not all of it could be checked, so the next call looks again  -> " in said and "up to date" not in said, said
        assert "up to date" in door.index_workspace(base) and entry(ws, "Files/cs/UsrCaller.cs")["refs"] == ["Files/cs/UsrProvider.cs"]


def test_a_program_of_another_format_has_a_store_of_its_own():
    """A copy of the program with the next number runs around every writing of ours: while a package is saved that changed, and while one is confirmed or forgotten. Neither sees what the other wrote."""
    with two_packages() as (ws, base, other), tempfile.TemporaryDirectory() as temp:
        W.create_object(base, "UsrOrder", "Order")
        put(other / "Files/cs/UsrReader.cs", "class UsrReader { UsrOrder o; }")
        put(W.create_package(ws, "UsrThird") / "Files/cs/UsrFar.cs", "class UsrFar { }")
        call(ws)
        shutil.copytree(disk.__file__.partition("infrastructure")[0], Path(temp) / "crt_ep")
        tables, theirs = Path(temp) / "crt_ep/infrastructure/index/tables.py", reach.store_path(ws).with_name(f"crt-ep-{int(STORE_FORMAT) + 1}.sqlite")
        W.write_text_raw(tables, W.read_text_raw(tables).replace(f'STORE_FORMAT = "{STORE_FORMAT}"', f'STORE_FORMAT = "{int(STORE_FORMAT) + 1}"'))
        runs, connect = [], store.connect

        def they() -> None:
            environment = os.environ | {"PYTHONPATH": os.pathsep.join([temp, str(reach.TOOLS)])}
            runs.append(subprocess.run([sys.executable, "-c", "import sys; from crt_ep.interfaces.index import index_workspace; print(index_workspace(sys.argv[1]))", str(other)], cwd=temp, env=environment, capture_output=True, text=True, check=True).stdout)

        def between(path, write=True):
            if not write:
                return connect(path, write=False)
            they()
            connection = connect(path)
            they()
            return connection

        for change in (lambda: put(other / "Files/cs/UsrReader.cs", "class UsrReader { UsrOrder o; }\n"), lambda: put(ws / "packages/UsrThird/note.txt", "x"), lambda: shutil.rmtree(ws / "packages/UsrThird")):
            for ask in (door.find_schema, door.index_workspace):
                change() if ask is door.find_schema else put(base / "note.txt", str(len(runs)))
                began = len(runs)
                with patch.object(store, "connect", between):
                    said = ask(ws, "UsrOrder") if ask is door.find_schema else ask(ws)
                assert len(runs) > began and "stale" not in said and ("  used by: Files/cs/UsrReader.cs (csharp, UsrNext, type)" if ask is door.find_schema else "UsrBase: 1 schemas, 0 data bindings; up to date") in said, said
            is_as_new(ws)
        assert "+1 added" in runs[0] and all("up to date" in said or "~1 changed" in said for said in runs[1:]), runs
        assert [name for (name,) in sqlite3.connect(theirs).execute("select name from packages")] == ["UsrNext"] and packages_in_store(ws) == {"UsrBase", "UsrNext"}


def test_index_does_not_believe_a_head_that_could_not_be_taken_back():
    """The neighbour is closed and the store is locked, so the head says what the last whole look said."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order")
        (other / "Data").mkdir()
        call(ws)
        holder = sqlite3.connect(reach.store_path(ws), isolation_level=None)
        with shut(other / "Data"), patch("crt_ep.infrastructure.index.store.WAIT", 0.1):
            holder.execute("begin immediate")
            try:
                said = door.index_workspace(base)
            finally:
                holder.execute("rollback")
                holder.close()
        assert head(ws, "UsrBase")["seen"] and "not all of it could be checked, so the next call looks again" in said and "up to date" not in said, said
        assert "up to date" in door.index_workspace(base)


def test_the_site_is_not_compared_with_a_workspace_that_was_not_seen_whole():
    """What an earlier pass saved stays. Closed for the whole call, for the look of the pass alone, or a descriptor that did not open, or that opens and is none."""
    with two_packages() as (ws, base, other):
        W.create_object(other, "UsrFar", "Far")
        put(ws / "project.json", '{"prefixes": ["Usr"]}')
        rows = [{"name": name, "uid": W.uid(f"schema:UsrNext:{name}"), "manager": "EntitySchemaManager", "package": "UsrNext", "caption": ""} for name in ("UsrFar", "UsrGone")]
        looks, look = [], Workspace.look

        def second(self):
            looks.append(1)
            with shut(other) if len(looks) == 2 else nullcontext():
                return look(self)

        with patch.object(door, "site_rows", lambda environment: lambda sql: rows if "SysSchema" in sql and "with recursive" not in sql and "information_schema" not in sql else []):
            assert "1 schemas beyond the workspace" in door.index_workspace(base, env="dev")
            put(base / "Files/cs/UsrNew.cs", "class UsrNew { }")
            for closing, what in ((shut(other), "UsrNext"), (patch.object(Workspace, "look", second), "UsrNext"), (closed("UsrFar/descriptor.json"), "packages/UsrNext/Schemas/UsrFar/descriptor.json")):
                with closing:
                    said = door.index_workspace(base, env="dev").splitlines()
                assert said[-1] == f"site dev: not compared, for {what} could not be read: what the workspace has is not known", said
                assert "UsrFar  " not in door.find_schema(base, "UsrFar") and "UsrGone  object  site: UsrNext  (dev, " in door.find_schema(base, "UsrGone"), what
            path = other / "Schemas/UsrFar/descriptor.json"
            whole = W.read_text_raw(path)
            for raw in ("{", "[]", "{}", '{"Descriptor": {}}', '{"Descriptor": ' + "[" * 200_000 + "]" * 200_000 + "}", ""):  # the last one: its files are there, and no descriptor
                put(path, raw) if raw else path.unlink()
                for asked in (ws, base):
                    said = door.index_workspace(asked, env="dev").splitlines()
                    assert said[-1] == "site dev: not compared, for packages/UsrNext/Schemas/UsrFar/descriptor.json could not be read: what the workspace has is not known", (raw[:20], said)
                assert "UsrFar  object  site" not in door.find_schema(ws, "UsrFar"), raw[:20]
            put(path, whole)
            assert "1 schemas beyond the workspace" in door.index_workspace(ws, env="dev")


def test_what_the_workspace_has_is_not_said_to_be_on_the_site_only():
    """It came after the pass: the row of the site stays until the next one, and is no answer about a schema that is shown, readable or not."""
    with two_packages() as (ws, base, other):
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }")
        call(ws)
        store_ = SqliteStore(reach.store_path(ws), ())
        store_.save_site("dev", "2026-12-30T00:00:00Z", [], [SiteSchema("USRFAR", "aa", "object", "UsrNext", None)])
        assert door.find_schema(ws, "UsrFar").startswith("USRFAR  object  site: UsrNext (not in workspace)")
        W.create_object(other, "UsrFar", "Far")
        assert door.find_schema(ws, "UsrFar").startswith("UsrFar  object in UsrNext") and "not in workspace" not in door.find_schema(ws, "UsrFar")
        assert door.find_schema(base, "UsrFar").splitlines() == [ALONE.format("UsrBase"), "USRFAR  object  site: UsrNext  (dev, 2026-12-30)"]  # it has not looked at the others
        put(other / "Schemas/UsrFar/descriptor.json", "{")
        assert "UsrFar  cannot read, in UsrNext" in door.find_schema(ws, "UsrFar") and "not in workspace" not in door.find_schema(ws, "UsrFar")


def test_a_neighbour_that_was_never_seen_is_said_in_words_that_are_true():
    with two_packages() as (ws, base, other):
        put(base / "Files/cs/UsrCaller.cs", "class UsrCaller { UsrTarget value; }")
        put(other / "Files/cs/UsrProvider.cs", "class UsrTarget { }")
        with shut(other):
            said = door.index_workspace(base).splitlines()
        assert UNSEEN.format("UsrNext", "UsrNext is closed") in said and "is missing or as an earlier call saw it" in UNSEEN and not any("last seen" in line for line in said), said


def test_an_item_is_made_from_one_state_of_its_file():
    """It is written between the two readings of one item, or after the look and before an item is only matched again: then it is not whole, and says so. The next call has it."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order")
        W.create_sql(other, "UsrScript", "select 1")
        path = other / "SqlScripts/UsrScript/UsrScript.sql"

        def edited(body):
            return lambda: put(path, body)

        for name, body, moment in (("built", 'select * from "UsrOrder"', lambda act: reach.patch_on_build_item("UsrScript", act)), ("built", "select 1", lambda act: reach.patch_on_build_item("UsrScript", act)),
                                   ("matched", 'select * from "UsrOrder"', lambda act: before(coordinator, "matched_again", act, lambda files, around, node, entry: node.name == "UsrScript"))):
            if name == "matched":
                put(base / "Files/cs/UsrNew.cs", "class UsrNew { }")
            else:
                put(path, W.read_text_raw(path) + "\n")
            with moment(edited(body)):
                said = door.find_schema(ws, "UsrOrder")
            assert "  used by: not found in what could be read" in said or "  used by: UsrScript (sql, UsrNext, metadata)" in said, (name, said)
            assert "partial: 1 items not read whole (UsrNext/UsrScript)" in said and "nothing" not in said, (name, said)
            assert head(ws, "UsrNext")["seen"] == "" and entry(ws, "UsrScript", "UsrNext")["unread"] == ["packages/UsrNext/SqlScripts/UsrScript/UsrScript.sql"]
            said = door.find_schema(ws, "UsrOrder")
            assert ("  used by: UsrScript (sql, UsrNext, metadata)" if "UsrOrder" in body else "  used by: nothing in the workspace") in said and "partial" not in said, (name, said)
            is_as_new(ws)


def test_a_file_that_comes_while_its_item_is_made_is_said():
    """The look did not have it: no reference by name, and an edge out of it."""
    with two_packages() as (ws, base, other):
        W.create_object(base, "UsrOrder", "Order")
        W.create_sql(other, "UsrScript", "select 1")
        path = other / "SqlScripts/UsrScript/UsrScript.sql"
        path.unlink()
        with reach.patch_on_build_item("UsrScript", lambda: put(path, 'select * from "UsrOrder"')):
            said = door.find_schema(ws, "UsrOrder")
        assert "  dependents: sql UsrScript, UsrNext (table)" in said and "  used by: not found in what could be read" in said and "partial: 1 items not read whole (UsrNext/UsrScript)" in said, said
        said = door.find_schema(ws, "UsrOrder")
        assert "  used by: UsrScript (sql, UsrNext, metadata)" in said and "partial" not in said, said
        is_as_new(ws)


def test_an_item_made_from_a_later_state_of_its_base_says_so():
    """The base changes after the look and before its child is made: new facts beside the old stamp."""
    with two_packages() as (ws, base, other):
        W.create_object(other, "UsrParent", "Parent", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        W.create_object(base, "UsrChild", "Child", parent_name="UsrParent", parent_uid=W.uid("schema:UsrNext:UsrParent"))
        path = other / "Schemas/UsrParent/metadata.json"
        with reach.patch_on_build_item("UsrChild", lambda: put(path, W.read_text_raw(path).split("+ MetaData.Schema.D2")[0])):
            said = door.package_lines(ws)
        assert re.search(r"  UsrChild .* 6 columns .*; not read whole$", said, re.M), said
        assert "not read whole" not in door.package_lines(ws)
        is_as_new(ws)


def test_an_item_made_from_a_file_of_a_closed_package_is_made_again():
    """The file was read as it was then, and is another one when the package opens: restored with its old stamp, or left."""
    for is_restored in (True, False):
        with two_packages() as (ws, base, other):
            W.create_object(other, "UsrParent", "Parent", columns=[("UsrCode", W.SHORT_TEXT_UID)])
            (other / "Data").mkdir()
            call(ws)
            path, aside = other / "Schemas/UsrParent/metadata.json", ws / "aside.json"
            whole = W.read_text_raw(path)
            shutil.move(path, aside)
            put(path, whole.split("+ MetaData.Schema.D2")[0])
            W.create_object(base, "UsrChild", "Child", parent_name="UsrParent", parent_uid=W.uid("schema:UsrNext:UsrParent"))
            with shut(other / "Data"):
                assert "6 columns" in door.package_lines(base)
                assert call(base)[0] == [("UsrBase", "UsrChild")]  # until it opens: the file is not the one that is remembered
            if is_restored:
                shutil.move(aside, path)
            assert ("7 columns" if is_restored else "6 columns") in door.package_lines(base) and call(base) == ([], ""), is_restored
            call(ws)
            aside.unlink(missing_ok=True)
            is_as_new(ws)


@contextmanager
def listing_denied(folder: Path) -> Iterator[None]:
    scandir = os.scandir

    def refuse(path="."):
        if Path(path) == folder:
            raise PermissionError(f"{folder.name} is closed")
        return scandir(path)

    with patch.object(os, "scandir", refuse):
        yield


def test_an_item_made_while_the_package_of_its_base_is_closed_is_made_once():
    """The file of the base is as it is remembered."""
    with two_packages() as (ws, base, other):
        W.create_object(other, "UsrParent", "Parent", columns=[("UsrCode", W.SHORT_TEXT_UID)])
        (other / "Data").mkdir()
        call(ws)
        W.create_object(base, "UsrChild", "Child", parent_name="UsrParent", parent_uid=W.uid("schema:UsrNext:UsrParent"))
        with shut(other / "Data"):
            assert [call(base)[0] for _ in range(2)] == [[("UsrBase", "UsrChild")], []]
        assert call(base) == call(ws) == ([], "")
        is_as_new(ws)
        put(base / "Schemas/UsrChild/metadata.json", W.read_text_raw(base / "Schemas/UsrChild/metadata.json") + "\n")
        with listing_denied(other / "Schemas/UsrParent"):  # its files open all the same, and the look has not seen them
            assert [call(base)[0] for _ in range(2)] == [[("UsrBase", "UsrChild")], []] and "7 columns" in door.package_lines(base)
            assert "could not be read" not in door.index_workspace(base)
        assert call(base) == call(ws) == ([], "")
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
                assert first.startswith("(index stale: UsrNext cannot be looked at: ") and "UsrStatus" in "".join(answer), (first, answer)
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
    """Our list was without it."""
    with two_packages() as (ws, base, other):
        with_a_guest(base, other)
        call(ws)
        shutil.move(other, ws / "away")
        listed, packages = [], SqliteStore.packages

        def stored(self):
            listed.append(packages(self))
            return listed[-1]

        def back():
            shutil.move(ws / "away", other)

        with patch.object(SqliteStore, "packages", stored), before(Workspace, "look", back, when=lambda *given: listed):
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
