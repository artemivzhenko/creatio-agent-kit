"""The look at a workspace gives the answers of the disk, and its snapshot says which files make which item:  python tests/infrastructure/test_look.py"""

import itertools
import json
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "parity"))

from workspaces import shapes_workspace  # noqa: E402

from crt_ep.application.index.build import cultures  # noqa: E402
from crt_ep.application.index.inputs import Reading  # noqa: E402
from crt_ep.domain.schema.identity import NodeId  # noqa: E402
from crt_ep.infrastructure.files import look as looks  # noqa: E402
from crt_ep.infrastructure.files.look import Look  # noqa: E402
from crt_ep.infrastructure.files.workspace import Workspace  # noqa: E402

PATTERNS = ("*", "*.js", "*.JS", "*.json", "resource.*.xml", "data.*.json", "**/*", "**/*.cs", "**/data.json", "**/DATA.json", "*/*", "*/*.json", "Schemas/*", "schemas/*", "SCHEMAS/*/descriptor.json",
            "*/Schemas/*/descriptor.json", "*/schemas/*/DESCRIPTOR.json", "Files/**/*.cs", "UsrOrder", "none/*", "UsrBare.*", "*.*.cs", "*order*")


def write(path, content=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())


def package(folder, name="UsrPkg"):
    write(folder / name / "descriptor.json", json.dumps({"Descriptor": {"Name": name}}))
    return folder / name


# ---------- the disk and the look ----------

def on_disk(path):
    try:
        found = os.stat(path)
    except (OSError, ValueError):
        return None
    return "" if os.path.isdir(path) else [found.st_size, found.st_mtime_ns]


def items_on_disk(package):
    """The rule of a snapshot once more, asked of the disk itself."""
    def files(folder):
        return {path.relative_to(package).as_posix(): on_disk(path) for path in folder.rglob("*") if path.is_file()}

    def is_item(collection, name):
        names = {os.path.normcase(child) for child in os.listdir(package / collection)} if (package / collection).is_dir() else set()
        inside = package / collection / name
        return os.path.normcase(name) in names and (any(path.is_file() for path in inside.rglob("*")) if collection == "Schemas" else "descriptor.json" in os.listdir(inside))

    found = {}
    for collection in ("Schemas", "SqlScripts", "Data"):
        for folder in (package / collection).iterdir() if (package / collection).is_dir() else ():
            if folder.is_dir() and files(folder) and (collection == "Data" or is_item(collection, folder.name)):
                found[collection, folder.name] = files(folder)
    for folder in (package / "Resources").iterdir() if (package / "Resources").is_dir() else ():
        claims = [(collection, folder.name[:at]) for at in range(len(folder.name) - 1, 0, -1) if folder.name[at] == "." for collection in ("Schemas", "SqlScripts")]
        owner = next((claim for claim in claims if folder.is_dir() and is_item(*claim)), None)
        if owner:
            next(own for (collection, name), own in found.items() if (collection, os.path.normcase(name)) == (owner[0], os.path.normcase(owner[1]))).update(files(folder))
    for path in (package / "Files").rglob("*.cs"):
        if path.is_file() and not {part.lower() for part in path.relative_to(package).parts[1:]} & {"bin", "obj"}:
            found["Files", path.relative_to(package).as_posix()] = {path.relative_to(package).as_posix(): on_disk(path)}
    return found


def rows_on_disk(folder, package):
    rows = [path for path in sorted(folder.rglob("data.json")) if "localization" not in [part.lower() for part in path.relative_to(folder).parts[:-1]] and path.stat().st_size]
    translated = sorted((folder / "Localization").glob("data.*.json"), key=lambda path: (path.name != "data.en-US.json", path.name))
    return [path.relative_to(package).as_posix() for path in rows], [path.relative_to(package).as_posix() for path in translated]


def linked(link, target):
    """A symbolic link, or None where this user may not make one."""
    try:
        link.symlink_to(target, target_is_directory=True)
        return link
    except OSError:
        return None


def test_the_look_and_the_disk_give_the_same_answer():
    """2,000 made-up questions over all the shapes, in the case of the disk and in another, with `packages` and without."""
    rng, asked = random.Random(5), 0
    with tempfile.TemporaryDirectory() as temp:
        workspace = shapes_workspace(Path(temp).resolve() / "ws")
        shapes = workspace / "packages/UsrShapes"
        write(workspace / ".creatio-bases/UsrShapes/Account.json", "{}")
        write(shapes / "SqlScripts/UsrView/descriptor.json", "{}")
        write(shapes / "Resources/UsrView.Sql/resource.en-US.xml", "x")
        write(shapes / "Schemas/UsrOrder.X/metadata.json", "{}")  # it claims `UsrOrder.X.Entity` before `UsrOrder` does
        write(shapes / "Resources/UsrOrder.X.Entity/resource.en-US.xml", "x")
        for name in ("Files/cs/UsrLong.c\u017f", "Resources/usrorder.Entity/re\u017fource.fr-FR.xml", "Schemas/UsrOrder\u03a3\u03a3/metadata.json", "Schemas/UsrOrder\u03c3\u03c2A/metadata.json"):
            write(shapes / name, "x")  # letters that are one or two, as the rule goes: a long s, a capital and a final sigma
        write(Path(temp) / "far/UsrFar.cs", "class UsrFar { }")
        linked(shapes / "Files/cs/linked", Path(temp).resolve() / "far")
        linked(shapes / "Files/cs/loop", shapes / "Files")
        flat = Path(temp).resolve() / "flat"
        shutil.copytree(workspace / "packages", flat, symlinks=True)
        write(flat / ".creatio-index/crt-ep.sqlite", "x")
        for root, start in ((workspace, workspace / "packages"), (flat, flat)):
            files = Workspace(root)
            look = files.look()
            there = [path.relative_to(root).as_posix() for path in start.rglob("*") if path.relative_to(root).parts[0] != ".creatio-index"]
            folders = [path for path in there if (root / path).is_dir()] + [start.relative_to(root).as_posix().removeprefix(".")]
            if root is flat:
                assert look.stamp(".creatio-index") is None and look.stamp(".creatio-index/crt-ep.sqlite") is None and ".creatio-index" not in look.listed("", "*")

            def another_case(path):
                return "/".join(rng.choice((part, part, part.swapcase(), part.upper(), part.lower())) for part in path.split("/"))

            for _ in range(600):
                path = another_case(rng.choice(there)) + rng.choice(("", "", "", "/none", "x"))
                assert look.stamp(path) == on_disk(root / path), path
                asked += 1
            for folder, pattern in rng.sample(list(itertools.product(folders, PATTERNS)), 400):
                folder = another_case(folder)
                expected = {path.relative_to(root / folder).as_posix() for path in (root / folder).glob(pattern)}
                if root is flat and not folder:
                    expected = {path for path in expected if path.split("/")[0].lower() != ".creatio-index"}
                assert set(look.listed(folder, pattern)) == expected, (folder, pattern)
                asked += 1
            for name in look.folders:
                nodes = look.snapshot(name)
                assert {(node.collection, node.name): stats for node, stats in nodes.items()} == items_on_disk(start / name), name
                for node in nodes:
                    if node.collection == "Data":
                        assert look.rows_of(node) == rows_on_disk(start / name / "Data" / node.name, start / name), node
        assert asked == 2000


def test_what_decides_about_an_answer_is_in_the_digest():
    """A folder that became a symbolic link has the same files with the same times, and `**` does not enter it any more."""
    tree = {"packages": {"UsrPkg": None}, "packages/UsrPkg": {"Files": None}, "packages/UsrPkg/Files": {"cs": None}, "packages/UsrPkg/Files/cs": {"UsrReader.cs": [1, 1]}}
    plain, as_a_link = Look("packages", tree), Look("packages", tree, frozenset({"packages/UsrPkg/Files/cs"}))
    assert len(plain.snapshot("UsrPkg")) == 1 and not as_a_link.snapshot("UsrPkg") and plain.digest != as_a_link.digest
    assert [look.listed("packages/UsrPkg", "Files/**/*.cs") for look in (plain, as_a_link)] == [["Files/cs/UsrReader.cs"], []] and as_a_link.listed("packages/UsrPkg", "Files/*/*.cs") == ["Files/cs/UsrReader.cs"]
    assert plain.digest == Look("packages", json.loads(json.dumps(tree))).digest


def test_a_change_of_anything_is_another_digest():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp) / "packages")
        write(folder / "Files/bin/x.txt")
        seen = [Workspace(folder).look().digest]
        for change in (lambda: (folder / "Schemas/UsrEmpty").mkdir(parents=True), lambda: write(folder.parent / "loose.zip"), lambda: write(folder / "Files/bin/x.txt", "x"), lambda: write(folder.parent.parent / ".creatio-bases/a.json"),
                       lambda: (folder.parent / "UsrNoPackage").mkdir(), lambda: (folder.parent / "loose.zip").unlink()):
            change()
            seen.append(Workspace(folder).look().digest)
        write(folder.parent.parent / ".creatio-index/crt-ep.sqlite", "x")
        write(folder.parent.parent / "project.json", "{}")
        assert len(set(seen)) == len(seen) and Workspace(folder).look().digest == seen[-1]


def test_a_package_is_found_in_any_spelling_the_disk_takes():
    """A path in another case is the same package on Windows, and it has one name: that of its folder."""
    if os.name != "nt":
        return
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp) / "packages")
        write(folder / "files/cs/UsrA.cs", "x")
        write(folder / "schemas/UsrOrder/metadata.json", "{}")
        write(folder / "resources/UsrOrder.Entity/resource.en-US.xml", "x")
        write(folder / "data/UsrRows/data.json", "{}")
        for name in ("UsrPkg", "usrpkg"):
            found = Workspace(folder.parent / name)
            assert found.packages == ("UsrPkg",)
            nodes = found.look().snapshot("UsrPkg")
            assert {node: list(stats) for node, stats in nodes.items()} == {
                NodeId("UsrPkg", "Schemas", "UsrOrder"): ["Schemas/UsrOrder/metadata.json", "Resources/UsrOrder.Entity/resource.en-US.xml"],
                NodeId("UsrPkg", "Files", "Files/cs/UsrA.cs"): ["Files/cs/UsrA.cs"], NodeId("UsrPkg", "Data", "UsrRows"): ["Data/UsrRows/data.json"]}
            assert found.look().listed(f"packages/{name}", "Schemas/*") == ["Schemas/UsrOrder"]


def test_only_the_folder_of_the_store_is_left_out():
    """By its path. The same name elsewhere is a folder like any other, for the look and for every reader."""
    with tempfile.TemporaryDirectory() as temp:
        for root, inside in ((Path(temp) / "ws", "packages/UsrPkg"), (Path(temp) / "flat", "UsrPkg")):
            write(root / inside / "descriptor.json", "{}")
            write(root / inside / "Schemas/.creatio-index/descriptor.json", '{"Descriptor": {"UId": "u1", "Name": "UsrInside"}}')
            write(root / ".creatio-index/crt-ep.sqlite", "x")
            found = Workspace(root)
            look = found.look()
            assert look.stamp(f"{inside}/Schemas/.creatio-index") == "" and list(found.schemas(look)[0]) == ["UsrPkg/Schemas/.creatio-index"] and look.listed(inside, "**/*.json") == [
                "Schemas/.creatio-index/descriptor.json", "descriptor.json"]
            assert look.stamp(".creatio-index") is None and look.stamp(".creatio-index/crt-ep.sqlite") is None


def test_a_link_that_leads_back_ends():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp).resolve() / "packages")
        write(folder / "Files/cs/x.cs", "x")
        if os.name == "nt":  # a junction needs no right
            import _winapi
            _winapi.CreateJunction(str(folder), str(folder / "Files/cs/back"))
        else:
            (folder / "Files/cs/back").symlink_to(folder, target_is_directory=True)
        look = Workspace(folder).look()
        assert look.stamp("packages/UsrPkg/Files/cs/back") == "" and [node.name for node in look.snapshot("UsrPkg")] == ["Files/cs/x.cs"]
        os.rmdir(folder / "Files/cs/back") if os.name == "nt" else (folder / "Files/cs/back").unlink()


def closing(*closed):
    """These folders do not say what is in them, as one that denies the reading of its list."""
    real = os.scandir

    def scandir(path):
        if any(Path(path) == folder for folder in closed):
            raise PermissionError(f"closed: {Path(path).name}")
        return real(path)

    return patch.object(looks.os, "scandir", scandir)


def test_a_closed_folder_is_one_without_names():
    """As `glob` has it. It is a hole only where an item of a package may lie."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        next_one, no_package = package(root / "packages", "UsrNext"), root / "packages/UsrLoose"
        for name in ("Schemas/UsrOrder/Deep/x.js", "SqlScripts/UsrView/descriptor.json", "Schemas/UsrOrder/descriptor.json", "Resources/UsrOrder.Entity/resource.en-US.xml", "Data/UsrRows/data.json", "Files/cs/x.cs", "Files/before/y.cs", "Files/bin/z.cs",
                     "Files/cs/obj/z.cs", "Assemblies/deep/x.dll"):
            write(next_one / name, "x")
        write(package(root / "packages") / "Files/cs/x.cs", "x")
        write(no_package / "Schemas/UsrA/metadata.json", "{}")
        write(root / ".creatio-bases/UsrNext/UsrOrder.json", "{}")
        whole = Workspace(temp).look()
        for closed in (no_package, no_package / "Schemas", root / ".creatio-bases", root / ".creatio-bases/UsrNext", next_one / "Assemblies", next_one / "Assemblies/deep", next_one / "Files/bin", next_one / "Files/cs/obj"):
            with closing(closed):
                look = Workspace(temp).look()
            path = closed.relative_to(root).as_posix()
            assert list(look.refused) == [path] and not look.unseen and look.stamp(path) == "" and look.listed(path, "*") == [] and look.snapshot("UsrNext") == whole.snapshot("UsrNext"), path
            assert look.digest != whole.digest, path
            hidden = {"/deep/x.json": True, "": False, "2/x.json": False}  # nothing says what is in it; the folder itself is there, and the one beside it is open
            assert {inside: look.is_hidden(path + inside) for inside in hidden} == hidden and look.is_hidden(path.upper() + "/x.json") == (os.name == "nt") and not whole.is_hidden(f"{path}/x.json"), path
        for closed in ("", "Schemas", "Schemas/UsrOrder", "Schemas/UsrOrder/Deep", "SqlScripts", "Resources/UsrOrder.Entity", "Data/UsrRows", "Files", "Files/cs"):
            with closing(next_one / closed):
                look = Workspace(temp).look()
            assert not closed or look.listed(f"packages/UsrNext/{closed}", "*") == [], closed
            assert {name: str(error) for name, error in look.unseen.items()} == {"UsrNext": f"closed: {(next_one / closed).name}"} and look.snapshot("UsrPkg") == whole.snapshot("UsrPkg"), closed
            again = look.remembering({"UsrNext": whole.snapshot("UsrNext")})
            path = "packages/UsrNext/Schemas/UsrOrder/descriptor.json"
            assert look.remembering({"UsrNext": {}}).stamp(path) is None and again.stamp_of_now(path) == look.stamp_of_now(path) == look.stamp(path), closed
            assert again.snapshot("UsrNext") == whole.snapshot("UsrNext") and again.stamp("packages/UsrNext/Files") == "" and look.snapshot("UsrNext") != whole.snapshot("UsrNext"), closed
        with closing(next_one / "Files/cs"):  # what was seen of the package goes with the rest: one moment, not two
            assert Workspace(temp).look().remembering({"UsrNext": {}}).snapshot("UsrNext") == {}


def test_the_folder_of_packages_itself_is_not_closed_silently():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp) / "packages")
        found = Workspace(folder)
        with closing(folder.parent):
            try:
                found.look()
                raise AssertionError("nothing was seen, and nobody says so")
            except PermissionError:
                pass


def test_the_folder_of_the_store_in_another_case():
    if os.name != "nt":
        return
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp) / "flat")
        (folder.parent / ".CREATIO-INDEX").mkdir()
        before = Workspace(folder).look()
        write(folder.parent / ".creatio-index/crt-ep.sqlite", "x")
        assert Workspace(folder).look().digest == before.digest and before.folders == ["UsrPkg"]


# ---------- which files make which item ----------

def test_the_snapshot_of_a_package():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for path in ("Schemas/UsrOrder/metadata.json", "Schemas/UsrOrder/descriptor.json", "Schemas/UsrOrder/Deep/x.js", "Schemas/UsrLost/metadata.json", "SqlScripts/UsrView/descriptor.json",
                     "SqlScripts/UsrView/UsrView.sql", "SqlScripts/UsrNoDescriptor/x.sql", "Resources/UsrOrder.Entity/resource.en-US.xml", "Resources/UsrOrder.X.Entity/resource.en-US.xml",
                     "Resources/UsrOther.Entity/resource.en-US.xml", "Data/UsrOrder/data.json", "Files/cs/UsrB.cs", "Files/cs/UsrA.cs", "Files/bin/UsrBuilt.cs", "Files/note.txt"):
            write(folder / path, "x" * len(path))
        (folder / "Data/UsrEmpty").mkdir()
        (folder / "Schemas/UsrEmpty/Deep").mkdir(parents=True)
        found = Workspace(folder).look().snapshot("UsrPkg")
        order = ["Schemas/UsrOrder/Deep/x.js", "Schemas/UsrOrder/descriptor.json", "Schemas/UsrOrder/metadata.json", "Resources/UsrOrder.Entity/resource.en-US.xml",
                 "Resources/UsrOrder.X.Entity/resource.en-US.xml"]
        assert {(node.collection, node.name): list(files) for node, files in found.items()} == {
            ("Schemas", "UsrLost"): ["Schemas/UsrLost/metadata.json"], ("Schemas", "UsrOrder"): order,
            ("SqlScripts", "UsrView"): sorted(["SqlScripts/UsrView/descriptor.json", "SqlScripts/UsrView/UsrView.sql"], key=lambda path: path.lower() if os.name == "nt" else path),
            ("Files", "Files/cs/UsrA.cs"): ["Files/cs/UsrA.cs"], ("Files", "Files/cs/UsrB.cs"): ["Files/cs/UsrB.cs"], ("Data", "UsrOrder"): ["Data/UsrOrder/data.json"]}
        assert [node.collection for node in found] == ["Schemas", "Schemas", "SqlScripts", "Files", "Files", "Data"] and {node.package for node in found} == {"UsrPkg"}
        size, time = found[NodeId("UsrPkg", "Files", "Files/cs/UsrA.cs")]["Files/cs/UsrA.cs"]
        assert (size, time) == (16, (folder / "Files/cs/UsrA.cs").stat().st_mtime_ns)


def test_a_folder_with_the_name_of_a_file_is_no_file():
    """Not of resources, and not of a translation: it holds nothing, so it is no input and no error."""
    with tempfile.TemporaryDirectory() as temp:
        folder, order, rows = package(Path(temp)), NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrRows")
        write(folder / "Schemas/UsrOrder/metadata.json", "{}")
        write(folder / "Data/UsrRows/data.json", "{}")
        for name in ("Resources/UsrOrder.Unknown/resource.de-DE.xml", "Data/UsrRows/Localization/data.en-US.json", "Data/UsrRows/Deep/data.json"):
            (folder / name).mkdir(parents=True)
        look = Workspace(folder).look()
        assert look.resources(order) == [] and look.rows_of(rows) == (["Data/UsrRows/data.json"], [])


def test_a_package_that_is_remembered_has_no_link_of_today():
    """A folder that became a symbolic link since would hide the files that were seen in it."""
    name = "packages/UsrPkg/Files/cs"
    tree = {"packages": {"UsrPkg": None, "UsrNext": None}, "packages/UsrPkg": {"Files": None}, "packages/UsrPkg/Files": {"cs": None}, name: {"x.cs": [1, 1]}, "packages/UsrNext": {"Files": None}, "packages/UsrNext/Files": {"cs": None}}
    before = Look("packages", tree).snapshot("UsrPkg")
    now = Look("packages", tree, frozenset({name, "packages/UsrNext/Files/cs"}))
    assert len(before) == 1 and now.snapshot("UsrPkg") == {} and now.remembering({"UsrPkg": before}).snapshot("UsrPkg") == before
    assert now.remembering({"UsrPkg": before}).links == {"packages/UsrNext/Files/cs"}


def test_only_the_patterns_of_the_readers_are_answered():
    look = Look("packages", {"packages": {}})
    for pattern in ("*/", "**", "a/**", "./*", "a/../*", "[a]*", "a?", "a./*", "a\\*", ""):
        try:
            look.listed("packages", pattern)
            raise AssertionError(pattern)
        except ValueError as error:
            assert repr(pattern) in str(error)


def test_who_a_resource_folder_belongs_to():
    """Of the names that claim a folder the longest, of a schema and a script the schema; a folder without a file as well."""
    order, script, longer, view = (NodeId("UsrPkg", *item) for item in (("Schemas", "UsrOrder"), ("SqlScripts", "UsrOrder"), ("SqlScripts", "UsrOrder.Entity"), ("SqlScripts", "UsrView")))
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for path in ("Schemas/UsrOrder/metadata.json", "SqlScripts/UsrOrder/descriptor.json", "SqlScripts/UsrOrder.Entity/descriptor.json", "SqlScripts/UsrView/descriptor.json", "SqlScripts/UsrOrder.X/x.sql",
                     *(f"Resources/{name}/resource.en-US.xml" for name in ("UsrOrder.Entity", "UsrOrder.X.Entity", "UsrOrder.Entity.Sql", "UsrView.Sql", "UsrOrders.Entity", "UsrOrder"))):
            write(folder / path)
        (folder / "Schemas/UsrView").mkdir()  # without a file it is no schema

        def owned():
            look = Workspace(folder).look()
            said = {node: [path.split("/")[1] for path in files if path.startswith("Resources/")] for node, files in look.snapshot("UsrPkg").items()}
            assert said == {node: [path.split("/")[1] for _, path in look.resources(node) or ()] for node in said} == {node: look.resource_folders(node) for node in said}
            return said

        assert owned() == {order: ["UsrOrder.Entity", "UsrOrder.X.Entity"], script: [], longer: ["UsrOrder.Entity.Sql"], view: ["UsrView.Sql"]}
        assert Workspace(folder).look().resources(script) is None
        shutil.rmtree(folder / "SqlScripts/UsrOrder.Entity")
        assert owned() == {order: ["UsrOrder.Entity", "UsrOrder.Entity.Sql", "UsrOrder.X.Entity"], script: [], view: ["UsrView.Sql"]}
        shutil.rmtree(folder / "Schemas/UsrOrder")
        assert owned() == {script: ["UsrOrder.Entity", "UsrOrder.Entity.Sql", "UsrOrder.X.Entity"], view: ["UsrView.Sql"]}
        write(folder / "Schemas/UsrOrder/metadata.json")
        write(folder / "SqlScripts/UsrOrder.Entity/Descriptor.json")  # another name than the scan asks for, which Windows finds all the same: no item
        write(folder / "Resources/UsrOrder..Entity/resource.en-US.xml")  # `UsrOrder.` is no name in the listing, and `UsrOrder` for Windows
        assert owned() == {order: ["UsrOrder..Entity", "UsrOrder.Entity", "UsrOrder.Entity.Sql", "UsrOrder.X.Entity"], script: [], view: ["UsrView.Sql"]}
        (folder / "Resources/UsrOrder.Unknown").mkdir()
        assert Workspace(folder).look().resource_folders(order)[-2:] == ["UsrOrder.Unknown", "UsrOrder.X.Entity"]


def test_the_resources():
    with tempfile.TemporaryDirectory() as temp:
        folder, strings = package(Path(temp)), "<Resources>{}</Resources>"
        for path, keys in (("UsrA.Entity/resource.en-US.xml", 2), ("UsrB.Entity/resource.en-US.xml", 1), ("UsrA.Entity/resource.uk-UA.xml", 0), ("UsrA.X/resource.de-DE.xml", 1)):
            write(folder / "Resources" / path, strings.format('<Item Name="k" Value="v" />' * keys))
        write(folder / "Resources/UsrA.Entity/resource.fr-FR.xml", "x".encode("utf-16"))  # it is not counted
        (folder / "Resources/UsrC.Entity").mkdir()
        for name in ("UsrA", "UsrC", "UsrD"):
            write(folder / "Schemas" / name / "descriptor.json", "{}")
        package(Path(temp), "UsrBare")
        found = Workspace(folder)
        look = found.look()
        assert cultures(Reading(found, look), "UsrPkg") == {"en-US": 3, "uk-UA": 0, "de-DE": 1} and cultures(Reading(found, look), "UsrBare") == {}
        assert look.resources(NodeId("UsrPkg", "Schemas", "UsrA")) == [(culture, f"Resources/{path}/resource.{culture}.xml") for path, culture in (
            ("UsrA.Entity", "en-US"), ("UsrA.Entity", "fr-FR"), ("UsrA.Entity", "uk-UA"), ("UsrA.X", "de-DE"))]
        write(folder / "Resources/UsrA.X/RESOURCE.fr-FR.xml", strings.format(""))
        assert [path.split("/")[-1] for _, path in found.look().resources(NodeId("UsrPkg", "Schemas", "UsrA"))][3:] == ["resource.de-DE.xml", *(["RESOURCE.fr-FR.xml"] if os.name == "nt" else [])]
        assert look.resources(NodeId("UsrPkg", "Schemas", "UsrC")) == [] and look.resources(NodeId("UsrPkg", "Schemas", "UsrD")) is None  # an empty folder is not none


def test_the_files_of_a_binding():
    with tempfile.TemporaryDirectory() as temp:
        folder, node = package(Path(temp)), NodeId("UsrPkg", "Data", "UsrX")
        for path, content in (("data.json", "{}"), ("Deep/data.json", "{}"), ("Empty/data.json", ""), ("localization/data.json", "{}"), ("filter.json", "{}")):
            write(folder / "Data/UsrX" / path, content)
        assert Workspace(folder).look().rows_of(node) == ([f"Data/UsrX/{path}" for path in (("data.json", "Deep/data.json") if os.name == "nt" else ("Deep/data.json", "data.json"))], [])
        shutil.rmtree(folder / "Data/UsrX/localization")
        for culture in ("de-DE", "uk-UA", "en-US"):
            write(folder / f"Data/UsrX/Localization/data.{culture}.json", "{}")
        assert Workspace(folder).look().rows_of(node)[1] == [f"Data/UsrX/Localization/data.{culture}.json" for culture in ("en-US", "de-DE", "uk-UA")]


def test_the_translation_that_wins_is_the_first_by_its_name_with_the_case():
    """After en-US. A list of the look is a set; the order is a rule of who reads it."""
    if os.name != "nt":
        return
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for name in ("data.de-DE", "DATA.fr-FR"):
            write(folder / f"Data/UsrX/Localization/{name}.json", "{}")
        assert Workspace(folder).look().rows_of(NodeId("UsrPkg", "Data", "UsrX"))[1] == ["Data/UsrX/Localization/DATA.fr-FR.json", "Data/UsrX/Localization/data.de-DE.json"]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
