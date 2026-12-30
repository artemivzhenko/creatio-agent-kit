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
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import reach  # noqa: E402
import workspace as W  # noqa: E402

from creatio_schemas.entity.catalog import stock  # noqa: E402

from crt_ep.application.index import coordinator  # noqa: E402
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
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { } class UsrNew { }")
        call(ws)
        assert entry(ws, "Data/UsrBroken")["refs"] == []
        is_as_new(ws)


# ---------- the names ----------

def test_a_type_that_arrives_is_found_in_every_package():
    with two_packages() as (ws, base, other):
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { }")
        for package in (base, other):
            put(package / "Files/cs/UsrReader.cs", READER)
        call(ws)
        put(base / "Files/cs/UsrMade.cs", "class UsrMade { } class UsrNew { }")
        call(ws)
        assert [entry(ws, "Files/cs/UsrReader.cs", name)["refs"] for name in ("UsrBase", "UsrNext")] == [["Files/cs/UsrMade.cs"]] * 2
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
    scandir, is_there = os.scandir, {name: getattr(os.path, name) for name in ("exists", "isfile")}
    text = Workspace.text

    def is_in(path) -> bool:
        return folder in Path(path).parents

    def refuse(path=".") -> object:
        if Path(path) == folder or is_in(path):
            raise PermissionError(f"{folder.name} is closed")
        return scandir(path)

    def no_text(self, package, path):
        if is_in(self.folder / package / path):
            raise PermissionError(f"{path} is closed")
        return text(self, package, path)

    with (patch.object(os, "scandir", refuse), patch.object(Workspace, "text", no_text),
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
