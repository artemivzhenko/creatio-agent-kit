"""The store of the index: one SQLite file for a workspace."""

import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from crt_ep.application.ports.site import SiteColumn, SiteSchema
from crt_ep.application.ports.store import Binding, Dependent, ItemFiles, ObjectFact, Referrer
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.references import SchemaEdge
from crt_ep.infrastructure.index import store
from crt_ep.infrastructure.index.store import SqliteStore

BROKEN, ORDER, STATES = NodeId("UsrPkg", "Schemas", "UsrBroken"), NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrStates")
HEAD = {"format": 9, "package": "UsrPkg", "version": "1.0", "depends_on": ["UsrBase"], "culture": "en-US", "cultures": {"en-US": 2}, "built": "2026-12-27T00:00:00"}
ENTRIES = {
    BROKEN: {"kind": "?", "caption": "", "summary": "", "parent": None, "files": {"Schemas/UsrBroken/metadata.json": [1, 2]}, "refs": [], "error": "ValueError: x"},
    ORDER: {"kind": "object", "caption": "Order", "summary": "2 columns", "parent": "BaseEntity", "files": {"Schemas/UsrOrder/metadata.json": [10, 20]},
            "refs": ["UsrStatus"], "deps": [{"kind": "object", "name": "UsrStatus", "via": "lookup", "ref": "uid", "uid": "u2", "detail": ["UsrState"]}],
            "columns": {"UsrState": "State", "UsrNote": None}, "uid": "u1"},
    STATES: {"schema": "UsrStatus", "columns": ["Name"], "rows": 1, "keys": [{"value": "new", "caption": "New"}], "files": {"Data/UsrStates/data.json": [3, 4]}, "refs": [], "deps": []}}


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
            assert found.head("UsrPkg") == HEAD and found.entries("UsrPkg") == ENTRIES and list(found.entries("UsrPkg")) == [BROKEN, ORDER, STATES]
            assert found.head("UsrOther") == {} == found.entries("UsrOther") == found.files("UsrOther")
            assert found.files("UsrPkg") == {node: entry["files"] for node, entry in ENTRIES.items()}
        assert rows(path, "select name, version, depends_on, culture, cultures, refreshed_at, unreadable from packages") == [
            ("UsrPkg", "1.0", '["UsrBase"]', "en-US", '{"en-US": 2}', "2026-12-27T00:00:00", 1)]
        assert rows(path, "select name, kind, parent, uid from nodes order by rowid") == [("UsrBroken", "?", None, None), ("UsrOrder", "object", "BaseEntity", "u1"), ("Data/UsrStates", "data", "UsrStatus", None)]
        assert rows(path, "select node, to_name, to_uid, via, detail from edges") == [("UsrOrder", "UsrStatus", "u2", "lookup", '["UsrState"]')]
        assert rows(path, "select node, to_name from refs order by node") == [("Data/UsrStates", "UsrStatus"), ("UsrOrder", "UsrStatus")]  # a binding refers to its object
        assert rows(path, "select node, kind, key, text from captions") == [("UsrOrder", "object", "", "Order"), ("UsrOrder", "column", "UsrState", "State"),
                                                                             ("UsrOrder", "column", "UsrNote", ""), ("Data/UsrStates", "lookup", "new", "New")]
        with opened(path) as found:
            found.save("UsrPkg", HEAD, {})
        assert [rows(path, f"select count(*) from {table}") for table in ("nodes", "files", "edges", "refs", "captions")] == [[(0,)]] * 5


def test_an_item_is_known_whatever_the_order_of_its_files():
    """The resources may come first: the collection is read from any other file."""
    script = NodeId("UsrPkg", "SqlScripts", "UsrOrder")
    files = {"SqlScripts/UsrOrder/UsrOrder.sql": [1, 1], "SqlScripts/UsrOrder/descriptor.json": [1, 1], "Resources/UsrOrder.Sql/resource.en-US.xml": [1, 1]}
    for given in (files, dict(reversed(files.items()))):
        with tempfile.TemporaryDirectory() as temp:
            path = stored(temp, entries={script: {"kind": "sql", "caption": "", "summary": "", "files": given, "refs": []}})
            with opened(path) as found:
                assert list(found.entries("UsrPkg")) == list(found.files("UsrPkg")) == [node for node, _, _ in found.files_of()] == [script]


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


def test_only_the_told_names_leave_the_head():
    with tempfile.TemporaryDirectory() as temp:
        with opened(stored(temp, HEAD | {"touched": ["usra", "usrb", "usrc"]})) as found:
            found.acknowledge("UsrPkg", frozenset({"usra", "usrc", "usrz"}))
            assert found.head("UsrPkg")["touched"] == ["usrb"]
            found.acknowledge("UsrPkg", frozenset({"usrb"}))
            found.acknowledge("UsrGone", frozenset({"usrb"}))
            assert found.head("UsrPkg") == HEAD and found.entries("UsrPkg") == ENTRIES


def test_the_log_of_what_cannot_be_read():
    with tempfile.TemporaryDirectory() as temp:
        entries = ENTRIES | {ORDER: ENTRIES[ORDER] | {"deps_error": "KeyError: 'a'", "captions_error": "ValueError: b"}, STATES: ENTRIES[STATES] | {"error": "c"}}
        log = stored(temp, entries=entries).with_name(store.LOG_NAME)
        assert log.read_text(encoding="utf-8").splitlines() == [f"2026-12-27T00:00:00\tUsrPkg\t{line}" for line in (
            "?\tUsrBroken\tValueError: x", "deps\tUsrOrder\tKeyError: 'a'", "captions\tUsrOrder\tValueError: b", "data\tData/UsrStates\tc")]


def test_an_older_store_and_no_store():
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "none.sqlite"
        with opened(path) as found:
            assert (found.formats(), found.head("UsrPkg"), found.entries("UsrPkg"), found.statistics()) == ((None, "4"), {}, {}, None) and not path.exists()
        path = stored(temp)
        with opened(path) as found:
            assert found.formats() == ("4", "4") and found.reset == ""
        connection = sqlite3.connect(path)
        connection.execute("update packages set head = replace(head, '\"store\": \"4\"', '\"store\": \"3\"')")
        connection.commit()
        connection.close()
        with opened(path) as found:
            assert found.head("UsrPkg") == {}
        for ask in (SqliteStore.formats, lambda found: found.head("UsrPkg")):
            foreign = Path(temp) / "text.sqlite"
            foreign.write_bytes(b"not a database" * 100)
            with opened(foreign) as found:
                ask(found)
                assert found.reset == "file is not a database" and not foreign.exists()  # said, and made anew


def test_a_store_that_is_locked_or_empty_is_not_thrown_away():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        other = sqlite3.connect(path, isolation_level=None)
        other.execute("pragma journal_mode = delete")
        other.execute("begin exclusive")
        with opened(path) as found:
            found._reader().execute("pragma busy_timeout = 1")
            assert found.head("UsrPkg") == {} and found.reset == "" and path.is_file()
        other.execute("rollback")
        other.close()
        with opened(path) as found:
            assert found.head("UsrPkg") == HEAD
        empty = Path(temp) / "empty.sqlite"
        empty.write_bytes(b"")
        with opened(empty) as found:
            assert found.head("UsrPkg") == {} and found.formats() == (None, "4") and found.reset == "" and empty.is_file()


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
    assert made.head("UsrPkg") == HEAD and made.path.is_file()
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


def test_case_is_folded_in_every_script():
    with tempfile.TemporaryDirectory() as temp:
        connection = store.connect(stored(temp), write=False)
        assert connection.execute("select fold('\u0416Stra\u00dfe'), fold(null), fold(7)").fetchone() == ("\u0436strasse", None, 7)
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
                                        code: {"kind": "csharp", "caption": "", "summary": "", "parent": None, "files": {code.name: [1, 1]}, "refs": ["UsrOrder"]}})
            made.save("UsrFar", HEAD, {NodeId("UsrFar", "Schemas", "UsrOrder"): ENTRIES[ORDER]})
        with opened(path, "UsrPkg", "UsrNext") as found:
            assert [node for node, _ in found.named("usrorder")] == [ORDER, code, layer] and dict(found.named("UsrNone")).keys() == {code} and found.named("usrorder")[0][1] == ENTRIES[ORDER]
            assert found.objects() == [ObjectFact(ORDER, "BaseEntity", "Order", "2 columns"), ObjectFact(layer, "BaseEntity", "", "")]
            status = NodeId("UsrPkg", "Schemas", "UsrStatus")
            assert found.bindings() == found.bindings(status) == [Binding(STATES, "UsrStatus", 1)] and found.bindings(ORDER) == []
            assert found.dependents(status) == found.dependents(NodeId("", "Schemas", "USRSTATUS")) == [Dependent(ORDER, "object", edge), Dependent(layer, "object", edge)]
            assert found.referrers(status) == [Referrer(ORDER, "object"), Referrer(STATES, "data"), Referrer(layer, "object")] and found.referrers(ORDER) == [Referrer(code, "csharp")]
            assert found.referrer_counts() == {"UsrStatus": 3, "UsrOrder": 1} and found.unreadable() == {BROKEN: "?"}
            assert found.files_of("csharp") == [ItemFiles(code, "csharp", [code.name])]
            assert [(node, len(paths)) for node, _, paths in found.files_of()] == [(BROKEN, 1), (ORDER, 1), (STATES, 1), (code, 1), (layer, 2)]
        with opened(path, "UsrNext", "UsrPkg") as found:
            assert [fact.node for fact in found.objects()] == [layer, ORDER]
            found.save("UsrPkg", HEAD, ENTRIES | {NodeId("UsrPkg", "Data", "UsrBad"): {"schema": "UsrStatus", "error": "x", "files": {"Data/UsrBad/data.json": [1, 1]}}})
            assert [binding.node for binding in found.bindings()] == [STATES]  # one that cannot be read has no rows to tell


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
        assert (size.format, size.own_format, size.fts5, size.platform, size.packages) == ("4", "4", store.FTS5, "", [("UsrPkg", "2026-12-27T00:00:00", 1)])
        assert size.kilobytes > 1 and size.rows == {"packages": 1, "nodes": 3, "files": 3, "edges": 1, "refs": 2, "captions": 4, "platform_captions": 0, "site_columns": 0, "site_schemas": 0}


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
