import json
import shutil
import tempfile
from pathlib import Path

from crt_ep.infrastructure.files.sqlscript import SqlScript

TOOLS = Path(__file__).resolve().parents[3] / "creatio-knowledge-base" / "no-code" / "tools"
FIXTURES = TOOLS / "sqlscripts" / "tests" / "fixtures"


def read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def copy() -> Path:
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(FIXTURES, tmp, dirs_exist_ok=True)
    return tmp


def test_round_trip_and_redump_are_byte_identical():
    scripts = SqlScript.all(FIXTURES / "UsrPkg") + SqlScript.all(FIXTURES / "ProcessLibrary")
    assert len(scripts) == 5
    for s in scripts:
        files = s.files()
        for path, (text, bom) in files.items():
            assert read(path) == ("﻿" if bom else "") + text, path
        original = s.descriptor.text
        engine = s.descriptor.data["DBEngineType"]
        s.set_engine("oracle")
        s.descriptor.set("DBEngineType", engine)
        assert s.descriptor.text == original  # a re-dump keeps the "\/Date(ms)\/" literal and the layout
        assert s.errors() == [], (s.name, s.validate())


def test_read_settings_and_dependencies():
    view = SqlScript(FIXTURES / "UsrPkg", "UsrAShipmentViewPostgreSql")
    assert view.engine == "postgresql" and view.install_type == "after-package"
    assert [d["Name"] for d in view.depends_on] == ["UsrFnShipmentLabelPostgreSql"]
    platform = SqlScript(FIXTURES / "ProcessLibrary", "VwProcessLibPostgreSql")
    assert len(platform.depends_on) == 3 and all(set(d) == {"UId", "Name"} for d in platform.depends_on)
    assert "runs after: VwSysSchemaInWorkspacePostgreSql" in platform.describe()
    assert SqlScript(FIXTURES / "UsrPkg", "UsrSqlRunLogMSSql").engine == "mssql"


def test_create_and_change():
    tmp = copy()
    try:
        pkg = tmp / "UsrPkg"
        s = SqlScript.create(pkg, "UsrDemoPostgreSql", "select 1;\nselect 2;\n", "postgresql", "after-data")
        desc = read(s.descriptor.path)
        assert desc.startswith("﻿{\r\n  \"SqlScript\": {") and '"ModifiedOnUtc": "\\/Date(' in desc
        assert list(json.loads(desc.lstrip("﻿"))["SqlScript"]) == ["UId", "Name", "DBEngineType", "InstallType", "ModifiedOnUtc",
                                                                       "BackwardCompatibilityConfirmed", "DependsOn"]
        assert read(s.body_path) == "select 1;\r\nselect 2;\r\n"  # no BOM, CRLF as the platform exports
        dep = s.add_dependency("UsrFnShipmentLabelPostgreSql")
        assert dep["UId"] == SqlScript(pkg, "UsrFnShipmentLabelPostgreSql").uid
        s.add_dependency("VwSysSchemaInWorkspacePostgreSql", uid="CF234830-1CFB-4D0E-9278-E8578253F3A7")
        s.save()
        s = SqlScript(pkg, "UsrDemoPostgreSql")
        assert s.install_type == "after-data" and [d["Name"] for d in s.depends_on] == ["UsrFnShipmentLabelPostgreSql", "VwSysSchemaInWorkspacePostgreSql"]
        s.remove_dependency("VwSysSchemaInWorkspacePostgreSql")
        s.set_install_type("before-package")
        assert '-    "InstallType": 2,' in s.diff() and '+    "InstallType": 0,' in s.diff()
        try:
            s.add_dependency("NoSuchScript")
            raise AssertionError("an unknown script needs its UId")
        except KeyError:
            pass
        s.set_body("select 1\nGO\n")
        s.set_engine("postgresql")
        assert any("'GO'" in p for p in s.validate())
        s.set_engine("mssql")
        assert any("ends with 'PostgreSql'" in p for p in s.validate())
        s.descriptor.set("DependsOn", s.depends_on + [{"UId": s.uid, "Name": s.name}])
        assert "the script depends on itself" in s.errors()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_a_dependency_added_twice_is_one_entry():
    script = SqlScript(FIXTURES / "UsrPkg", "UsrSqlRunLogMSSql")
    script.descriptor.set("DependsOn", [])
    first, second = "5d2a1c3e-0000-4000-8000-000000000001", "5d2a1c3e-0000-4000-8000-000000000002"
    for name, uid in (("UsrA", first), ("UsrB", first), ("UsrA", second)):
        script.add_dependency(name, uid)
    assert script.depends_on == [{"UId": first, "Name": "UsrB"}, {"UId": second, "Name": "UsrA"}]  # the last one given wins, and goes last


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
