import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from crt_ep.domain.schema.rules import Problem, errors
from crt_ep.domain.sqlscript import model
from crt_ep.domain.sqlscript.rules import check
from crt_ep.infrastructure.files.files import read_text
from crt_ep.infrastructure.files.sqlscript.reader import read_script, read_scripts, script_uids, stored_script
from crt_ep.interfaces.text.sqlscript import describe

FIXTURES = Path(__file__).resolve().parents[3] / "creatio-knowledge-base" / "no-code" / "tools" / "sqlscripts" / "tests" / "fixtures"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
UID = "5d2a1c3e-0000-4000-8000-000000000001"


def test_unchanged_and_changed_back_nothing_is_written():
    scripts = read_scripts(FIXTURES / "UsrPkg") + read_scripts(FIXTURES / "ProcessLibrary")
    assert len(scripts) == 5
    for stored in scripts:
        assert len(stored.sources) == 2 and stored.changes(NOW) == {} and errors(check(stored.model)) == [], stored.model.name
        engine = stored.model.engine
        model.set_engine(stored.model, "oracle")
        assert '+    "DBEngineType": 1,' in stored.diff(NOW)
        model.set_engine(stored.model, engine)
        assert stored.changes(NOW) == {}


def test_read_settings_and_dependencies():
    view = read_script(FIXTURES / "UsrPkg", "UsrAShipmentViewPostgreSql").model
    assert view.engine == "postgresql" and view.install_type == "after-package"
    assert [needed.name for needed in view.depends_on] == ["UsrFnShipmentLabelPostgreSql"]
    platform = read_script(FIXTURES / "ProcessLibrary", "VwProcessLibPostgreSql").model
    assert len(platform.depends_on) == 3 and all(needed.uid and needed.name for needed in platform.depends_on)
    assert "runs after: VwSysSchemaInWorkspacePostgreSql" in describe(platform, check(platform))
    assert read_script(FIXTURES / "UsrPkg", "UsrSqlRunLogMSSql").model.engine == "mssql"
    try:
        read_script(FIXTURES / "UsrPkg", "UsrGone")
    except FileNotFoundError as error:
        assert "no SQL script UsrGone" in str(error)
    else:
        raise AssertionError("read what is not there")


def test_create_and_change():
    with tempfile.TemporaryDirectory() as temp:
        shutil.copytree(FIXTURES, temp, dirs_exist_ok=True)
        package = Path(temp) / "UsrPkg"
        made = model.new_script("UsrDemoPostgreSql", UID, "select 1;\nselect 2;\n", "postgresql", "after-data")
        descriptor, body = stored_script(package, made).save(NOW)
        descriptor, body = package / descriptor, package / body
        written = read_text(descriptor)
        assert written.bom and written.text.startswith('{\r\n  "SqlScript": {') and f'"ModifiedOnUtc": "\\/Date({int(NOW.timestamp()) * 1000})\\/"' in written.text
        assert list(json.loads(written.text)["SqlScript"]) == ["UId", "Name", "DBEngineType", "InstallType", "ModifiedOnUtc", "BackwardCompatibilityConfirmed", "DependsOn"]
        assert body.read_bytes() == b"select 1;\r\nselect 2;\r\n"  # no BOM, CRLF as the platform exports
        try:
            stored_script(package, made).save(NOW)
        except FileExistsError:
            pass
        else:
            raise AssertionError("created over an existing script")

        label = "UsrFnShipmentLabelPostgreSql"
        assert script_uids(package.parent, label) == [read_script(package, label).model.uid] and script_uids(package.parent, "NoSuchScript") == []
        stored = read_script(package, "UsrDemoPostgreSql")
        uid, = script_uids(package.parent, label)
        model.add_dependency(stored.model, label, uid)
        stored.save(NOW)
        stored = read_script(package, "UsrDemoPostgreSql")
        assert stored.model.install_type == "after-data" and [needed.name for needed in stored.model.depends_on] == [label]
        model.set_install_type(stored.model, "before-package")
        model.set_body(stored.model, "select 1\nGO\n")
        assert '-    "InstallType": 2,' in stored.diff(NOW) and '+    "InstallType": 0,' in stored.diff(NOW)
        assert [Path(path).name for path in stored.save(NOW)] == ["descriptor.json", "UsrDemoPostgreSql.sql"]
        assert (package / "SqlScripts/UsrDemoPostgreSql/UsrDemoPostgreSql.sql").read_bytes() == b"select 1\r\nGO\r\n"


def test_a_script_without_its_sql_file():
    with tempfile.TemporaryDirectory() as folder:
        made = model.new_script("UsrDemo", UID, "")
        _, body = stored_script(folder, made).save(NOW)
        body = Path(folder) / body
        assert body.read_bytes() == b""  # a new script gets both files, as today
        body.unlink()
        stored = read_script(folder, "UsrDemo")
        assert stored.changes(NOW) == {} and stored.save(NOW) == [] and not body.exists()
        assert check(stored.model) == [Problem("the script is empty")]
        model.set_engine(stored.model, "mssql")
        assert [Path(path).name for path in stored.save(NOW)] == ["descriptor.json"] and not body.exists()
        model.set_body(stored.model, "select 1;")
        assert body.relative_to(folder).as_posix() in stored.save(NOW) and body.read_bytes() == b"select 1;"
        model.set_body(stored.model, "")
        assert body.relative_to(folder).as_posix() in stored.save(NOW) and body.read_bytes() == b""


def test_the_same_script_from_memory_and_from_a_folder():
    with tempfile.TemporaryDirectory() as folder:
        made = model.new_script("UsrDemoMSSql", UID, "select 1\nGO\n")
        model.add_dependency(made, "UsrA", UID)
        stored_script(folder, made).save(NOW)
        read = read_script(folder, "UsrDemoMSSql").model
        assert read == made and check(read) == check(made) == [Problem("the name ends with 'MSSql' but DBEngineType is postgresql", advisory=True),
                                                               Problem("'GO' is an MSSQL batch separator; PostgreSQL rejects it", advisory=True)]
        assert describe(read, check(read)) == describe(made, check(made)) == (
            f"UsrDemoMSSql: postgresql, after-package, backward compatible=False, 2 line(s), uid={UID}\n  runs after: UsrA\n  problems:\n"
            "    - warning: the name ends with 'MSSql' but DBEngineType is postgresql\n    - warning: 'GO' is an MSSQL batch separator; PostgreSQL rejects it")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
