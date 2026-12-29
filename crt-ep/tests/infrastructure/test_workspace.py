"""The packages on the disk: the snapshot of one, what its files say, and the scan of all descriptors with its cache."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from crt_ep.application.ports.files import Text
from crt_ep.domain.schema.identity import NodeId
from crt_ep.infrastructure.files import files, workspace
from crt_ep.infrastructure.files.files import UnreadableFile
from crt_ep.infrastructure.files.project import culture_of, installation_of, read_settings, usable_settings
from crt_ep.infrastructure.files.workspace import Workspace


def uid(number):
    return f"5d2a1c3e-0000-4000-8000-{number:012}"


def write(path, content=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())


def schema(package, name, number, parent=None, replacing=False, manager="EntitySchemaManager"):
    says = {"UId": uid(number), "Name": name, "ManagerName": manager, "ExtendParent": replacing}
    if parent:
        says["Parent"] = {"UId": uid(parent[0]), "Name": parent[1]}
    write(package / "Schemas" / name / "descriptor.json", json.dumps({"Descriptor": says}))


def package(folder, name="UsrPkg", **says):
    write(folder / name / "descriptor.json", json.dumps({"Descriptor": {"Name": name, **says}}))
    return folder / name


def scans(call):
    """(result, how many descriptors the call read)."""
    with patch.object(workspace, "read_text", side_effect=files.read_text) as read:
        return call(), read.call_count


def uids(path):
    return [s.uid for s in Workspace(path).identities()]


# ---------- which packages ----------

def test_the_packages_a_path_means():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "ws"
        for name in ("UsrB", "UsrA"):
            package(root / "packages", name)
        write(root / "packages/notes.txt")
        for path, packages in ((root, ("UsrA", "UsrB")), (root / "packages", ("UsrA", "UsrB")), (root / "packages/UsrB", ("UsrB",))):
            found = Workspace(path)
            assert (found.packages, found.folder, found.root, found.all_packages()) == (packages, root / "packages", root, {"UsrA", "UsrB"}), path
        flat = Workspace(package(Path(temp) / "flat"))
        assert (flat.folder, flat.root) == (Path(temp) / "flat", Path(temp) / "flat")
        for path in (root / "packages/UsrC", Path(temp) / "nowhere"):
            try:
                Workspace(path)
                raise AssertionError(path)
            except FileNotFoundError as error:
                assert "neither a package nor a folder with packages" in str(error)


# ---------- one package ----------

def test_the_snapshot_of_a_package():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for path in ("Schemas/UsrOrder/metadata.json", "Schemas/UsrOrder/descriptor.json", "Schemas/UsrOrder/Deep/x.js", "Schemas/UsrLost/metadata.json", "SqlScripts/UsrView/descriptor.json",
                     "SqlScripts/UsrView/UsrView.sql", "SqlScripts/UsrNoDescriptor/x.sql", "Resources/UsrOrder.Entity/resource.en-US.xml", "Resources/UsrOrder.X.Entity/resource.en-US.xml",
                     "Resources/UsrOther.Entity/resource.en-US.xml", "Data/UsrOrder/data.json", "Files/cs/UsrB.cs", "Files/cs/UsrA.cs", "Files/bin/UsrBuilt.cs", "Files/note.txt"):
            write(folder / path, "x" * len(path))
        (folder / "Data/UsrEmpty").mkdir()
        (folder / "Schemas/UsrEmpty/Deep").mkdir(parents=True)
        found = Workspace(folder).snapshot("UsrPkg")
        order = ["Schemas/UsrOrder/Deep/x.js", "Schemas/UsrOrder/descriptor.json", "Schemas/UsrOrder/metadata.json", "Resources/UsrOrder.Entity/resource.en-US.xml",
                 "Resources/UsrOrder.X.Entity/resource.en-US.xml"]
        assert {(node.collection, node.name): list(files) for node, files in found.items()} == {
            ("Schemas", "UsrLost"): ["Schemas/UsrLost/metadata.json"], ("Schemas", "UsrOrder"): order,
            ("SqlScripts", "UsrView"): sorted(["SqlScripts/UsrView/descriptor.json", "SqlScripts/UsrView/UsrView.sql"], key=lambda path: path.lower() if os.name == "nt" else path),
            ("Files", "Files/cs/UsrA.cs"): ["Files/cs/UsrA.cs"], ("Files", "Files/cs/UsrB.cs"): ["Files/cs/UsrB.cs"], ("Data", "UsrOrder"): ["Data/UsrOrder/data.json"]}
        assert [node.collection for node in found] == ["Schemas", "Schemas", "SqlScripts", "Files", "Files", "Data"] and {node.package for node in found} == {"UsrPkg"}
        size, time = found[NodeId("UsrPkg", "Files", "Files/cs/UsrA.cs")]["Files/cs/UsrA.cs"]
        assert (size, time) == (16, (folder / "Files/cs/UsrA.cs").stat().st_mtime_ns)


def test_who_a_resource_folder_belongs_to():
    """The snapshot and `resources` say the same: of the names that claim a folder the longest, of a schema and a script the schema."""
    order, script, longer, view = (NodeId("UsrPkg", *item) for item in (("Schemas", "UsrOrder"), ("SqlScripts", "UsrOrder"), ("SqlScripts", "UsrOrder.Entity"), ("SqlScripts", "UsrView")))
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for path in ("Schemas/UsrOrder/metadata.json", "SqlScripts/UsrOrder/descriptor.json", "SqlScripts/UsrOrder.Entity/descriptor.json", "SqlScripts/UsrView/descriptor.json", "SqlScripts/UsrOrder.X/x.sql",
                     *(f"Resources/{name}/resource.en-US.xml" for name in ("UsrOrder.Entity", "UsrOrder.X.Entity", "UsrOrder.Entity.Sql", "UsrView.Sql", "UsrOrders.Entity", "UsrOrder"))):
            write(folder / path)
        (folder / "Schemas/UsrView").mkdir()  # without a file it is no schema

        def owned():
            found = Workspace(folder)
            said = {node: [path.split("/")[1] for path in files if path.startswith("Resources/")] for node, files in found.snapshot("UsrPkg").items()}
            assert said == {node: [path.split("/")[1] for _, path in found.resources(node) or ()] for node in said}
            return said

        assert owned() == {order: ["UsrOrder.Entity", "UsrOrder.X.Entity"], script: [], longer: ["UsrOrder.Entity.Sql"], view: ["UsrView.Sql"]}
        assert Workspace(folder).resources(script) is None
        shutil.rmtree(folder / "SqlScripts/UsrOrder.Entity")
        assert owned() == {order: ["UsrOrder.Entity", "UsrOrder.Entity.Sql", "UsrOrder.X.Entity"], script: [], view: ["UsrView.Sql"]}
        shutil.rmtree(folder / "Schemas/UsrOrder")
        assert owned() == {script: ["UsrOrder.Entity", "UsrOrder.Entity.Sql", "UsrOrder.X.Entity"], view: ["UsrView.Sql"]}
        write(folder / "Schemas/UsrOrder/metadata.json")
        write(folder / "SqlScripts/UsrOrder.Entity/Descriptor.json")  # another name than the scan asks for, which Windows finds all the same: no item
        write(folder / "Resources/UsrOrder..Entity/resource.en-US.xml")  # `UsrOrder.` is no name in the listing, and `UsrOrder` for Windows
        assert owned() == {order: ["UsrOrder..Entity", "UsrOrder.Entity", "UsrOrder.Entity.Sql", "UsrOrder.X.Entity"], script: [], view: ["UsrView.Sql"]}


def test_the_text_of_a_file():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for raw, expected in ((b"\xef\xbb\xbfa\r\nb", Text("a\r\nb")), ("\u041f".encode("cp1251"), Text("\u041f", cp1251=True)), (b"a\0b", Text("a\0b", binary=True)), (b"a" * 8000 + b"\0", Text("a" * 8000 + "\0")),
                              ("a".encode("utf-16"), Text(refused="UTF-16; the platform reads UTF-8", where="x.cs", binary=True)), (b"ab\x98", None)):
            write(folder / "x.cs", raw)
            found = Workspace(folder).text("UsrPkg", "x.cs")
            assert found == expected or expected is None and found.where == "x.cs:2" and found.refused.startswith("UnicodeDecodeError: 'charmap'") and not found.text, found
        try:
            Workspace(folder).text("UsrPkg", "gone.cs")
            raise AssertionError("a file that is gone")
        except FileNotFoundError:
            pass


def test_what_the_descriptor_of_a_package_says():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp), PackageVersion="1.2")
        assert (Workspace(folder).package("UsrPkg").name, Workspace(folder).package("UsrPkg").version) == ("UsrPkg", "1.2")
        write(folder / "descriptor.json", '{"Descriptor": {}}')
        assert Workspace(folder).package("UsrPkg").name == "UsrPkg"  # that of the folder


def test_the_resources():
    with tempfile.TemporaryDirectory() as temp:
        folder, strings = package(Path(temp)), "<Resources>{}</Resources>"
        for path, keys in (("UsrA.Entity/resource.en-US.xml", 2), ("UsrB.Entity/resource.en-US.xml", 1), ("UsrA.Entity/resource.uk-UA.xml", 0), ("UsrA.X/resource.de-DE.xml", 1)):
            write(folder / "Resources" / path, strings.format('<Item Name="k" Value="v" />' * keys))
        write(folder / "Resources/UsrA.Entity/resource.fr-FR.xml", "x".encode("utf-16"))  # it is not counted
        (folder / "Resources/UsrC.Entity").mkdir()
        for number, name in enumerate(("UsrA", "UsrC", "UsrD")):
            schema(folder, name, number)
        found = Workspace(folder)
        assert found.cultures("UsrPkg") == {"en-US": 3, "uk-UA": 0, "de-DE": 1}
        assert found.resources(NodeId("UsrPkg", "Schemas", "UsrA")) == [(culture, f"Resources/{path}/resource.{culture}.xml") for path, culture in (
            ("UsrA.Entity", "en-US"), ("UsrA.Entity", "fr-FR"), ("UsrA.Entity", "uk-UA"), ("UsrA.X", "de-DE"))]
        assert found.resources(NodeId("UsrPkg", "Schemas", "UsrC")) == [] and found.resources(NodeId("UsrPkg", "Schemas", "UsrD")) is None  # an empty folder is not none
        assert Workspace(package(Path(temp), "UsrBare")).cultures("UsrBare") == {}


def test_the_files_of_a_binding():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for path, content in (("data.json", "{}"), ("Deep/data.json", "{}"), ("Empty/data.json", ""), ("localization/data.json", "{}"), ("filter.json", "{}")):
            write(folder / "Data/UsrX" / path, content)
        assert Workspace(folder).rows_of(NodeId("UsrPkg", "Data", "UsrX")) == ([f"Data/UsrX/{path}" for path in (("data.json", "Deep/data.json") if os.name == "nt" else ("Deep/data.json", "data.json"))], [])
        shutil.rmtree(folder / "Data/UsrX/localization")
        for culture in ("de-DE", "uk-UA", "en-US"):
            write(folder / f"Data/UsrX/Localization/data.{culture}.json", "{}")
        assert Workspace(folder).rows_of(NodeId("UsrPkg", "Data", "UsrX"))[1] == [f"Data/UsrX/Localization/data.{culture}.json" for culture in ("en-US", "de-DE", "uk-UA")]


def test_a_folder_that_lost_its_descriptor():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        schema(folder, "UsrOrder", 1)
        write(folder / "Schemas/UsrLost/metadata.json")
        (folder / "Schemas/UsrEmpty/Deep").mkdir(parents=True)
        found = Workspace(folder)
        assert [found.without_descriptor(name) for name in ("UsrOrder", "UsrEmpty", "UsrGone")] == [[]] * 3 and found.without_descriptor("UsrLost") == [str(folder / "Schemas/UsrLost")]


# ---------- all packages ----------

def test_a_scan_is_used_again_until_a_folder_changes_or_it_is_dropped():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        schema(folder, "UsrOrder", 1)
        first, read = scans(lambda: Workspace(folder).identities())
        assert read == 1 and [s.name for s in first] == ["UsrOrder"]
        again, read = scans(lambda: Workspace(folder).identities())
        assert read == 0 and again == first and again is not first
        schema(folder, "UsrShipment", 2)
        os.utime(folder / "Schemas", ns=(7, 7))  # the clock of the folder may stand still between two writes
        assert len(uids(folder)) == 2
        descriptor = folder / "Schemas/UsrOrder/descriptor.json"
        descriptor.write_text(descriptor.read_text().replace(uid(1), uid(3)))  # no folder time moves
        assert uid(1) in uids(folder)
        Workspace(folder).forget()
        assert uids(folder) == [uid(3), uid(2)]
        Workspace(folder).forget()


def test_two_copies_with_the_same_times_are_told_apart():
    """A copied packages folder keeps every folder time (fixed 2026-12-25): each answers from its own files, in any order."""
    with tempfile.TemporaryDirectory() as temp:
        first, second = Path(temp) / "a/packages", Path(temp) / "b/packages"
        schema(package(first), "UsrOrder", 1)
        shutil.copytree(first, second)
        descriptor = second / "UsrPkg/Schemas/UsrOrder/descriptor.json"
        descriptor.write_text(descriptor.read_text().replace(uid(1), uid(2)))
        for folder in [first, *(path for path in first.rglob("*") if path.is_dir())]:
            os.utime(second / folder.relative_to(first), ns=(folder.stat().st_atime_ns, folder.stat().st_mtime_ns))
        assert workspace._fingerprint(first) == workspace._fingerprint(second)
        for root, number in ((first, 1), (second, 2), (first, 1)):
            assert uids(root) == [uid(number)], root
        assert scans(lambda: Workspace(first / ".." / "packages" / "UsrPkg").identities())[1] == 0  # one folder, two spellings
        Workspace(first).forget()
        Workspace(second).forget()


def test_a_descriptor_that_cannot_be_read_is_left_out():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for number, raw in enumerate((b"{", b"\x98", "{}".encode("utf-16"), b"{}")):
            write(folder / f"Schemas/Usr{number}/descriptor.json", raw)
        schema(folder, "UsrGood", 9)
        assert [s.name for s in Workspace(folder).identities()] == ["UsrGood"]


def test_the_scripts_and_the_code_of_all_packages():
    """Also of a folder that is no package: its names are in the way as well."""
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        for path in ("UsrPkg/SqlScripts/UsrView/descriptor.json", "UsrPkg/SqlScripts/UsrLost/x.sql", "UsrOther/SqlScripts/UsrFar/descriptor.json", "UsrOther/Files/x.cs", "UsrPkg/Files/cs/y.cs"):
            write(Path(temp) / path)
        found = Workspace(folder)
        assert found.scripts() == ["UsrFar", "UsrView"] and list(found.code()) == [("UsrOther", "Files/x.cs"), ("UsrPkg", "Files/cs/y.cs")]


# ---------- the settings ----------

def test_the_settings_of_a_project():
    """One reader. A missing or broken file means none, unless the caller named it."""
    with tempfile.TemporaryDirectory() as temp:
        root, file = Path(temp), Path(temp) / "project.json"
        assert usable_settings(root) == {} and installation_of({}, root) is None and culture_of({}) is None
        for raw in (b"{", b"[]", b"\x98", '{"culture": "uk-UA"}'.encode("utf-16")):
            file.write_bytes(raw)
            assert usable_settings(root) == {}, raw
            try:
                read_settings(file)
                raise AssertionError(raw)
            except UnreadableFile as error:
                assert error.path == file
        file.write_bytes('{"culture": "uk-UA", "note": "\u041f\u0440\u0438"}'.encode("cp1251"))  # on purpose: it counted as broken before
        assert usable_settings(root) == read_settings(file) == {"culture": "uk-UA", "note": "\u041f\u0440\u0438"} and culture_of(usable_settings(root)) == "uk-UA"
        assert culture_of({"culture": 7}) is None and culture_of({"culture": ""}) is None
        absolute = str(root.resolve() / "far")
        for paths, expected in (({"platform": "install"}, root / "install"), ({"platform": absolute}, Path(absolute)), ({"platform": 7}, None), ("install", None), ({}, None)):
            assert installation_of({"paths": paths}, root) == expected, paths
        file.unlink()
        try:
            read_settings(file)
            raise AssertionError("a project that is not there")
        except FileNotFoundError:
            pass


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
