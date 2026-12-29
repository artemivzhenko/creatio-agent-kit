"""The bridge writes down everything an item is made from:  python tests/infrastructure/test_kinds.py  (crt-ep on PYTHONPATH)

The observer below and the recorder of the bridge share no code: it hears what Python itself reports of files opened and folders read, and stands in
for the questions of `os`. It leaves out the scan of the workspace, which an item uses through its look-ups, and what `glob` asks on its way, which
the listing says. Not seen by either: a file opened by a library in C.
"""

import json
import os
import pickle
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path += [str(ROOT / "parity"), str(ROOT.parent / "creatio-knowledge-base/no-code/tools")]  # the bridge needs the current tree

from creatio_schemas.describe import registry  # noqa: E402
from creatio_schemas.workspace import Workspace as OldWorkspace  # noqa: E402
from workspaces import break_files, fixture_workspace  # noqa: E402

from crt_ep.domain.schema.identity import NodeId  # noqa: E402
from crt_ep.infrastructure.legacy import kinds  # noqa: E402

seen = None  # {what: paths from the workspace} while an item is watched
watched = ""


def around(package):
    """(the workspace, its folder of packages) of a package folder."""
    packages = Path(os.path.abspath(package)).parent
    return (packages.parent if packages.name == "packages" else packages), packages


def build_item(package, name):
    collection = "Files" if name.endswith(".cs") else "SqlScripts" if (package / "SqlScripts" / name).is_dir() else "Schemas"
    return kinds.CurrentKinds(*around(package)).build_item(NodeId(package.name, collection, name), [], "en-US", "")


def inside(path):
    path = os.path.normpath(os.path.join(os.getcwd(), os.fsdecode(path)))
    return path[len(watched):].lstrip(os.sep).replace(os.sep, "/") if (path + os.sep).startswith(watched + os.sep) else None


def below(*names):
    """Is a function of one of these (file, name) running?"""
    frame = sys._getframe(2)
    while frame:
        if any(frame.f_code.co_name in functions and file in frame.f_code.co_filename.replace(os.sep, "/") for file, functions in names):
            return True
        frame = frame.f_back
    return False


SCAN = ("creatio_schemas/workspace.py", ("__init__", "_fingerprint"))
GLOB = ("pathlib", ("glob", "rglob"))


def hear(event, args):
    what = {"open": "opened", "os.scandir": "listed", "os.listdir": "listed"}.get(event)
    if seen is not None and what and not isinstance(args[0], int):
        path = inside(args[0] or ".")
        if path is not None and not below(SCAN):
            seen[what].add(path)


def ask(real):
    def asked(path, *args, **kwargs):
        def heard(what):
            name = inside(path) if seen is not None and not isinstance(path, int) else None
            if name is not None and not below(SCAN, GLOB):
                seen[what].add(name)
        try:
            answer = real(path, *args, **kwargs)
        except OSError:
            heard("absent")
            raise
        heard("there" if answer or real is not REAL["exists"] and os.path.lexists(path) else "absent")
        return answer
    return asked


REAL = {name: getattr(os.path, name) for name in ("isfile", "isdir", "exists")}
sys.addaudithook(hear)
for name, real in REAL.items():
    setattr(os.path, name, ask(real))
os.stat = ask(os.stat)  # what `pathlib` asked by before Python 3.13, and what is behind `os.path` outside Windows


def missed(workspace, call):
    """(the answer, its inputs, what the observer saw and the inputs do not say)."""
    global seen, watched
    watched, seen = str(workspace), {"opened": set(), "there": set(), "absent": set(), "listed": set()}
    try:
        answer, inputs = call()
        heard = seen
    finally:
        seen = None
    there = inputs.files | {path for path, found in inputs.bases.items() if found}
    folders = {folder for folder, _ in inputs.listed}
    lost = {"opened": heard["opened"] - there, "there": heard["there"] - there - inputs.folders - folders,
            "absent": heard["absent"] - inputs.absent - {path for path, found in inputs.bases.items() if not found},
            "listed": {path for path in heard["listed"] - inputs.absent if not any(path == folder or folder == "" or path.startswith(folder + "/") for folder in folders)}}
    assert heard["opened"] or not inputs.files, "the observer is deaf"
    return answer, inputs, {what: paths for what, paths in lost.items() if paths}


def items(workspace):
    """(label, call) of every item: what the index asks the bridge."""
    for package in sorted((workspace / "packages").iterdir()):
        bound = kinds.CurrentKinds(*around(package))
        found = [path.name for top in ("Schemas", "SqlScripts") if (package / top).is_dir() for path in sorted((package / top).iterdir())]
        found += [path.relative_to(package).as_posix() for path in sorted((package / "Files").rglob("*.cs"))]
        for name in found:
            tops = [package / name] if name.endswith(".cs") else [package / "Schemas" / name, package / "SqlScripts" / name]
            files = [path.relative_to(package).as_posix() for top in tops for path in ([top] if top.is_file() else sorted(top.rglob("*"))) if path.is_file()]
            node = NodeId(package.name, files[0].partition("/")[0], name)
            yield f"{package.name}/{name}", lambda bound=bound, node=node, files=files: bound.build_item(node, files, "en-US", "")
        for path in sorted(package.glob("Data/*/descriptor.json")):
            name = json.loads(path.read_text(encoding="utf-8-sig"))["Descriptor"]["Schema"]["Name"]
            yield f"{package.name}/Data/{path.parent.name}", lambda bound=bound, name=name: bound.object_named(name, "")


def test_every_item_says_what_it_was_made_from():
    for broken in (False, True):
        with tempfile.TemporaryDirectory() as temp:
            workspace = fixture_workspace(Path(temp).resolve() / "ws")
            if broken:
                break_files(workspace)
            OldWorkspace(next((workspace / "packages").iterdir()))  # the scan is there before the first item
            count, foreign, misses, errors = 0, 0, 0, 0
            for label, call in items(workspace):
                answer, inputs, lost = missed(workspace, call)
                assert not lost and inputs.complete, (label, lost)
                own = f"packages/{label.split('/')[0]}/"
                count, foreign, misses = count + 1, foreign + any(not path.startswith(own) for path in inputs.files), misses + sum(not hits for hits in inputs.lookups.values())
                errors += bool(getattr(answer, "error", ""))
            assert count >= 50 and foreign >= 10 and misses >= 100 and (errors >= 4) == broken, (count, foreign, misses, errors)


def test_the_collection_chooses_the_reader():
    """An object, a script and a binding of one name; then the object without its descriptor, which is nothing else of its name."""
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        for folder, root in (("SqlScripts", "SqlScript"), ("Data", "Descriptor")):
            (package / folder / "UsrOrder").mkdir(parents=True)
            (package / folder / "UsrOrder/descriptor.json").write_text(json.dumps({root: {"UId": "5d2a1c3e-0000-4000-8000-000000000003", "Name": "UsrOrder"}}))
        (package / "Schemas/UsrOrder/metadata.json").write_text('{"MetaData": {"Schema": {}}}')

        def read(collection):
            return kinds.CurrentKinds(*around(package)).build_item(NodeId("UsrPkg", collection, "UsrOrder"), [], "en-US", "")[0]

        assert (read("Schemas").kind, read("Schemas").uid[-1]) == ("object", "1") and (read("SqlScripts").kind, read("SqlScripts").uid[-1]) == ("sql", "3")
        (package / "Schemas/UsrOrder/descriptor.json").unlink()
        assert read("SqlScripts").kind == "sql"
        for gone in ("SqlScripts", "Data"):
            assert read("Schemas").kind == "?" and "no schema named UsrOrder" in read("Schemas").error
            shutil.rmtree(package / gone)
        assert "has no schema, SQL script, data binding or C# file named UsrOrder" in read("Schemas").error  # the words of the current tree


def test_a_reader_past_the_recorder_is_found():
    with tempfile.TemporaryDirectory() as temp:
        workspace = fixture_workspace(Path(temp).resolve() / "ws")
        (workspace / "planted.txt").write_text("x")
        (workspace / "folder").mkdir()
        call = dict(items(workspace))["objects_UsrPkg/UsrOrder"]
        plants = {"opened": lambda item: open(workspace / "planted.txt").close(), "listed": lambda item: os.listdir(workspace / "folder"),
                  "there": lambda item: os.path.isfile(workspace / "planted.txt"), "absent": lambda item: os.path.exists(workspace / "gone.txt")}
        for what, plant in plants.items():
            with patch.object(kinds, "_parent_of", plant):
                assert what in missed(workspace, call)[2], what
        assert not missed(workspace, call)[2]


# ---------- what is written down ----------

def small(temp):
    """A workspace of one package: an object, a page and an empty folder."""
    package = Path(temp).resolve() / "ws/packages/UsrPkg"
    for name, number, manager in (("UsrOrder", 1, "EntitySchemaManager"), ("UsrOrderPage", 2, "ClientUnitSchemaManager")):
        (package / "Schemas" / name).mkdir(parents=True)
        says = {"UId": f"5D2A1C3E-0000-4000-8000-00000000000{number}", "Name": name, "ManagerName": manager}
        (package / f"Schemas/{name}/descriptor.json").write_text(json.dumps({"Descriptor": says}), encoding="utf-8")
    (package / "descriptor.json").write_text("{}")
    (package / "Empty").mkdir()
    return package


def written(package, read):
    with kinds.recording(*around(package)) as recorder:
        read()
    return recorder.inputs()


def said(inputs):
    """The fields that say anything."""
    return {name: value for name, value in ((name, getattr(inputs, name)) for name in ("files", "folders", "absent", "listed", "lookups", "bases")) if value} | (
        {} if inputs.complete else {"complete": False})


def test_the_fields():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        order, base = package / "Schemas/UsrOrder", package.parents[1] / ".creatio-bases/UsrPkg/UsrOrder.json"
        file = "packages/UsrPkg/Schemas/UsrOrder/descriptor.json"
        (order / "note.xml").write_text("<a/>")
        for read, expected in (
                (lambda: (order / "descriptor.json").read_bytes(), {"files": {file}}),
                (lambda: (order / "descriptor.json").is_dir(), {"files": {file}}),
                (lambda: order.is_file(), {"folders": {"packages/UsrPkg/Schemas/UsrOrder"}}),  # there, and no file: not absent
                (lambda: (order / "gone.json").exists(), {"absent": {"packages/UsrPkg/Schemas/UsrOrder/gone.json"}}),
                (lambda: (package / "Empty").glob("*.js"), {"listed": {("packages/UsrPkg/Empty", "*.js"): ()}}),
                (lambda: order.rglob("*.json"), {"listed": {("packages/UsrPkg/Schemas/UsrOrder", "**/*.json"): ("descriptor.json",)}}),
                (lambda: (package / "Schemas").glob("*/*.xml"), {"listed": {("packages/UsrPkg/Schemas", "*/*.xml"): ("UsrOrder/note.xml",)}}),
                (lambda: (package / "Schemas").iterdir(), {"listed": {("packages/UsrPkg/Schemas", "*"): ("UsrOrder", "UsrOrderPage")}}),
                (lambda: (package / "NoData").glob("*"), {"absent": {"packages/UsrPkg/NoData"}}),
                (lambda: package.parents[1].iterdir(), {"listed": {("", "*"): ("packages",)}}),  # the workspace folder itself is inside
                (lambda: base.is_file(), {"bases": {".creatio-bases/UsrPkg/UsrOrder.json": False}})):
            assert said(written(package, read)) == expected, expected
        for fail, expected in ((lambda: (package / "NoData").iterdir(), "packages/UsrPkg/NoData"), (lambda: (order / "gone.json").read_text(), "packages/UsrPkg/Schemas/UsrOrder/gone.json"),
                               (lambda: kinds.old_files.read_text(order / "gone.json"), "packages/UsrPkg/Schemas/UsrOrder/gone.json")):
            inputs = written(package, lambda: raises(FileNotFoundError, fail))
            assert said(inputs) == {"absent": {expected}}, inputs
        base.parent.mkdir(parents=True)
        base.write_text("{}")
        assert said(written(package, lambda: kinds.old_files.read_text(base))) == {"bases": {".creatio-bases/UsrPkg/UsrOrder.json": True}}


def test_look_ups_with_their_misses():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        hit = kinds.Hit("UsrPkg/Schemas/UsrOrder", "UsrOrder", "5d2a1c3e-0000-4000-8000-000000000001", "5d2a1c3e-0000-4000-8000-000000000001", "EntitySchemaManager")
        workspace = OldWorkspace(package)
        assert said(written(package, lambda: workspace.find("UsrOrder"))) == {"lookups": {("usrorder", None): (hit,)}}
        assert said(written(package, lambda: workspace.find("UsrOrder", "ProcessSchemaManager"))) == {"lookups": {("usrorder", "ProcessSchemaManager"): ()}}
        resolver = kinds.Resolver(workspace, "")
        assert said(written(package, lambda: [resolver.object_named(word) for word in ("UsrOrder", "UsrGhost")])) == {
            "lookups": {("usrorder", "EntitySchemaManager"): (hit,), ("usrghost", "EntitySchemaManager"): ()}}
        found, inputs = kinds.CurrentKinds(*around(package)).object_named("UsrOrder", "")
        assert found == ("UsrOrder", hit.uid) and inputs.lookups == {("usrorder", "EntitySchemaManager"): (hit,)}
        assert kinds.CurrentKinds(*around(package)).object_named("UsrGhost", "")[0] == ("UsrGhost", None)
        layer = package.parent / "UsrPkg2/Schemas/UsrOrder/descriptor.json"
        layer.parent.mkdir(parents=True)
        layer.write_text(json.dumps({"Descriptor": {"UId": "own", "Name": "UsrOrder", "ManagerName": "EntitySchemaManager", "ExtendParent": True, "Parent": {"UId": hit.uid}}}))
        assert written(package, lambda: OldWorkspace(package).find("own")).lookups == {
            ("own", None): (kinds.Hit("UsrPkg2/Schemas/UsrOrder", "UsrOrder", "own", hit.uid, hit.manager),)}


def test_a_scan_that_stops_makes_the_item_incomplete():
    with tempfile.TemporaryDirectory() as temp:
        workspace = fixture_workspace(Path(temp).resolve() / "ws")
        calls = dict(items(workspace))
        broken = workspace / "packages/UsrOther/Schemas/UsrBroken/descriptor.json"
        broken.parent.mkdir(parents=True)
        whole = {}
        for text in ("{}", '{"Descriptor": {}}', "{}"):
            broken.write_text(text)
            for label in ("objects_UsrPkg/UsrOrder", "process_UsrPkg/UsrDeleteOldLogs_Process"):
                OldWorkspace.forget(workspace / "packages")
                item, inputs = calls[label]()
                assert inputs.complete == (text == "{}") == (not item.edges_error), (label, text, item.edges_error)
                if inputs.complete:
                    assert whole.setdefault(label, (item, inputs)) == (item, inputs)


def test_a_look_up_in_another_workspace_makes_the_item_incomplete():
    with tempfile.TemporaryDirectory() as temp:
        package = small(Path(temp) / "one")
        for same in (package, package / "../UsrPkg", package.parent / "UsrOther"):
            assert written(package, lambda: OldWorkspace(same).find("UsrOrder")).complete, same
        for other in (small(Path(temp) / "two"), small(package.parents[1] / "nested")):
            assert not written(package, lambda: OldWorkspace(other).find("UsrOrder")).complete, other


def test_what_cannot_be_written_down_is_said():
    with tempfile.TemporaryDirectory() as temp:
        package, elsewhere = small(temp), Path(temp).resolve() / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "x.json").write_text("{}")
        for read in (lambda: [s for s in OldWorkspace(package).schemas], lambda: (elsewhere / "x.json").read_bytes(), lambda: elsewhere.glob("*"), lambda: elsewhere.is_dir()):
            assert said(written(package, read)) == {"complete": False}
        assert said(written(package, lambda: kinds.old_files.read_text(Path(registry.__file__)))) == {}  # the kit's own files do not change with the workspace
    fixture = Path(kinds.KIT) / "pages/tests/fixtures/UsrPkg"  # a workspace inside the kit is a workspace
    assert said(written(fixture, lambda: [kinds.old_files.read_text(path) for path in (fixture / "descriptor.json", Path(registry.__file__))])) == {"files": {"UsrPkg/descriptor.json"}}


def test_another_spelling_of_the_workspace_is_the_same_folder():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        expected = {"files": {"packages/UsrPkg/descriptor.json"}}
        assert said(written(package / "../UsrPkg", (package / "Empty/../descriptor.json").read_bytes)) == expected
        if os.name == "nt":
            inputs = written(Path(str(package.parents[1]).swapcase()) / "packages/UsrPkg", (package / "descriptor.json").read_bytes)
            assert said(inputs) == expected, inputs
        fixtures = Path(kinds.KIT) / "pages/tests/fixtures"
        for name, folder, linked, real in (("link", package.parents[1], "packages/UsrPkg", package), ("kit", fixtures, "UsrPkg", fixtures / "UsrPkg")):
            link = Path(temp).resolve() / name
            if os.name == "nt":  # a junction needs no right
                import _winapi
                _winapi.CreateJunction(str(folder), str(link))
            else:
                link.symlink_to(folder, target_is_directory=True)
            assert said(written(link / linked, (real / "descriptor.json").read_bytes)) == {"files": {f"{linked}/descriptor.json"}}
            os.rmdir(link) if os.name == "nt" else link.unlink()  # the link alone: what it leads to stays


def test_the_inputs_do_not_change_afterwards():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        _, inputs = build_item(package, "UsrOrder")
        for change in (lambda: inputs.files.add("x"), lambda: inputs.lookups.clear(), lambda: inputs.listed.update(x=1), lambda: setattr(inputs, "complete", False)):
            raises((AttributeError, TypeError), change)


# ---------- threads, nesting, errors ----------

def raises(kind, call):
    try:
        call()
    except kind as error:
        return error
    raise AssertionError(f"no {kind}")


def test_another_thread_is_answered_and_not_written_down():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        order, stop, answers, eager = package / "Schemas/UsrOrder/descriptor.json", threading.Event(), [], []

        def other():
            while not stop.is_set():
                found = (package / "Schemas").glob("*")
                eager.extend([found] if isinstance(found, (list, type(iter([])))) else [])
                answers.append((len(list(found)), (package / "Schemas/UsrOrderPage/descriptor.json").is_file(), len(OldWorkspace(package).find("UsrOrderPage"))))

        thread = threading.Thread(target=other)
        thread.start()
        try:
            for _ in range(200):
                assert said(written(package, order.read_bytes)) == {"files": {"packages/UsrPkg/Schemas/UsrOrder/descriptor.json"}}
        finally:
            stop.set()
            thread.join()
        assert answers and set(answers) == {(2, True, 1)} and not eager


def test_two_builds_at_once_are_both_right():
    with tempfile.TemporaryDirectory() as temp:
        workspace = fixture_workspace(Path(temp).resolve() / "ws")
        OldWorkspace(next((workspace / "packages").iterdir()))
        todo = list(items(workspace))
        alone = {label: call() for label, call in todo}
        together, start = [{}, {}], threading.Barrier(2)

        def build(number):
            start.wait()
            for label, call in todo[::-1 if number else 1]:
                together[number][label] = call()

        threads = [threading.Thread(target=build, args=(number,)) for number in (0, 1)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        assert together == [alone, alone]


def test_the_functions_are_replaced_once():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        build_item(package, "UsrOrder")
        before = (Path.read_text, Path.glob, OldWorkspace.find, kinds.old_files.open)
        build_item(package, "UsrOrder")
        assert before == (Path.read_text, Path.glob, OldWorkspace.find, kinds.old_files.open)


def test_an_item_inside_an_item_is_refused_and_an_exception_ends_the_recording():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        with kinds.recording(*around(package)) as recorder:
            raises(RuntimeError, lambda: build_item(package, "UsrOrder"))
            (package / "descriptor.json").read_bytes()  # the outer one goes on
        assert recorder.files == {"packages/UsrPkg/descriptor.json"}

        def fails():
            with kinds.recording(*around(package)):
                raise KeyboardInterrupt

        raises(KeyboardInterrupt, fails)
        (package / "descriptor.json").read_bytes()
        assert said(written(package, lambda: None)) == {}


def test_an_error_names_the_line_of_the_reader():
    with tempfile.TemporaryDirectory() as temp:
        package = small(temp)
        (package / "Schemas/UsrOrder/metadata.json").write_text("{}")
        with patch.object(kinds, "open_item", lambda package, name: kinds.old_files.read_text(package / "gone.json")):
            item, inputs = build_item(package, "UsrOrder")
        assert item.kind == "?" and item.edges is None and "(raised at files.py:" in item.error and inputs.absent == {"packages/UsrPkg/gone.json"}, item


def test_a_page_in_a_flat_folder_of_packages():
    """No `packages` folder: the workspace is the folder of the package itself, and a page looks for its layers in it."""
    with tempfile.TemporaryDirectory() as temp:
        workspace = fixture_workspace(Path(temp).resolve() / "ws")
        flat = Path(temp).resolve() / "flat"
        shutil.copytree(workspace / "packages", flat)
        page = next(path for path in sorted(flat.glob("pages_*/Schemas/*/*.js")))
        with kinds.recording(*around(page.parents[2])) as recorder:
            list(flat.iterdir())
            (flat / "packages").is_dir()
        assert recorder.complete and recorder.absent == {"packages"} and ("", "*") in recorder.listed
        _, inputs = build_item(page.parents[2], page.stem)
        assert inputs.complete and f"{page.parents[2].name}/Schemas/{page.stem}/{page.name}" in inputs.files


# ---------- the rest of the port ----------

def test_a_site_leaves_a_function_and_nothing_else():
    class Known:
        def sql(self, text):
            return [{"text": text}]

    with patch.object(kinds.old_environment, "open_environment", lambda name: Known()):
        rows = kinds.site_rows("dev")
    assert rows("select 1") == [{"text": "select 1"}] and not hasattr(rows, "__self__")


def test_kinds_columns_and_stock_lookups():
    with tempfile.TemporaryDirectory() as temp:
        workspace = fixture_workspace(Path(temp).resolve() / "ws")
        bound = kinds.CurrentKinds(workspace, workspace / "packages")
        assert bound.names()[:2] == ("sql", "data") and "object" in bound.names()
        script = sorted((workspace / "packages/sqlscripts_UsrPkg/SqlScripts").iterdir())[0]
        with patch.object(kinds, "Resolver", side_effect=kinds.Resolver) as made:  # the version picks the stock objects an edge can lead to
            bound.build_item(NodeId("sqlscripts_UsrPkg", "SqlScripts", script.name), [], "en-US", "8.2.3")
            bound.object_named("UsrOrder", "8.2.3")
        assert [call.args[1] for call in made.call_args_list] == ["8.2.3", "8.2.3"]
        assert "ActivityPriority" in bound.stock_lookups("") and bound.stock_lookups("8.2.3")
        columns = bound.own_columns("UsrOrder")
        assert {"Id", "CreatedOn"} < columns and any(name.startswith("Usr") for name in columns)


def test_a_replaced_function_still_says_who_it_is():
    kinds._install()
    assert (Path.read_text.__name__, Path.glob.__name__, OldWorkspace.find.__name__) == ("read_text", "glob", "find")
    assert pickle.loads(pickle.dumps(Path.read_text)) is Path.read_text


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
