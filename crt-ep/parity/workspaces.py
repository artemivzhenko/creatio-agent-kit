"""Workspaces to index, made of the fixtures of the toolkits, for the parity cases and the tests of the index."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from run import TREES

TOOLS = TREES["current"]
FIXTURE_PACKAGES = 18
BROKEN_AT = 1_800_000_000  # the time of every file that is written here: two copies are compared with their times


def fixture_workspace(target: Path, *only: str) -> Path:
    """Every package among the fixtures, one folder each; the kinds use one package name many times. `only`: these folders, for what needs no more."""
    packages = [path.parent for path in sorted(TOOLS.glob("*/tests/fixtures/*/descriptor.json"))]
    assert len(packages) >= FIXTURE_PACKAGES, f"{len(packages)} fixture packages, expected at least {FIXTURE_PACKAGES}"
    folders = {f"{package.parents[2].name}_{package.name}": package for package in packages}
    for name in only or folders:
        shutil.copytree(folders[name], target / "packages" / name, ignore=shutil.ignore_patterns(".creatio-index"))
    return target


def break_files(workspace: Path) -> list[str]:
    """Damage one file in each way an index meets; the paths from the folder of packages."""
    packages, broken = workspace / "packages", []

    def damage(pattern: str, change, number: int = 0) -> None:
        path = sorted(packages.glob(pattern))[number]
        content = change(path.read_bytes())
        if content is None:
            path.unlink()
        else:
            path.write_bytes(content)
            os.utime(path, (BROKEN_AT, BROKEN_AT))
        broken.append(path.relative_to(packages).as_posix())

    damage("objects_UsrPkg/Schemas/*/descriptor.json", lambda raw: None)
    damage("process_UsrPkg/Schemas/*/metadata.json", lambda raw: None)
    damage("process_UsrPkg/Schemas/*/metadata.json", lambda raw: raw[:400])
    damage("rules_UsrPkg/Schemas/*/metadata.json", lambda raw: b"\x98\xff" + raw)  # neither UTF-8 nor cp1251
    damage("dcm_UsrPkg/Schemas/*/descriptor.json", lambda raw: raw.replace(b"ManagerName", b"NoName"))
    damage("describe_UsrPkg/Files/cs/*.cs", lambda raw: raw + "// \u041f\u0440\u0438\u0432\u0435\u0442".encode("cp1251"))
    damage("describe_UsrPkg/Files/cs/*.cs", lambda raw: b"\x98\xff" + raw, 1)
    damage("pages_UsrPkg/Schemas/*/*.js", lambda raw: None)
    damage("pages_UsrDetailProbe/Resources/*/resource.en-US.xml", lambda raw: b"\x98\xff" + raw)
    damage("data_UsrPkg/Data/*/data.json", lambda raw: b"  ")
    damage("data_UsrPkg/Data/*/data.json", lambda raw: b'{"PackageData": [1,}', 1)
    damage("data_UsrPkg/Data/*/descriptor.json", lambda raw: None, 2)
    return broken


def shapes_workspace(target: Path) -> Path:
    """What lies on a real disk and in no fixture: loose files whose order hangs on their case, a folder that is no package, empty folders, build output, the
    folder names of a package in another case, names of files in another case, a folder with the name of the store's, translations whose order decides."""
    fixture_workspace(target, "pages_UsrDetailProbe", "rules_UsrPkg", "pages_UsrPkg", "objects_UsrPkg")
    packages, shapes, cased = target / "packages", target / "packages/UsrShapes", target / "packages/UsrCased"

    def put(path: Path, content: object = "x") -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        os.utime(path, (BROKEN_AT, BROKEN_AT))

    def item(number: int, name: str, **says) -> dict:
        return {"Descriptor": {"UId": f"5d2a1c3e-0000-4000-8000-{number:012}", "Name": name, **says}}

    def an_object(folder: Path, number: int, name: str, **says) -> None:
        put(folder / "descriptor.json", item(number, name, ManagerName="EntitySchemaManager", **says))
        put(folder / "metadata.json", {"MetaData": {"Schema": {"D2": [{"UId": f"5d2a1c3e-0000-4000-8000-{number + 100:012}", "A2": f"{name}Code", "S2": "8b3f29bb-ea14-4ce5-a5c5-293a929b6ba2"}]}}})

    def strings(folder: Path, culture: str, prefix: str = "resource") -> None:
        put(folder / f"{prefix}.{culture}.xml", '<Resources><Group Type="String"><Items><Item Name="Caption" Value="x" /></Items></Group></Resources>')

    for name in ("apple.zip", "Zebra.txt", "notes.gz", "UsrNoPackage/readme.txt", "UsrNoPackage/deep/er/x.bin"):
        put(packages / name)
    put(shapes / "descriptor.json", item(1, "UsrShapes", PackageVersion="1.0", DependsOn=[]))
    put(shapes / "Files/cs/UsrMade.cs", "namespace Usr { public class UsrMade { UsrBuilt b; UsrOrder o; } }")
    for name in ("Files/cs/bin/Debug/UsrBuilt.cs", "Files/obj/UsrBuilt.cs", "Files/cs/OBJ/UsrMore.cs"):
        put(shapes / name, "public class UsrBuilt { }")
    put(shapes / "Schemas/UsrLost/metadata.json", "{}")  # no descriptor: its reader looks through all C# files
    an_object(shapes / "Schemas/usrorder", 2, "UsrOrder")  # spelled otherwise than the schema, and its resources too
    strings(shapes / "Resources/usrorder.Entity", "en-US")
    strings(shapes / "Resources/usrorder.Entity", "de-DE", "RESOURCE")
    an_object(shapes / "Schemas/UsrChild", 3, "UsrChild", Parent=item(2, "UsrOrder")["Descriptor"])
    an_object(shapes / "Schemas/UsrBare", 4, "UsrBare")
    an_object(shapes / "Schemas/.creatio-index", 5, "UsrInside")  # the name of the store's folder, and not where the store lies
    put(shapes / "Data/UsrRows/descriptor.json", item(6, "UsrRows", Schema={"Name": "UsrInside"}, Columns=[{"ColumnName": "Id", "IsKey": True}, {"ColumnName": "Name"}]))
    put(shapes / "Data/UsrRows/data.json", {"PackageData": [{"Row": [{"ColumnName": "Id", "Value": "1"}]}]})
    for name, value in (("DATA.fr-FR", "One"), ("data.de-DE", "Two")):  # the first one gives the name
        put(shapes / f"Data/UsrRows/Localization/{name}.json", {"PackageData": [{"Row": [{"ColumnName": "Id", "Value": "1"}, {"ColumnName": "Name", "Value": value}]}]})
    for name in ("ALPHA.JS", "beta.js"):  # beside the script of a page a rule reads
        put(packages / "rules_UsrPkg/Schemas/UsrTests_FormPage" / name, "// x")
    for folder in (packages / "UsrEmpty", shapes / "Schemas/UsrEmptyOne/Deep", shapes / "Resources/UsrBare.Entity", shapes / "Resources/UsrBare.Unknown", shapes / "Data/UsrNoRows"):
        folder.mkdir(parents=True)
    put(cased / "descriptor.json", item(10, "UsrCased", PackageVersion="1.0", DependsOn=[]))
    an_object(cased / "schemas/UsrShipment", 11, "UsrShipment")
    strings(cased / "resources/UsrShipment.Entity", "en-US")
    put(cased / "files/cs/UsrShipping.cs", "namespace Usr { public class UsrShipping { UsrShipment s; } }")
    put(cased / "data/UsrStates/descriptor.json", item(12, "UsrStates", Schema={"Name": "UsrShipment"}, Columns=[{"ColumnName": "Name"}]))
    put(cased / "data/UsrStates/data.json", {"PackageData": [{"Row": [{"ColumnName": "Name", "Value": "New"}]}]})
    return target


NAMELESS = {"UsrNoUId": {"Name": "UsrNoUId", "ManagerName": "EntitySchemaManager"}, "UsrNoName": {"UId": "5d2a1c3e-0000-4000-8000-000000000020", "ManagerName": "EntitySchemaManager"},
            "UsrNull": {"UId": None, "Name": "UsrNull", "ManagerName": "EntitySchemaManager"}, "UsrNothing": {}}


def add_nameless(workspace: Path, *names: str) -> list[str]:
    """Schemas whose descriptor says no UId or no name; the paths of their folders from the folder of packages."""
    for name in names or NAMELESS:
        folder = workspace / "packages/UsrShapes/Schemas" / name
        folder.mkdir(parents=True)
        for file, content in (("descriptor.json", {"Descriptor": NAMELESS[name]}), ("metadata.json", {"MetaData": {"Schema": {"D2": []}}})):
            (folder / file).write_text(json.dumps(content), encoding="utf-8")
            os.utime(folder / file, (BROKEN_AT, BROKEN_AT))
    return [f"UsrShapes/Schemas/{name}" for name in names or NAMELESS]
