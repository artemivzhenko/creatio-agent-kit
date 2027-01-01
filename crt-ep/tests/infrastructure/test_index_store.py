"""The store of the index: one SQLite file for a workspace."""

import shutil
import json
import os
import re
import sqlite3
import stat
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from crt_ep.application.ports.site import SiteColumn, SiteSchema
from crt_ep.application.ports.store import ALL, REFERENCES, Binding, Dependent, ItemFact, ItemFiles, Mention, ObjectFact, Referrer
from crt_ep.domain.schema.identity import NodeId, Reference
from crt_ep.domain.schema.layers import Layer
from crt_ep.domain.schema.references import SchemaEdge
from crt_ep.infrastructure.index import store, tables
from crt_ep.infrastructure.index.store import SqliteStore

BROKEN, ORDER, STATES = NodeId("UsrPkg", "Schemas", "UsrBroken"), NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrStates")
SCRIPT = NodeId("UsrPkg", "SqlScripts", "UsrOrder")
HEAD = {"package": "UsrPkg", "version": "1.0", "depends_on": ["UsrBase"], "culture": "en-US", "cultures": {"en-US": 2}, "built": "2026-12-27T00:00:00"}
ENTRIES = {
    BROKEN: {"kind": "?", "caption": "", "summary": "", "parent": None, "files": {"Schemas/UsrBroken/metadata.json": [1, 2]}, "refs": [], "reasons": {}, "error": "ValueError: x"},
    ORDER: {"kind": "object", "caption": "Order", "summary": "2 columns", "parent": "BaseEntity", "files": {"Schemas/UsrOrder/metadata.json": [10, 20]},
            "refs": ["UsrStatus"], "reasons": {"UsrStatus": "metadata"}, "deps": [{"kind": "object", "name": "UsrStatus", "via": "lookup", "ref": "uid", "uid": "u2", "detail": ["UsrState"]}],
            "columns": {"UsrState": "State", "UsrNote": None}, "uid": "u1", "made_from": {"files": {"packages/UsrPkg/Schemas/UsrStatus/metadata.json": [1, 2], "packages/none": None}, "owned": ["UsrOrder.Entity"]}},
    STATES: {"schema": "UsrStatus", "columns": ["Name"], "rows": 1, "keys": [{"value": "new", "caption": "New"}], "files": {"Data/UsrStates/data.json": [3, 4]}, "refs": [], "reasons": {}, "deps": []}}
SQL = {"kind": "sql", "caption": "", "summary": "postgresql", "parent": None, "files": {"SqlScripts/UsrOrder/UsrOrder.sql": [5, 6]}, "refs": ["UsrStatus"], "reasons": {"UsrStatus": "text"},
       "deps": [{"kind": "object", "name": "UsrStatus", "via": "table", "ref": "text", "uid": "u2"}]}


def rows(path, sql):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


@contextmanager
def opened(path, *packages):
    found = SqliteStore(path, packages or ("UsrPkg",))
    try:
        yield found
    finally:
        found.close()


def without_its_save(head):
    """A head as it was given: the store adds which save it is of."""
    return {key: value for key, value in head.items() if key != "save"}


def stored(temp, head=HEAD, entries=ENTRIES):
    path = Path(temp) / store.INDEX_DIR / store.STORE_NAME
    with opened(path) as made:
        made.save("UsrPkg", head, entries)
    return path


# ---------- the refresh ----------

def test_a_package_comes_back_as_it_was_saved():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        with opened(path) as found:
            assert without_its_save(found.head("UsrPkg")) == HEAD and found.entries("UsrPkg") == ENTRIES and list(found.entries("UsrPkg")) == [BROKEN, ORDER, STATES]
            assert found.head("UsrOther") == {} == found.entries("UsrOther") == found.files("UsrOther")
            assert found.files("UsrPkg") == {node: entry["files"] for node, entry in ENTRIES.items()}
        assert rows(path, "select name, version, depends_on, culture, cultures, refreshed_at, unreadable from packages") == [
            ("UsrPkg", "1.0", '["UsrBase"]', "en-US", '{"en-US": 2}', "2026-12-27T00:00:00", 1)]
        assert [(name, in_entry, made_from and json.loads(made_from)) for name, in_entry, made_from in rows(path, "select name, entry like '%made_from%', made_from from nodes order by rowid")] == [
            ("UsrBroken", 0, None), ("UsrOrder", 0, ENTRIES[ORDER]["made_from"]), ("Data/UsrStates", 0, None)]  # what is in it is not for the store to know
        assert rows(path, "select name, kind, parent, uid from nodes order by rowid") == [("UsrBroken", "?", None, None), ("UsrOrder", "object", "BaseEntity", "u1"), ("Data/UsrStates", "data", "UsrStatus", None)]
        assert rows(path, "select node, to_name, to_uid, via, detail from edges") == [("UsrOrder", "UsrStatus", "u2", "lookup", '["UsrState"]')]
        assert rows(path, "select node, to_name, reason from refs order by node") == [("Data/UsrStates", "UsrStatus", "metadata"), ("UsrOrder", "UsrStatus", "metadata")]  # a binding refers to its object
        assert rows(path, "select node, kind, key, text from captions") == [("UsrOrder", "object", "", "Order"), ("UsrOrder", "column", "UsrState", "State"),
                                                                             ("UsrOrder", "column", "UsrNote", ""), ("Data/UsrStates", "lookup", "new", "New")]
        with opened(path) as found:
            found.save("UsrPkg", HEAD, {})
        assert [rows(path, f"select count(*) from {table}") for table in ("nodes", "files", "edges", "refs", "captions")] == [[(0,)]] * 5
        with opened(path) as found:
            try:
                found.save("UsrPkg", HEAD, {ORDER: ENTRIES[ORDER] | {"reasons": {}}})
                raise AssertionError("missing reason must raise KeyError")
            except KeyError:
                pass


def test_the_columns_of_an_item():
    for node, columns in ((ORDER, ("UsrPkg", "Schemas", "UsrOrder")), (SCRIPT, ("UsrPkg", "SqlScripts", "UsrOrder")), (STATES, ("UsrPkg", "Data", "Data/UsrStates")),
                          (NodeId("UsrPkg", "Files", "Files/Data/x.cs"), ("UsrPkg", "Files", "Files/Data/x.cs")), (NodeId("UsrPkg", "Schemas", "Data/x"), ("UsrPkg", "Schemas", "Data/x"))):
        assert tables.columns_of(node) == columns and tables.node_of(*columns) == node


def test_a_schema_and_a_script_of_one_name():
    """Two items in every table; what names them finds both, and what they name is their own."""
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp, entries=ENTRIES | {SCRIPT: SQL})
        with opened(path) as found:
            assert found.entries("UsrPkg") == ENTRIES | {SCRIPT: SQL} and list(found.entries("UsrPkg")) == [BROKEN, ORDER, SCRIPT, STATES]
            assert found.files("UsrPkg") == {node: entry["files"] for node, entry in (ENTRIES | {SCRIPT: SQL}).items()}
            assert [(node, entry["kind"]) for node, entry in found.named("UsrOrder")] == [(ORDER, "object"), (SCRIPT, "sql")]
            status = NodeId("", "Schemas", "UsrStatus")
            assert [(user.node, user.kind, user.edge.via) for user in found.dependents(status)] == [(ORDER, "object", "lookup"), (SCRIPT, "sql", "table")]
            assert found.referrers(status) == [Referrer(ORDER, "object", "metadata"), Referrer(SCRIPT, "sql", "text"), Referrer(STATES, "data", "metadata")] and found.referrer_counts() == {"usrstatus": (2, 1)}
            assert [item.node for item in found.files_of()] == [BROKEN, ORDER, SCRIPT, STATES]
        assert all(rows(path, f"select distinct collection from {table} where {name} = 'UsrOrder' order by 1") == [("Schemas",), ("SqlScripts",)]
                   for table, name in (("nodes", "name"), ("files", "node"), ("edges", "node"), ("refs", "node")))
        assert rows(path, "select collection, node from captions where kind in ('object', 'lookup')") == [("Schemas", "UsrOrder"), ("Data", "Data/UsrStates")]


def test_the_two_joins_go_by_their_indexes():
    """They run once for every item found."""
    plans = {}
    with tempfile.TemporaryDirectory() as temp, opened(stored(temp)) as found:
        def explained(self, sql, **given):
            plans[len(plans)] = [row[3] for row in self._reader().execute("explain query plan " + sql.replace("{pkgs}", "package in (select value from json_each(:pkgs))"), {"pkgs": "[]", **given})]
            return []
        with patch.object(SqliteStore, "_ask", explained):
            assert found.dependents(ORDER) == found.referrers(ORDER) == []
        assert not rows(found.path, "select name from sqlite_master where type = 'index' and sql like '%nocase%'")  # that is no rule of ours
    for plan, index in zip(plans.values(), ("e USING INDEX edges_to_key (to_key=?)", "r USING INDEX refs_to_key (to_key=?)"), strict=True):
        assert f"SEARCH {index}" in plan and "SEARCH n USING INDEX sqlite_autoindex_nodes_1 (package=? AND collection=? AND name=?)" in plan, plan


def test_a_write_that_dies_leaves_the_package_as_it_was():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        twice = {NodeId("UsrPkg", "Schemas", name): {"files": {"one.json": [1, 1]}} for name in ("UsrA", "UsrB")}  # one path in two nodes: the insert fails
        with opened(path) as found:
            try:
                found.save("UsrPkg", HEAD, twice)
                raise AssertionError("the second row must be refused")
            except sqlite3.IntegrityError:
                pass
            assert found.entries("UsrPkg") == ENTRIES


def test_what_the_items_were_made_from():
    with tempfile.TemporaryDirectory() as temp:
        entries = {node: {"made_from": {}} | entry for node, entry in ENTRIES.items()}
        with opened(stored(temp, entries=entries)) as found:
            assert found.made_from("UsrPkg") == {node: entry["made_from"] for node, entry in entries.items()} and found.made_from("UsrOther") == {}


def test_a_head_is_confirmed_only_for_the_rows_it_was_read_with():
    """Also when a later save has the same head, word for word; and by the key of the package, whatever name its descriptor says."""
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        with opened(path, "UsrPkg", "UsrNext") as found:
            found.save("UsrNext", HEAD, {})
            first, other = found.head("UsrPkg"), found.head("UsrNext")
            assert first["save"] != other["save"]
            found.confirm({"UsrPkg": first | {"seen": "a"}, "UsrNext": other | {"seen": "b"}, "UsrGone": first})
            assert (found.head("UsrPkg"), found.head("UsrNext")) == (first | {"seen": "a"}, other | {"seen": "b"}) and found.entries("UsrPkg") == ENTRIES
            found.save("UsrPkg", HEAD, ENTRIES)
            again = found.head("UsrPkg")
            found.confirm({"UsrPkg": first | {"seen": "c"}, "UsrNext": first | {"seen": "c"}})
            assert found.head("UsrPkg") == again and "seen" not in again and found.head("UsrNext")["seen"] == "b"
            plan = [row[3] for row in found._reader().execute("explain query plan update packages set head = '' where name = 'a' and json_extract(head, '$.save') = 'b'")]
            assert plan == ["SEARCH packages USING INDEX sqlite_autoindex_packages_1 (name=?)"], plan
            with patch.object(store, "connect", side_effect=sqlite3.OperationalError("locked")):
                found.confirm({"UsrPkg": again})  # no matter


def test_packages_that_went_are_forgotten_at_once():
    """All tables or none, and nothing of the others; a store that refuses keeps them."""
    with tempfile.TemporaryDirectory() as temp:
        path, there = stored(temp), {ORDER: ENTRIES[ORDER], STATES: ENTRIES[STATES]}
        with opened(path, "UsrPkg") as found:
            assert SqliteStore(Path(temp) / "none.sqlite", ()).packages() == set()
            for package in ("UsrGone", "UsrFar"):
                found.save(package, HEAD, {NodeId(package, node.collection, node.name): entry for node, entry in there.items()})
            assert found.packages() == {"UsrPkg", "UsrGone", "UsrFar"}  # not only those of the call
            before = everything(path)
            with patch.object(store, "connect", side_effect=sqlite3.OperationalError("locked")):
                found.forget({"UsrGone"})
            other = sqlite3.connect(path)
            other.execute("create trigger stop before delete on packages begin select raise(abort, 'no'); end")
            other.commit()
            try:
                found.forget({"UsrGone"})
                raise AssertionError("the trigger")
            except sqlite3.IntegrityError:
                pass
            other.execute("drop trigger stop")
            other.commit()
            other.close()
            assert everything(path) == before
            found.forget({"UsrGone", "UsrFar", "UsrNobody"})
            assert found.packages() == {"UsrPkg"} and found.entries("UsrPkg") == ENTRIES
        assert {row for table in ("nodes", "files", "edges", "refs", "captions") for row in rows(path, f"select package from {table}")} == {("UsrPkg",)}


def test_a_reading_is_of_one_state_of_the_store():
    """Another program saves between two of its questions. Where there was no store when it began there is none to its end."""
    questions = ("head", "files", "made_from", "entries")
    now, late = ({node: {"made_from": {}} | ENTRIES[node] for node in nodes} for nodes in (ENTRIES, (STATES,)))
    for is_there in (True, False):
        for moment in range(is_there, len(questions)):  # a save before the first question would be in all of it
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
                path = stored(temp, entries=now) if is_there else Path(temp) / "none.sqlite"
                with opened(path) as found, opened(path) as other:
                    wanted, said = [getattr(found, question)("UsrPkg") for question in questions], []
                    with found.reading():
                        for number, question in enumerate(questions):
                            if number == moment:
                                other.save("UsrPkg", HEAD, late)
                            said.append(getattr(found, question)("UsrPkg"))
                    assert said == wanted and bool(said[0]) == is_there and found.entries("UsrPkg") == late, (is_there, moment)


def test_the_log_of_what_cannot_be_read():
    with tempfile.TemporaryDirectory() as temp:
        entries = ENTRIES | {ORDER: ENTRIES[ORDER] | {"deps_error": "KeyError: 'a'", "captions_error": "ValueError: b", "unread": ["a.js", "b.js"]}, STATES: ENTRIES[STATES] | {"error": "c"}}
        log = stored(temp, entries=entries).with_name(store.LOG_NAME)
        assert log.read_text(encoding="utf-8").splitlines() == [f"2026-12-27T00:00:00\tUsrPkg\t{line}" for line in (
            "?\tUsrBroken\tValueError: x", "deps\tUsrOrder\tKeyError: 'a'", "captions\tUsrOrder\tValueError: b", "unread\tUsrOrder\ta.js, b.js", "data\tData/UsrStates\tc")]


def test_no_store_and_a_foreign_one():
    with tempfile.TemporaryDirectory() as temp:
        path, foreign = Path(temp) / "none.sqlite", Path(temp) / "text.sqlite"
        with opened(path) as found:
            assert (found.head("UsrPkg"), found.entries("UsrPkg"), found.statistics()) == ({}, {}, None) and not path.exists()
        foreign.write_bytes(b"not a database" * 100)
        with opened(foreign) as found:
            assert found.head("UsrPkg") == {} and found.reset == "file is not a database" and not foreign.exists()  # said, and made anew


def everything(path):
    """The shape of a store and its rows."""
    connection = sqlite3.connect(path)
    try:
        shape = sorted(connection.execute("select type, name, sql from sqlite_master where name not like 'captions_%'"))
        return shape, {table: sorted(re.sub(r', "save": "\w+"', "", repr(row)) for row in connection.execute(f"select * from {table}")) for table in tables.OF_PACKAGES}
    finally:
        connection.close()


def test_two_that_make_one_store():
    """Another one comes between any two statements of the first. At the end nothing tells the store from one that they made in turns."""
    make, first_thread = store._make_tables, threading.current_thread()
    with tempfile.TemporaryDirectory() as temp:
        def save(path, package):
            with opened(path, package) as found:
                found.save(package, HEAD, {NodeId(package, "Schemas", "UsrOrder"): ENTRIES[ORDER]})

        def first(path, at):
            """How many moments there were."""
            moments, threads = [], []

            def moment(sql):
                moments.append(sql)
                if len(moments) == at:
                    threads.append(threading.Thread(target=save, args=(path, "UsrNext")))
                    threads[0].start()
                    threads[0].join(0.02)  # it is through, or it waits for the lock

            def traced(connection):
                if threading.current_thread() is first_thread:
                    connection.set_trace_callback(moment)
                make(connection)
                connection.set_trace_callback(None)

            with patch.object(store, "_make_tables", traced):
                save(path, "UsrPkg")
            [thread.join() for thread in threads]
            return len(moments)

        new = Path(temp) / "new.sqlite"
        save(new, "UsrPkg"), save(new, "UsrNext")
        at, count = 1, 2
        while at <= count:
            path = Path(temp) / f"{at}.sqlite"
            count = first(path, at)
            assert everything(path) == everything(new), at
            at += 1
        assert count > 15, count


def test_a_store_that_is_locked_or_empty_is_not_thrown_away():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        other = sqlite3.connect(path, isolation_level=None)
        other.execute("pragma journal_mode = delete")
        other.execute("begin exclusive")
        with opened(path) as found:
            found._reader().execute("pragma busy_timeout = 1")
            assert found.head("UsrPkg") == {} and found.reset == "" and path.is_file()
            try:
                with found.reading():
                    found.head("UsrPkg")
                raise AssertionError("in a reading that is no answer")
            except sqlite3.OperationalError as error:
                assert "locked" in str(error)
        other.execute("rollback")
        other.close()
        with opened(path) as found:
            assert without_its_save(found.head("UsrPkg")) == HEAD
        empty = Path(temp) / "empty.sqlite"
        empty.write_bytes(b"")
        with opened(empty) as found:
            assert found.head("UsrPkg") == {} and found.reset == "" and empty.is_file()
            with found.reading():
                assert found.head("UsrPkg") == {}  # no tables yet: that is an answer


def test_who_makes_a_new_store_waits_for_another_who_does():
    """Also with the statement that is refused at once whatever the timeout is; not for ever, and not for a refusal that no waiting helps. When the lock becomes one that
    SQLite does wait for, that is no second wait."""
    for is_let_go in (True, False):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp, patch.object(store, "WAIT", 5 if is_let_go else 1):
            path = Path(temp) / "x.sqlite"
            other = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            other.execute("begin immediate")
            release = threading.Timer(0.3, lambda: other.execute("rollback"))
            release.start() if is_let_go else None
            try:
                store.connect(path).close()
                assert is_let_go
            except sqlite3.OperationalError as error:
                assert not is_let_go and str(error) == "database is locked"
            release.join() if is_let_go else None
            other.close()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp, patch.object(store, "WAIT", 1):
        path = Path(temp) / "x.sqlite"
        other = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        other.execute("pragma cache_size = 1")
        other.execute("begin immediate")
        # More than its cache holds goes to the file before the end, and for that SQLite takes the exclusive lock: in the same transaction, so there is no gap.
        harder = threading.Timer(0.8, lambda: other.execute("create table t as select randomblob(1000000) as x"))
        harder.start()
        began = time.monotonic()
        try:
            store.connect(path)
            raise AssertionError("it is locked")
        except sqlite3.OperationalError:
            assert time.monotonic() - began < 1.7, time.monotonic() - began  # a second wait would end after 1.8
        harder.join()
        reader = sqlite3.connect(path, timeout=0)
        try:
            reader.execute("select * from sqlite_master")
            raise AssertionError("the lock did not become exclusive")
        except sqlite3.OperationalError as error:
            assert str(error) == "database is locked"
        reader.close()
        other.close()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        path = Path(temp) / "x.sqlite"
        sqlite3.connect(path).execute("create table t (x)")
        os.chmod(path, stat.S_IREAD)
        began = time.monotonic()
        try:
            store.connect(path)
            raise AssertionError("it is read-only") if os.name == "nt" or os.geteuid() else sqlite3.OperationalError
        except sqlite3.OperationalError:
            assert time.monotonic() - began < 1
        finally:
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


def test_a_store_that_may_not_be_asked_about_is_a_refusal_in_a_reading():
    """Its folder is closed to us, so nobody knows whether it is there. One that is not there is empty, also when its folder is none."""
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        with opened(path) as found, patch.object(Path, "stat", side_effect=PermissionError("closed")), patch.object(Path, "is_file", return_value=False):
            assert found.head("UsrPkg") == {}
            try:
                with found.reading():
                    raise AssertionError("nobody knows")
            except found.refusals as error:
                assert str(error) == "closed"
        with opened(path) as found, found.reading():
            assert without_its_save(found.head("UsrPkg")) == HEAD
        for none in (Path(temp) / "none/x.sqlite", path / "x.sqlite"):
            with opened(none) as found, found.reading():
                assert found.head("UsrPkg") == {}


def test_a_reader_that_was_closed_stays_closed():
    with tempfile.TemporaryDirectory() as temp:
        found = SqliteStore(stored(temp), ("UsrPkg",))
        found.head("UsrPkg")
        found.close()
        try:
            found.entries("UsrPkg")
            raise AssertionError("a closed reader answered")
        except sqlite3.ProgrammingError:
            pass


def test_a_store_for_one_call_goes_with_it():
    made = SqliteStore.throwaway(("UsrPkg",))
    made.save("UsrPkg", HEAD, ENTRIES)
    assert without_its_save(made.head("UsrPkg")) == HEAD and made.path.is_file()
    made.close()
    assert not made.path.parent.exists()


def test_a_folder_that_cannot_be_made_is_named():
    with tempfile.TemporaryDirectory() as temp:
        blocker = Path(temp) / "blocker"
        blocker.write_text("not a folder")
        try:
            store.connect(blocker / "x.sqlite")
            raise AssertionError("expected OSError")
        except OSError as error:
            assert str(error).startswith(f"{blocker}: the index folder cannot be opened") and "junction or symlink" in str(error), error


def test_the_rule_of_names_in_a_statement():
    with tempfile.TemporaryDirectory() as temp:
        connection = store.connect(stored(temp), write=False)
        assert connection.execute("select folded('\u0416Stra\u00dfe'), folded(null), folded('')").fetchone() == ("\u0436stra\u00dfe", None, "")
        connection.close()


# ---------- the questions ----------

def test_the_facts():
    """Of the packages of the call, in their order; an object and its layer in another package have one name and the same users."""
    layer, code = NodeId("UsrNext", "Schemas", "UsrOrder"), NodeId("UsrNext", "Files", "Files/cs/UsrOrder.cs")
    edge = SchemaEdge("object", "UsrStatus", "u2", "lookup", "uid", ("UsrState",))
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        with opened(path) as made:
            made.save("UsrNext", HEAD, {layer: ENTRIES[ORDER] | {"summary": "", "caption": None, "files": {"Schemas/UsrOrder/metadata.json": [1, 1], "Resources/UsrOrder.Entity/resource.en-US.xml": [1, 1]}},
                                        code: {"kind": "csharp", "caption": "", "summary": "", "parent": None, "files": {code.name: [1, 1]}, "refs": ["UsrOrder"], "reasons": {"UsrOrder": "literal"}}})
            made.save("UsrFar", HEAD, {NodeId("UsrFar", "Schemas", "UsrOrder"): ENTRIES[ORDER]})
        with opened(path, "UsrPkg", "UsrNext") as found:
            assert [node for node, _ in found.named("usrorder")] == [ORDER, code, layer] and dict(found.named("UsrNone")).keys() == {code} and found.named("usrorder")[0][1] | {"made_from": ENTRIES[ORDER]["made_from"]} == ENTRIES[ORDER] and "made_from" not in found.named("usrorder")[0][1]
            assert found.objects() == [ObjectFact(ORDER, "BaseEntity", "Order", "2 columns"), ObjectFact(layer, "BaseEntity", "", "")]
            status = NodeId("UsrPkg", "Schemas", "UsrStatus")
            assert found.bindings() == found.bindings(status) == [Binding(STATES, "UsrStatus", 1)] and found.bindings(ORDER) == []
            assert found.dependents(status) == found.dependents(NodeId("", "Schemas", "USRSTATUS")) == [Dependent(ORDER, "object", edge), Dependent(layer, "object", edge)]
            assert found.referrers(status) == [Referrer(ORDER, "object", "metadata"), Referrer(STATES, "data", "metadata"), Referrer(layer, "object", "metadata")] and found.referrers(ORDER) == [Referrer(code, "csharp", "literal")]
            assert found.referrer_counts() == {"usrstatus": (3, 0), "usrorder": (0, 1)} and found.unreadable() == {BROKEN: "?"}
            assert found.files_of("csharp") == [ItemFiles(code, "csharp", [code.name])]
            assert [(node, len(paths)) for node, _, paths in found.files_of()] == [(BROKEN, 1), (ORDER, 1), (STATES, 1), (code, 1), (layer, 2)]
        with opened(path, "UsrNext", "UsrPkg") as found:
            assert [fact.node for fact in found.objects()] == [layer, ORDER]
            found.save("UsrPkg", HEAD, ENTRIES | {NodeId("UsrPkg", "Data", "UsrBad"): {"schema": "UsrStatus", "error": "x", "files": {"Data/UsrBad/data.json": [1, 1]}}})
            assert [binding.node for binding in found.bindings()] == [STATES]  # one that cannot be read has no rows to tell
            assert found.half_read() == {}
            found.save("UsrPkg", HEAD, ENTRIES | {ORDER: ENTRIES[ORDER] | {"deps_error": "x"}, STATES: ENTRIES[STATES] | {"unread": ["x"]}, BROKEN: ENTRIES[BROKEN] | {"unread": ["x"]}})
            assert found.half_read() == {ORDER: "object", STATES: "data"} and found.unreadable() == {BROKEN: "?"}


def test_everything_in_one_question():
    """The packages, every item with its layer and what is missing of it, every edge and every mention: five statements, however many there are, and of one state."""
    head = HEAD | {"uid": "p1", "depends_on_uids": ["p0"]}
    reasons = {"UsrStatus": "metadata", "UsrSure": "uid", "UsrPerhaps": "literal"}
    own = ENTRIES[ORDER] | {"identity": ["u1", "UsrItem"], "layer": ["u1", "EntitySchemaManager", None], "refs": list(reasons), "reasons": reasons, "traits": ["columns", "default"], "lookups": [["UsrState", "u5"]], "defaults": [["u5", "r2"], ["", "r9"]]}
    over = {**SQL, "kind": "object", "identity": ["u2", "UsrOrder"], "layer": ["u2", "EntitySchemaManager", "u1"], "deps_error": "x", "refs": ["UsrStatus"], "reasons": {"UsrStatus": "uid"}}
    far = NodeId("UsrFar", "Schemas", "UsrOrder")
    with tempfile.TemporaryDirectory() as temp:
        path, counts = stored(temp, head, ENTRIES | {ORDER: own, STATES: ENTRIES[STATES] | {"records": ["r1", "r2"]}, SCRIPT: SQL | {"identity": ["u3", "UsrOrder"], "unread": ["a.sql"]}}), []
        with opened(path) as made:
            made.save("UsrFar", HEAD | {"package": "UsrOther", "uid": "", "depends_on_uids": [""]}, {far: over})
            made.save("UsrHidden", HEAD | {"uid": "p9", "depends_on_uids": [""]}, {NodeId("UsrHidden", "Schemas", "UsrX"): own})
        for number in range(2):
            with opened(path, "UsrPkg", "UsrFar") as found:
                found.head("UsrPkg")
                found.con.set_trace_callback(lambda statement: counts[-1].append(statement))
                counts.append([])
                with found.reading():
                    said = found.inventory()
                    if not number:  # another one saves meanwhile
                        with opened(path) as other:
                            other.save("UsrNext", head, {NodeId("UsrNext", "Schemas", f"Usr{at}"): own | {"files": {}} for at in range(50)})
                            other.save("UsrFar", HEAD | {"package": "UsrOther", "uid": "", "depends_on_uids": [""]}, {far: over} | {NodeId("UsrFar", "Files", f"{at}.cs"): SQL | {"kind": "csharp", "files": {f"{at}.cs": [1, 1]}} for at in range(50)})
                        assert found.inventory() == said
            if not number:
                first = said
        assert [sum(statement.startswith("select") for statement in one) for one in counts] == [10, 5]
        assert {folder: (package.uid, package.name, package.version, package.depends_on) for folder, package in first.packages.items()} == {
            "UsrPkg": ("p1", "UsrPkg", "1.0", (Reference("p0", "UsrBase"),)), "UsrFar": ("", "UsrOther", "1.0", (Reference("", "UsrBase"),))}
        assert first.items == [ItemFact(BROKEN, "?", "", "", (), (), (), (), None, ALL), ItemFact(ORDER, "object", "u1", "UsrItem", ("columns", "default"), (("UsrState", "u5"),), (("u5", "r2"), ("", "r9")), (), Layer(ORDER, "u1", "EntitySchemaManager", None), ""), ItemFact(SCRIPT, "sql", "u3", "UsrOrder", (), (), (), (), None, REFERENCES), ItemFact(STATES, "data", "", "", (), (), (), ("r2",), None, ""),  # of the records it brings that one somebody names
                               ItemFact(far, "object", "u2", "UsrOrder", (), (), (), (), Layer(far, "u2", "EntitySchemaManager", "u1"), REFERENCES)]
        lookup, table = SchemaEdge("object", "UsrStatus", "u2", "lookup", "uid", ("UsrState",)), SchemaEdge("object", "UsrStatus", "u2", "table", "text")
        assert first.edges == [Dependent(ORDER, "object", lookup), Dependent(SCRIPT, "sql", table), Dependent(far, "object", table)]
        assert first.mentions == [Mention(ORDER, "UsrPerhaps", "literal"), Mention(ORDER, "UsrStatus", "metadata"), Mention(ORDER, "UsrSure", "uid"), Mention(SCRIPT, "UsrStatus", "text"), Mention(STATES, "UsrStatus", "metadata"), Mention(far, "UsrStatus", "uid")] and first.withheld == ()
        assert len(said.items) == len(first.items) + 50 and SqliteStore(Path(temp) / "none.sqlite", ("UsrPkg",)).inventory() == ({}, [], [], [], ("UsrPkg",))
        with opened(path) as made:
            made.save("UsrFar", HEAD | {"unseen": "closed"}, {far: over})
        with opened(path, "UsrPkg", "UsrFar", "UsrNone") as found:  # the rows of an earlier call are none of today
            said = found.inventory()
            assert said == first._replace(packages={"UsrPkg": first.packages["UsrPkg"]}, items=first.items[:-1], edges=first.edges[:-1], mentions=first.mentions[:-1], withheld=("UsrFar", "UsrNone"))


def test_an_answer_has_one_order_whatever_that_of_the_rows():
    """Two edges of one item, an item in each collection, two schemas of one name on a site: written forwards and backwards."""
    edges = [{"kind": "object", "name": "UsrStatus", "via": via, "ref": ref, "uid": "u2", "detail": detail} for via, ref, detail in (("lookup", "uid", ["UsrB"]), ("lookup", "uid", ["UsrA"]), ("query", "name", ["UsrA"]), ("table", "text", []))]
    items = [(NodeId("UsrPkg", collection, name), {"kind": kind, "caption": "", "summary": "", "parent": None, "files": {}, "refs": ["UsrStatus"], "reasons": {"UsrStatus": "uid"}, "deps": edges} | given)
             for name, given in (("UsrView", {}), ("UsrViewBroken", {"error": "x"}), ("UsrViewHalf", {"deps_error": "x"})) for collection, kind in (("Schemas", "object"), ("SqlScripts", "sql"))]
    schemas = [SiteSchema(name, uid, kind, package, caption) for name, uid, kind, package, caption in (("UsrFar", "u1", "object", "UsrB", None), ("USRFAR", "u2", "object", "UsrA", None), ("UsrFar", "u3", "object", "UsrA", None),
                                                                                                       ("UsrFar", "u3", "page", "UsrA", "A"), ("UsrFar", "u3", "object", "UsrA", "B"), ("UsrFar", "u3", "object", "UsrA", "A"))]
    captions = [("CrtBase", schema, "Caption", "en-US", text) for schema, text in (("UsrBase", "One"), ("USRBASE", "Two"), ("UsrBase", "Three"))]
    said = []
    with tempfile.TemporaryDirectory() as temp:
        for number, way in enumerate((list, lambda rows: list(reversed(rows)))):
            with opened(Path(temp) / f"{number}.sqlite") as found:
                found.save("UsrPkg", HEAD, dict(way([(node, entry | {"deps": way(entry["deps"])}) for node, entry in items])))
                found.save_site("dev", "2026-12-01T00:00:00Z", [], way(schemas))
                found.save_platform({}, way(captions))
                of = NodeId("", "Schemas", "UsrStatus")
                said.append([found.dependents(of), list(found.unreadable()), list(found.half_read()), found.on_sites("UsrFar"), found.platform_caption("UsrBase", "Caption", "en-US"),
                             [node for node, _ in found.named("UsrView")], found.objects(), found.files_of(), found.referrers(of)])
    assert all(said[0]) and [one == two for one, two in zip(*said)] == [True] * 9, [one == two for one, two in zip(*said)]
    assert [(user.node.collection, user.edge.via, user.edge.detail) for user in said[0][0][:8]] == [
        (collection, *edge) for collection in ("Schemas", "SqlScripts") for edge in (("lookup", ("UsrA",)), ("lookup", ("UsrB",)), ("query", ("UsrA",)), ("table", ()))]


def test_what_goes_is_found_by_its_package():
    """The edges and the captions have no index by package, and every statement reads them whole: so one takes all that go."""
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        for table in ("nodes", "files", "refs"):
            plan = " ".join(row[3] for row in rows(path, f"explain query plan delete from {table} where package = 'UsrPkg'"))
            assert "SEARCH" in plan and "(package=?)" in plan, (table, plan)
        with opened(path) as found:
            for package in ("UsrA", "UsrB", "UsrC"):
                found.save(package, HEAD, {NodeId(package, "Schemas", "UsrOrder"): ENTRIES[ORDER]})
            asked, connect = [], store.connect

            def watched(*given, **more):
                connection = connect(*given, **more)
                connection.set_trace_callback(asked.append)
                return connection

            with patch.object(store, "connect", watched):
                found.forget({"UsrA", "UsrC"})
                assert all(sum(statement.startswith(f"delete from {table}") for statement in asked) == 1 for table in tables.OF_PACKAGES), asked
                asked.clear()
                found.forget(set())
            assert not asked
            assert found.packages() == {"UsrPkg", "UsrB"}
        for table in tables.OF_ITEMS:
            assert {package for (package,) in rows(path, f"select package from {table}")} == {"UsrPkg", "UsrB"}, table


def test_a_name_is_one_whatever_its_spelling():
    """Asked in any case, Latin or Cyrillic. One item that names an object in two ways is one user of it; two bindings whose names differ by case are two items."""
    for name, other, upper in (("UsrStatus", "usrstatus", "USRSTATUS"), ("\u0423\u0441\u0440\u0412\u0438\u0434", "\u0443\u0441\u0440\u0432\u0438\u0434", "\u0423\u0421\u0420\u0412\u0418\u0414")):
        status, script, first, second = NodeId("UsrPkg", "Schemas", name), NodeId("UsrPkg", "SqlScripts", other), NodeId("UsrPkg", "Data", "UsrRows"), NodeId("UsrPkg", "Data", "usrrows")
        edge = {"kind": "object", "name": other, "via": "lookup", "ref": "uid", "uid": "u2"}
        entries = {status: ENTRIES[ORDER] | {"refs": [], "reasons": {}, "deps": [], "files": {"Schemas/a.json": [1, 1]}}, script: SQL | {"refs": [], "reasons": {}, "deps": []},
                   ORDER: ENTRIES[ORDER] | {"refs": sorted((name, other)), "reasons": {name: "uid", other: "text"}, "deps": [edge]},
                   first: ENTRIES[STATES] | {"schema": other, "refs": [name], "reasons": {name: "literal"}, "files": {"Data/a.json": [1, 1]}}, second: ENTRIES[STATES] | {"schema": name, "files": {"Data/b.json": [1, 1]}},
                   STATES: ENTRIES[STATES] | {"schema": None}}
        with tempfile.TemporaryDirectory() as temp, opened(stored(temp, entries=entries)) as found:
            for asked in (name, other, upper):
                node = NodeId("", "Schemas", asked)
                assert [item for item, _ in found.named(asked)] == sorted((status, script), key=lambda item: item.name), asked
                assert [binding.node for binding in found.bindings(node)] == [first, second] and [binding.schema for binding in found.bindings(node)] == [other, name], asked
                assert [(user.node, user.edge.to_name) for user in found.dependents(node)] == [(ORDER, other)], asked
                assert found.referrers(node) == [Referrer(ORDER, "object", "uid"), Referrer(first, "data", "metadata"), Referrer(second, "data", "metadata")], asked
            assert found.referrer_counts() == {other: (3, 0)} and len(rows(found.path, "select * from refs")) == 5  # the rows keep both spellings
            found.save_platform({}, [("CrtBase", name, "Caption", "en-US", "Kind")])
            found.save_site("dev", "2026-12-27T00:00:00Z", [], [SiteSchema(name, "aa", "object", "UsrFarPkg", None)])
            assert all(found.platform_caption(asked, "Caption", "en-US") == "Kind" and [hit.schema.name for hit in found.on_sites(asked)] == [name] for asked in (name, other, upper))


# ---------- the passes ----------

def test_what_an_installation_brought():
    with tempfile.TemporaryDirectory() as temp, opened(stored(temp)) as found:
        assert found.platform() == ({}, 0) and found.platform_caption("UsrBase", "Caption", "en-US") is None
        captions = [("CrtBase", "UsrBase", "Caption", "en-US", "Base"), ("CrtBase", "UsrBase", "Caption", "uk-UA", "Osnova"), ("CrtCore", "UsrBase", "Columns.UsrCode.Caption", "uk-UA", "")]
        assert found.save_platform({"platform_version": "8.3.2"}, iter(captions)) == (3, 2) and found.platform() == ({"platform_version": "8.3.2"}, 3)
        assert [found.platform_caption(schema, "Caption", culture) for schema, culture in (("usrbase", "uk-UA"), ("UsrBase", "de-DE"), ("UsrGone", "en-US"))] == ["Osnova", "Base", None]
        assert found.platform_caption("UsrBase", "Columns.UsrCode.Caption", "uk-UA") is None  # an empty one is none

        assert found.save_platform({"platform_version": "8.3.2"}, captions) == (3, 2)  # again: in place of the old ones

        def breaks():
            yield captions[0]
            raise ValueError("a damaged archive")

        try:
            found.save_platform({}, breaks())
            raise AssertionError("it must be said")
        except ValueError:
            assert found.platform() == ({"platform_version": "8.3.2"}, 3)  # and what was there stays


def test_what_a_site_brought():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        with opened(path) as found:
            columns, schemas = [SiteColumn("UsrPkg", "UsrOrder", "UsrFar", "Lookup", "UsrFarPkg", "Far"), SiteColumn("UsrPkg", "UsrLost")], [SiteSchema("UsrFar", "aa", "object", "UsrFarPkg", None)]
            for environment in ("test", "dev", "dev"):  # a pass replaces the rows of its own site
                found.save_site(environment, "2026-12-27T00:00:00Z", columns, schemas)
            assert [(hit.environment, hit.at, hit.schema) for hit in found.on_sites("usrfar")] == [(environment, "2026-12-27T00:00:00Z", schemas[0]) for environment in ("dev", "test")]
            assert rows(path, "select env, object, name, type, package, caption, missing from site_columns where env = 'dev' order by rowid") == [
                ("dev", "UsrOrder", "UsrFar", "Lookup", "UsrFarPkg", "Far", 0), ("dev", "UsrLost", None, None, None, None, 1)]
            found.save_site("dev", "2026-12-28T00:00:00Z", [], [])
            assert rows(path, "select at, object, missing from site_columns where env = 'dev'") == [("2026-12-28T00:00:00Z", None, 0)]  # a pass that found nothing is a pass


def test_the_size_of_a_store():
    with tempfile.TemporaryDirectory() as temp, opened(stored(temp)) as found:
        size = found.statistics()
        assert (size.format, size.fts5, size.platform, size.packages) == (store.STORE_FORMAT, store.FTS5, "", [("UsrPkg", "2026-12-27T00:00:00", 1)])
        assert size.kilobytes > 1 and size.rows == {"packages": 1, "nodes": 3, "files": 3, "edges": 1, "refs": 2, "captions": 4, "platform_captions": 0, "site_columns": 0, "site_schemas": 0}


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
