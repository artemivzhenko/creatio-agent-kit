"""The shadow run on fixtures:  python tests/test_shadow.py"""

import json
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

PARITY = Path(__file__).resolve().parents[1] / "parity"
sys.path.append(str(PARITY))

import shadow  # noqa: E402
from shadow import TABLES, TREES, compared  # noqa: E402
from workspaces import break_files, fixture_workspace, shapes_workspace  # noqa: E402


def run(*arguments):
    done = subprocess.run([sys.executable, str(PARITY / "shadow.py"), *map(str, arguments)], capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


def small_workspace(target):
    return fixture_workspace(target, "objects_UsrPkg", "pages_UsrPkg")


def test_two_workspaces_are_equal_and_no_name_is_said():
    with tempfile.TemporaryDirectory() as temp:
        whole, broken = small_workspace(Path(temp) / "UsrSecretOne"), fixture_workspace(Path(temp) / "UsrSecretTwo")
        break_files(broken)
        script = sorted(broken.glob("packages/sqlscripts_UsrPkg/SqlScripts/*/*.sql"))[0]
        strings = sorted(broken.glob("packages/objects_UsrPkg/Resources/*/resource.en-US.xml"))[0].with_name("resource.mk-MK.xml")
        strings.write_text("<Resources />", encoding="utf-8")
        for path in (script, strings):  # the current tree counts the culture of the second as empty, the copy does not count it
            path.write_bytes(path.read_bytes().decode("utf-8-sig").encode("utf-16"))
        before = {path: path.stat().st_mtime_ns for path in Path(temp).rglob("*")}
        code, out = run(whole, broken)
        assert code == 0 and "equal: 2 of 2" in out and out.count("unchanged") == 2, out
        assert out.count("packages not in line after the build: 0, items behind: 0, items that any change makes again: 0") == 2 and out.count(", again 0.") == 4, out
        assert out.count("differ: 0") == 2 * len(TABLES) and "nodes" in out and out.count("for a file the platform refuses") == 1, out
        assert "Usr" not in out and temp not in out and before == {path: path.stat().st_mtime_ns for path in Path(temp).rglob("*")}, out


def test_the_shapes_of_a_real_disk():
    with tempfile.TemporaryDirectory() as temp:
        code, out = run(shapes_workspace(Path(temp) / "UsrSecret"))
        assert "packages not in line after the build: 0, items behind: 0, " in out and out.count("differ: 0") == len(TABLES) and code == 0, out


def test_a_comment_with_class_does_not_split_the_shadow_run():
    """The current side finds declarations and UIds by the rules of `crt_ep`, so what a comment says in a plain file stays equal."""
    with tempfile.TemporaryDirectory() as temp:
        ws = small_workspace(Path(temp) / "UsrSecret")
        cs = ws / "packages/objects_UsrPkg/Files/cs"
        cs.mkdir(parents=True, exist_ok=True)
        (cs / "UsrComment.cs").write_text("// the class that holds values\npublic class UsrComment { }\n", encoding="utf-8")
        uid = json.loads((ws / "packages/objects_UsrPkg/Schemas/UsrOrder/descriptor.json").read_text(encoding="utf-8-sig"))["Descriptor"]["UId"]
        (cs / "UsrUsesThat.cs").write_text(f"// that value is checked\n// {uid}0\npublic class UsrUsesThat {{ UsrGhost ghost; }}\n", encoding="utf-8")
        (cs / "UsrGuide.cs").write_text("/*\npublic class UsrGhost { }\n*/\n", encoding="utf-8")
        code, out = run(ws)
        assert code == 0 and "equal: 1 of 1" in out and out.count("differ: 0") == len(TABLES), out


def test_a_package_that_is_not_in_line_is_a_finding_and_what_others_write_is_no_change():
    with tempfile.TemporaryDirectory() as temp:
        workspace = small_workspace(Path(temp) / "UsrSecret")
        written = workspace / ".git/index"
        written.parent.mkdir()
        for behind, items in ((0, 0), (3, 0), (0, 3)):
            def side(tree, *given):  # a program outside writes into `.git` meanwhile
                written.write_text(tree * (behind + items + 1))
                return {"seconds": 1, "again": 0.1} | ({"behind": behind, "open": 7, "items": items} if tree == "new" else {})

            with patch.object(shadow, "side", side), patch.object(shadow, "store_in", lambda folder: folder), patch.object(shadow, "rows_of", lambda db: rows()), patch("builtins.print") as said:
                assert shadow.shadow(workspace) == (not behind and not items)
            lines = [call.args[0] for call in said.call_args_list]
            assert f"  packages not in line after the build: {behind}, items behind: {items}, items that any change makes again: 7" in lines and "unchanged" in lines[-1], lines


def test_an_item_that_is_behind_is_found_whatever_the_store_says():
    with tempfile.TemporaryDirectory() as temp:
        workspace, folder = small_workspace(Path(temp) / "ws"), Path(temp) / "store"
        sys.path.append(str(TREES["current"]))  # the bridge needs it
        shadow.index_of("new", folder)(workspace)
        db = shadow.store_in(folder)
        assert shadow.items_behind(workspace, db) == []
        connection = sqlite3.connect(db)
        with connection:
            connection.execute("update nodes set made_from = json_set(made_from, '$.files', json('{\"packages/gone.json\": [1, 1]}')) where rowid = 1")
        connection.close()
        assert [what for _, what in shadow.items_behind(workspace, db)] == ["packages/gone.json"] and shadow.of_itself(db)["behind"] == 0


def rows(**changed):
    """The tables of a store with one item."""
    node = {"package": "UsrPkg", "name": "UsrOrder", "entry": json.dumps({"kind": "object", **changed})}
    return {table: Counter() for table in TABLES} | {"packages": Counter([json.dumps({"name": "UsrPkg", "unreadable": int("error" in changed)})]), "nodes": Counter([json.dumps(node)])}


def test_a_difference_is_counted_and_only_a_refused_file_is_a_reason():
    assert compared(rows(), rows())["nodes"] == (1, 0, 0, 0, 0, 0)
    assert compared(rows(), rows(caption="x"))["nodes"] == (1, 0, 0, 0, 0, 2)
    refused = compared(rows(), rows(error="Schemas/UsrOrder/x.sql: UTF-16; the platform reads UTF-8"))
    assert refused["nodes"] == (1, 2, 0, 0, 0, 0) and refused["packages"] == (1, 0, 0, 0, 0, 0), refused
    assert compared(rows(), rows(error="ValueError: x"))["nodes"] == (1, 0, 0, 0, 0, 2)
    assert compared(rows(error="x (raised at index.py:7)"), rows(error="x (raised at build.py:91)"))["nodes"] == (1, 0, 0, 0, 0, 0)
    assert compared(rows(error="x (raised at files.py:7)"), rows(error="x (raised at files.py:91)"))["nodes"] == (1, 0, 0, 0, 0, 2)


def test_a_script_beside_a_schema_of_its_name_is_a_reason_of_its_own():
    """Only when the new side has both, and only for these two."""
    both = rows()
    both["nodes"] += Counter([json.dumps({"package": "UsrPkg", "name": "UsrOrder", "entry": json.dumps({"kind": "sql", "error": "x"})})])
    both["packages"] = rows(error="x")["packages"]  # the script cannot be read, and the current tree does not see it
    said = compared(rows(caption="x"), both)
    assert said["nodes"] == (2, 0, 3, 0, 0, 0) and said["packages"] == (1, 0, 0, 0, 0, 0), said
    both["nodes"] += Counter([json.dumps({"package": "UsrPkg", "name": "UsrLine", "entry": "{}"})])
    assert compared(rows(), both)["nodes"] == (3, 0, 1, 0, 0, 1)


def test_an_item_that_names_itself_in_another_case_is_a_reason_of_its_own():
    """The current tree makes it a user of itself. A binding keeps the object it fills, whatever its own name."""
    def store(orders, rows_refs, fills=None):
        entries = {"UsrOrder": {"refs": orders}, "Data/UsrRows": {"refs": [], "schema": fills}}
        return {table: Counter() for table in TABLES} | {
            "nodes": Counter(json.dumps({"package": "UsrPkg", "name": name, "entry": json.dumps(entry)}, sort_keys=True) for name, entry in entries.items()),
            "refs": Counter(json.dumps({"package": "UsrPkg", "node": node, "to_name": name}, sort_keys=True) for node, names in (("UsrOrder", orders), ("Data/UsrRows", rows_refs)) for name in names)}

    current = store(["USRORDER", "UsrLine"], ["usrrows"], "usrrows")
    said = compared(current, store(["UsrLine"], ["usrrows"], "usrrows"))
    assert said["nodes"] == (2, 0, 0, 1, 0, 0) and said["refs"] == (2, 0, 0, 1, 0, 0), said
    assert compared(current, current)["nodes"][-1] == 2 and compared(store([], ["usrrows"]), store([], []))["refs"] == (0, 0, 0, 1, 0, 0)
    assert compared(store(["UsrLine"], []), store([], []))["refs"] == (0, 0, 0, 0, 0, 1)


def test_a_class_of_a_source_schema_is_a_reason_of_its_own():
    """Extra refs to a `source` schema (and their entries in `nodes`) are counted; non-source refs, dropped refs, and other edits still fail."""
    def store(use_refs, *, caption=""):
        nodes = [
            {"package": "UsrPkg", "name": "UsrLogic", "kind": "source", "entry": json.dumps({"kind": "source", "refs": []})},
            {"package": "UsrPkg", "name": "UsrOrder", "kind": "object", "entry": json.dumps({"kind": "object", "refs": []})},
            {"package": "UsrPkg", "name": "UsrUse", "kind": "csharp", "entry": json.dumps({"kind": "csharp", "caption": caption, "refs": use_refs})},
        ]
        return {table: Counter() for table in TABLES} | {
            "nodes": Counter(json.dumps(n, sort_keys=True) for n in nodes),
            "refs": Counter(json.dumps({"package": "UsrPkg", "node": "UsrUse", "to_name": to}, sort_keys=True) for to in use_refs),
        }

    said = compared(store([]), store(["UsrLogic"]))
    assert said["nodes"] == (3, 0, 0, 0, 1, 0) and said["refs"] == (1, 0, 0, 0, 1, 0), said
    assert compared(store([]), store(["UsrOrder"]))["refs"][-1] == 1  # non-source ref is unnamed
    assert compared(store(["UsrLogic"]), store([]))["refs"][-1] == 1  # dropped source ref is unnamed
    assert compared(store([]), store(["UsrLogic"], caption="x"))["nodes"][-1] == 2  # other node change still differs


def test_the_cultures_of_a_package_are_read_from_both_places():
    def packages(cultures, head):
        with tempfile.TemporaryDirectory() as temp:
            connection = sqlite3.connect(Path(temp) / "store.sqlite")
            for table in TABLES:
                connection.execute(f"create table {table} (name, cultures, head)")
            connection.execute("insert into packages values ('UsrPkg', ?, ?)", (json.dumps(cultures), json.dumps({"cultures": head, "built": "now", "seconds": 1})))
            connection.commit()
            connection.close()
            return shadow.rows_of(Path(temp) / "store.sqlite")["packages"]
    one = packages({"en-US": 2, "mk-MK": 0}, {"en-US": 2, "mk-MK": 0})
    assert one == packages({"en-US": 2}, {"en-US": 2}) and one != packages({"en-US": 3}, {"en-US": 2}) and one != packages({"en-US": 2}, {"en-US": 3})


def test_what_a_store_says_of_itself():
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "store.sqlite"
        connection = sqlite3.connect(path)
        for table, column, values in (("packages", "head", ({"seen": "x"}, {"seen": ""})), ("nodes", "made_from", ({}, {"look": "x"}, {"files": {}}))):
            connection.execute(f"create table {table} ({column})")
            connection.executemany(f"insert into {table} values (?)", [(json.dumps(value),) for value in values])
        connection.commit()
        connection.close()
        assert shadow.of_itself(path) == {"behind": 1, "open": 1}


def test_a_failure_names_no_path():
    with tempfile.TemporaryDirectory() as temp:
        code, out = run(Path(temp) / "UsrSecret")
        assert code == 1 and "the current side failed: FileNotFoundError" in out and "UsrSecret" not in out, out
        code, out = run("--measure", Path(temp) / "UsrSecret")
        assert code == 1 and "  failed: FileNotFoundError" in out and "UsrSecret" not in out and temp not in out, out
    said = subprocess.CompletedProcess([], 1, "", "Traceback\nValueError: two lines\nUsrSecret")
    with patch.object(shadow.subprocess, "run", return_value=said):
        try:
            shadow.side("new", False, "built", "", "")
        except SystemExit as stop:
            assert str(stop) == "the new side failed: ?", stop


def test_rows_of_checks_reasons_before_removing_them():
    for bad_node, bad_ref in (({"refs": ["UsrA"], "reasons": {"UsrA": "bogus"}}, None), ({"refs": ["UsrA"], "reasons": {}}, None), ({"refs": ["UsrA"], "reasons": {"UsrA": "uid"}}, "bogus")):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "store.sqlite"
            con = sqlite3.connect(path)
            for table in TABLES:
                if table == "nodes":
                    con.execute("create table nodes (package, name, entry)")
                    con.execute("insert into nodes values ('UsrPkg', 'UsrOrder', ?)", (json.dumps(bad_node),))
                elif table == "refs":
                    con.execute("create table refs (package, node, to_name, reason)")
                    con.execute("insert into refs values ('UsrPkg', 'UsrOrder', 'UsrA', ?)", (bad_ref or "uid",))
                else:
                    con.execute(f"create table {table} (x)")
            con.commit()
            con.close()
            try:
                shadow.rows_of(path)
                raise AssertionError((bad_node, bad_ref))
            except AssertionError as err:
                assert str(err), (bad_node, bad_ref)


def test_the_baseline_leaves_the_workspace_alone():
    with tempfile.TemporaryDirectory() as temp:
        workspace = small_workspace(Path(temp) / "UsrSecret") / "packages"  # a folder of packages without a workspace around it
        before = {path: path.stat().st_mtime_ns for path in workspace.rglob("*")}
        code, out = run("--measure", workspace)
        assert code == 0 and all(f"  {tree}, without orjson, {what}: " in out for tree in ("current", "new") for what in ("a full build", "nothing changed", "one object changed")), out
        assert "with orjson" in out and "Usr" not in out and before == {path: path.stat().st_mtime_ns for path in workspace.rglob("*")}, out


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
