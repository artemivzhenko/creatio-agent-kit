"""The packages on the disk: which ones a path means, what their files say, and the schemas of a look."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from crt_ep.application.ports.files import Text
from crt_ep.infrastructure.files import workspace
from crt_ep.infrastructure.files.project import culture_of, installation_of, prefixes_of, read_settings, usable_settings
from crt_ep.infrastructure.files.workspace import Workspace
from crt_ep.shared.errors import UnreadableFile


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


def uids(path):
    found = Workspace(path)
    return [schema.uid for schema in found.schemas(found.look())[0].values()]


# ---------- which packages ----------

def test_the_packages_a_path_means():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "ws"
        for name in ("UsrB", "UsrA"):
            package(root / "packages", name)
        write(root / "packages/notes.txt")
        for path, packages in ((root, ("UsrA", "UsrB")), (root / "packages", ("UsrA", "UsrB")), (root / "packages/UsrB", ("UsrB",))):
            found = Workspace(path)
            assert (found.packages, found.is_one, found.folder, found.root, found.all_packages()) == (packages, len(packages) == 1, root / "packages", root, {"UsrA", "UsrB"}), path
        flat = Workspace(package(Path(temp) / "flat"))
        assert (flat.folder, flat.root, flat.is_one) == (Path(temp) / "flat", Path(temp) / "flat", True) and not Workspace(Path(temp) / "flat").is_one  # the folder with that one package in it
        for path in (root / "packages/UsrC", Path(temp) / "nowhere"):
            try:
                Workspace(path)
                raise AssertionError(path)
            except FileNotFoundError as error:
                assert "neither a package nor a folder with packages" in str(error)


def test_the_folder_of_packages_in_another_case():
    """It is the same workspace, with the same bases and the same store."""
    if os.name != "nt":
        return
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "ws"
        package(root / "packages", "UsrA")
        write(root / ".creatio-bases/UsrA/UsrOrder.json", "{}")
        for path in (root / "PACKAGES", root / "PACKAGES/UsrA", root / "Packages/UsrA"):
            found = Workspace(path)
            assert (str(found.folder), found.root) == (str(root / "packages"), root) and found.look().stamp(".creatio-bases/UsrA/UsrOrder.json") and found.look().digest == Workspace(root).look().digest, path


# ---------- one package ----------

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
        write(folder / "descriptor.json", '{"Descriptor": {"PackageVersion": 8}}')
        try:
            Workspace(folder).package("UsrPkg")
            raise AssertionError("no text")
        except ValueError as error:
            assert str(error) == "UsrPkg/descriptor.json: ValueError: a name, a version or a dependency is no text"


def test_a_package_that_may_not_be_asked_about_is_one():
    """Not found is the only no; a folder of the name is no descriptor. What lies deeper is no package of this folder."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "ws/packages"
        for path in (package(root), package(root, "UsrClosed"), package(root / "packages", "UsrDeep")):
            assert path.is_dir()
        (root / "UsrNone").mkdir()
        (root / "UsrFolder/descriptor.json").mkdir(parents=True)
        real = os.stat

        def stat(path, *given, **more):
            if str(path).endswith(os.path.join("UsrClosed", "descriptor.json")):
                raise PermissionError("closed")
            return real(path, *given, **more)

        with patch.object(os, "stat", stat):
            found = Workspace(root.parent)
            assert found.packages == ("UsrClosed", "UsrPkg") and found.all_packages() == set(found.packages)
            try:
                Workspace(root / "UsrClosed")  # named by the caller: then it has to be known
                raise AssertionError("guessed")
            except PermissionError:
                pass


def test_a_folder_that_lost_its_descriptor():
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        schema(folder, "UsrOrder", 1)
        write(folder / "Schemas/UsrLost/metadata.json")
        (folder / "Schemas/UsrEmpty/Deep").mkdir(parents=True)
        found = Workspace(folder)
        assert [found.without_descriptor(name) for name in ("UsrOrder", "UsrEmpty", "UsrGone")] == [[]] * 3 and found.without_descriptor("UsrLost") == [str(folder / "Schemas/UsrLost")]


# ---------- all packages ----------

def test_the_schemas_of_a_look():
    """By their place in the order of the paths, also those of a folder that is no package. One that came after the look is not there, one that went is left out."""
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        schema(folder, "UsrOrder", 1)
        schema(folder, "usrLate", 3)
        schema(folder, "usrAlpha", 2)
        schema(Path(temp) / "UsrOther", "UsrFar", 4)
        found = Workspace(folder)
        look = found.look()
        schema(folder, "UsrNew", 5)
        shutil.rmtree(folder / "Schemas/usrLate")
        order = ["UsrOther/Schemas/UsrFar", *(path.relative_to(temp).as_posix() for path in sorted((folder / "Schemas/UsrOrder", folder / "Schemas/usrAlpha")))]
        assert list(found.schemas(look)[0]) == order and {schema.uid for schema in found.schemas(look)[0].values()} == {uid(4), uid(1), uid(2)}
        assert found.schemas(look)[1] == {"UsrPkg/Schemas/usrLate/descriptor.json"}  # it did not open, and has to be tried again
        with patch.object(workspace, "read_text", side_effect=PermissionError("closed")):
            assert found.schemas(look) == ({}, {f"{place}/descriptor.json" for place in (*order, "UsrPkg/Schemas/usrLate")}, frozenset())
        descriptor = folder / "Schemas/UsrOrder/descriptor.json"
        descriptor.write_text(descriptor.read_text().replace(uid(1), uid(7)))
        assert {*uids(folder)} == {uid(2), uid(4), uid(5), uid(7)}  # nothing is remembered between two


def test_of_two_schemas_the_first_is_that_of_the_first_path():
    """As this system sorts paths, which is not how it compares them: capital and final sigma are one letter for the one rule and two for the other."""
    with tempfile.TemporaryDirectory() as temp:
        names = ("UsrOrder\u03a3\u03a3", "UsrOrder\u03c3\u03c2A", "usrB", "UsrA", "UsrC")
        folder = package(Path(temp))
        for number, name in enumerate(names):
            schema(folder, name, number)
            schema(package(Path(temp), name), "UsrOrder", 10 + number)
        found = Workspace(folder)
        assert list(found.schemas(found.look())[0]) == [path.parent.relative_to(temp).as_posix() for path in sorted(Path(temp).glob("*/Schemas/*/descriptor.json"))]


def test_a_descriptor_that_says_nobody_is_left_out():
    """The rule for everyone who looks a schema up."""
    with tempfile.TemporaryDirectory() as temp:
        folder = package(Path(temp))
        says = {"UId": uid(1), "Name": "UsrOrder"}
        for number, raw in enumerate((b"{", b"\x98", "{}".encode("utf-16"), b"{}", b"[]", b'{"Descriptor": []}', *(json.dumps({"Descriptor": bad}).encode() for bad in (
                {}, {"UId": uid(1)}, {"Name": "UsrOrder"}, says | {"UId": None}, says | {"UId": ""}, says | {"Name": 7}, says | {"Parent": "x"})))):
            write(folder / f"Schemas/Usr{number}/descriptor.json", raw)
        write(folder / "Schemas/UsrDeep/descriptor.json", '{"Descriptor": ' + "[" * 200_000 + "]" * 200_000 + "}")
        schema(folder, "UsrGood", 9)
        write(folder / "Schemas/UsrLayer/descriptor.json", json.dumps({"Descriptor": says | {"ExtendParent": True, "Parent": {"UId": None, "Name": 7}}}))  # a parent that says nothing is none
        found = Workspace(folder)
        assert {place: (schema.name, schema.parent) for place, schema in found.schemas(found.look())[0].items()} == {"UsrPkg/Schemas/UsrGood": ("UsrGood", None), "UsrPkg/Schemas/UsrLayer": ("UsrOrder", None)}
        write(folder / "Schemas/UsrBare/Deep/x.js")
        (folder / "Schemas/UsrEmpty/Deep").mkdir(parents=True)
        write(folder / "Schemas/note.txt")
        _, unread, nobody = found.schemas(found.look())  # a folder without a file is none, and a file beside them as well
        assert not unread and nobody == {f"UsrPkg/Schemas/{path.name}/descriptor.json" for path in (folder / "Schemas").iterdir() if path.is_dir() and path.name not in ("UsrGood", "UsrLayer", "UsrEmpty")}


# ---------- the settings ----------

def test_the_settings_of_a_project():
    """One reader. A missing or broken file means none, unless the caller named it."""
    with tempfile.TemporaryDirectory() as temp:
        root, file = Path(temp), Path(temp) / "project.json"
        assert usable_settings(root) == {} and installation_of({}, root) is None and culture_of({}) is None
        assert culture_of({"culture": "uk-UA"}) == "uk-UA" and culture_of({"culture": "\ud800"}) is None  # half of a surrogate pair is no text, and no store takes it
        assert prefixes_of({"prefixes": ["Usr", "Abc"]}) == {"Usr", "Abc"} and not any(prefixes_of(said) for said in ({}, {"prefixes": "Usr"}, {"prefixes": ["Usr", 7]}, {"prefixes": ["Usr", "\ud800"]}, {"prefixes": ["Usr", ""]}))
        for raw in (b"{", b"[]", b'{"culture":' + b"[" * 20_000 + b"]" * 20_000 + b"}", b"\x98", '{"culture": "uk-UA"}'.encode("utf-16")):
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
