"""The store of the index: one SQLite file for a workspace."""

import sqlite3
import tempfile
from pathlib import Path

from crt_ep.infrastructure.index import store

PACKAGE = {
    "format": 9, "package": "UsrPkg", "version": "1.0", "depends_on": ["UsrBase"], "culture": "en-US", "cultures": {"en-US": 2}, "built": "2026-12-27T00:00:00",
    "schemas": {
        "UsrBroken": {"kind": "?", "caption": "", "summary": "", "parent": None, "files": {"Schemas/UsrBroken/metadata.json": [1, 2]}, "refs": [], "error": "ValueError: x"},
        "UsrOrder": {"kind": "object", "caption": "Order", "summary": "2 columns", "parent": "BaseEntity", "files": {"Schemas/UsrOrder/metadata.json": [10, 20]},
                     "refs": ["UsrStatus"], "deps": [{"kind": "object", "name": "UsrStatus", "via": "lookup", "ref": "uid", "uid": "u2", "detail": ["UsrState"]}],
                     "columns": {"UsrState": "State", "UsrNote": None}, "uid": "u1"}},
    "data": {"UsrStates": {"schema": "UsrStatus", "columns": ["Name"], "rows": 1, "keys": [{"value": "new", "caption": "New"}], "files": {"Data/UsrStates/data.json": [3, 4]}, "refs": [], "deps": []}}}


def rows(path, sql):
    connection = sqlite3.connect(path)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def stored(temp, data=PACKAGE):
    path = Path(temp) / store.INDEX_DIR / store.STORE_NAME
    store.save_package(path, "UsrPkg", data)
    return path


def test_the_place_of_the_store():
    assert store.index_path(Path("ws/packages/UsrPkg")) == Path("ws/.creatio-index/crt-ep.sqlite")
    assert store.index_path(Path("flat/UsrPkg")) == Path("flat/.creatio-index/crt-ep.sqlite")


def test_a_package_comes_back_as_it_was_saved():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        assert store.load_package(path, "UsrPkg") == PACKAGE and store.load_package(path, "UsrOther") is None
        head, unreadable = store.load_head(path, "UsrPkg")
        assert unreadable == 1 and head == {key: value for key, value in PACKAGE.items() if key not in ("schemas", "data")}
        assert store.load_files(path, "UsrPkg") == {"UsrBroken": {"Schemas/UsrBroken/metadata.json": [1, 2]}, "UsrOrder": {"Schemas/UsrOrder/metadata.json": [10, 20]},
                                                    "Data/UsrStates": {"Data/UsrStates/data.json": [3, 4]}}
        assert rows(path, "select node, to_name, to_uid, via, detail from edges") == [("UsrOrder", "UsrStatus", "u2", "lookup", '["UsrState"]')]
        assert rows(path, "select node, to_name from refs order by node") == [("Data/UsrStates", "UsrStatus"), ("UsrOrder", "UsrStatus")]  # a binding refers to its object
        assert rows(path, "select node, kind, key, text from captions") == [("UsrOrder", "object", "", "Order"), ("UsrOrder", "column", "UsrState", "State"),
                                                                             ("UsrOrder", "column", "UsrNote", ""), ("Data/UsrStates", "lookup", "new", "New")]
        store.save_package(path, "UsrPkg", {**PACKAGE, "schemas": {}, "data": {}})
        assert [rows(path, f"select count(*) from {table}") for table in ("nodes", "files", "edges", "refs", "captions")] == [[(0,)]] * 5


def test_a_write_that_dies_leaves_the_package_as_it_was():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp)
        twice = {**PACKAGE, "data": {}, "schemas": {"UsrA": {"files": {"one.json": [1, 1]}}, "UsrB": {"files": {"one.json": [1, 1]}}}}  # one path in two nodes: the insert fails
        try:
            store.save_package(path, "UsrPkg", twice)
            raise AssertionError("the second row must be refused")
        except sqlite3.IntegrityError:
            pass
        assert store.load_package(path, "UsrPkg") == PACKAGE


def test_only_the_told_names_leave_the_head():
    with tempfile.TemporaryDirectory() as temp:
        path = stored(temp, {**PACKAGE, "touched": ["usra", "usrb", "usrc"]})
        store.forget_touched(path, "UsrPkg", frozenset({"usra", "usrc", "usrz"}))
        assert store.load_head(path, "UsrPkg")[0]["touched"] == ["usrb"]
        store.forget_touched(path, "UsrPkg", frozenset({"usrb"}))
        store.forget_touched(path, "UsrGone", frozenset({"usrb"}))
        assert store.load_package(path, "UsrPkg") == PACKAGE


def test_an_older_store_and_no_store():
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "none.sqlite"
        assert (store.format_of(path), store.load_head(path, "UsrPkg"), store.load_package(path, "UsrPkg")) == (None, None, None) and not path.exists()
        assert store.stats(path) == [f"{path}: no store yet (the first describe call or `index` builds it)"]
        path = stored(temp)
        assert store.format_of(path) == store.STORE_FORMAT
        connection = sqlite3.connect(path)
        connection.execute("update packages set head = replace(head, '\"store\": \"4\"', '\"store\": \"3\"')")
        connection.commit()
        connection.close()
        assert store.load_head(path, "UsrPkg") is None and store.load_package(path, "UsrPkg") is None
        (Path(temp) / "text.sqlite").write_bytes(b"not a database" * 100)
        for ask in (store.format_of, lambda path: store.load_head(path, "UsrPkg")):
            try:
                ask(Path(temp) / "text.sqlite")
                raise AssertionError("a foreign file must be said")
            except sqlite3.DatabaseError:
                pass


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


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
