"""Exercise the section CLI against a sanitized reference export."""

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_data_tools import HERE, main, workspace, write_text, DataBinding
from creatio_schemas.describe import describe_item, describe_package


def uid(n):
    return f"5d2a1c3e-0000-4000-8000-{n:012x}"


def schemas(package, pages=True):
    entries = [("UsrOrder", "EntitySchemaManager", 20)]
    if pages:
        entries += [("UsrOrder_FormPage", "ClientUnitSchemaManager", 21),
                    ("UsrOrder_ListPage", "ClientUnitSchemaManager", 22)]
    for name, manager, n in entries:
        descriptor = {"Descriptor": {"Name": name, "ManagerName": manager, "UId": uid(n)}}
        write_text(package / "Schemas" / name / "descriptor.json", json.dumps(descriptor), True)


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_export_matches_bytes_and_rerun_is_a_noop():
    reference = HERE / "fixtures" / "UsrSection"
    ids = {}
    translations = {}
    for binding in DataBinding.all(reference):
        rows = binding.rows()
        ids[binding.name] = {"descriptor": binding.descriptor.data["UId"], "modified": 0}
        if binding.schema_name == "SysAdminUnitInWorkplace":
            ids[binding.name].update({r["SysAdminUnit"]: r["Id"] for r in rows})
        else:
            ids[binding.name]["row"] = rows[0]["Id"]
        if binding.schema_name == "SysWorkplace":
            translations = rows[0]["Name"]
    with workspace() as package, tempfile.TemporaryDirectory() as tmp:
        schemas(package)
        path = Path(tmp) / "ids.json"
        path.write_text(json.dumps(ids), encoding="utf-8")
        args = ["section", str(package), "--entity", "UsrOrder", "--caption", "en-US=Orders"]
        for culture, text in translations.items():
            args.extend(["--workplace", f"{culture}={text}"])
        args += ["--roles", f"System administrators,{uid(23)},{uid(24)}"]
        before = snapshot(package)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main(args + ["--ids", str(path), "--dry-run"]) == 0
        assert "SysModule_UsrOrder" in out.getvalue() and snapshot(package) == before
        assert main(args + ["--ids", str(path)]) == 0
        expected = {Path("Data") / p: data for p, data in snapshot(reference / "Data").items()}
        for p, data in expected.items():
            assert (package / p).read_bytes() == data, p
        after = snapshot(package)
        assert after.keys() - before.keys() == expected.keys()
        assert main(args) == 0
        assert snapshot(package) == after
        summary = describe_package(package, "sections")
        assert "section UsrOrder  entity UsrOrder  list UsrOrder_ListPage  form UsrOrder_FormPage" in summary
        assert "workplace Orders  roles System administrators" in summary
        assert "Orders" in describe_item(package, "SysModule_UsrOrder", "rows")


def test_existing_workplace_and_icon():
    with workspace() as package, tempfile.TemporaryDirectory() as tmp:
        schemas(package)
        icon = Path(tmp) / "UsrIcon.svg"
        icon.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        args = ["section", str(package), "--entity", "UsrOrder", "--caption", "Orders",
                "--list-page", "UsrOrder_ListPage", "--form-page", "UsrOrder_FormPage"]
        assert main(args + ["--existing-workplace", uid(4), "--icon", str(icon)]) == 0
        link = DataBinding(package, "SysModuleInWorkplace_UsrOrder").rows()[0]
        module = DataBinding(package, "SysModule_UsrOrder").rows()[0]
        image = DataBinding(package, "SysImage_SectionIcon_UsrOrder").rows()[0]
        assert link["SysWorkplace"] == uid(4)
        assert module["Image32"] == image["Id"]
        assert not list((package / "Data").glob("SysWorkplace_*"))
        assert not list((package / "Data").glob("SysAdminUnitInWorkplace_*"))

        class Site:
            def sql(self, query):
                assert "SysWorkplace" in query
                return [{"Id": uid(5), "Name": "Orders"}]

        with patch("data.open_environment", return_value=Site()):
            assert main(args + ["--existing-workplace", "Orders", "--env", "dev"]) == 0
        updated = DataBinding(package, "SysModuleInWorkplace_UsrOrder").rows()[0]
        assert updated["SysWorkplace"] == uid(5) and updated["Id"] == link["Id"]


def test_validation_precedes_writes():
    with workspace() as package:
        args = ["section", str(package), "--entity", "UsrOrder", "--caption", "Orders"]
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            assert main(args) == 2
        assert "UsrOrder" in out.getvalue()
        schemas(package)
        before = snapshot(package)
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            assert main(args + ["--workplace", "en-US=Orders", "--roles", "UsrUnknown"]) == 2
            assert main(args + ["--roles", "System administrators"]) == 2
            assert main(args + ["--existing-workplace", "Orders"]) == 2
            assert main(args + ["--workplace", "UsrCulture=Orders"]) == 2
            assert main(args + ["--caption", "en-US="]) == 2
            assert main(args + ["--icon", "UsrIcon.txt"]) == 2
            assert main(args + ["--list-page", "UsrMissingPage"]) == 2
            with tempfile.TemporaryDirectory() as tmp:
                ids = Path(tmp) / "ids.json"
                for override in ([], {"SysModule_UsrOrder": {"row": "UsrInvalid"}},
                                 {"SysModule_UsrOrder": {"modified": "UsrInvalid"}}):
                    ids.write_text(json.dumps(override), encoding="utf-8")
                    assert main(args + ["--ids", str(ids)]) == 2
            with patch("data.open_environment") as env:
                env.return_value.sql.return_value = []
                assert main(args + ["--existing-workplace", "Orders", "--env", "dev"]) == 2
        assert "UsrUnknown" in out.getvalue() and "System administrators" in out.getvalue()
        assert snapshot(package) == before


def test_section_without_pages_or_workplace():
    with workspace() as package:
        assert "no sections or workplaces" in describe_package(package, "sections")
        schemas(package, pages=False)
        before = snapshot(package)
        assert main(["section", str(package), "--entity", "UsrOrder", "--caption", "Orders"]) == 0
        row = DataBinding(package, "SysModule_UsrOrder").rows()[0]
        assert row["CardSchemaUId"] == row["SectionSchemaUId"] == "null"
        additions = snapshot(package).keys() - before.keys()
        assert {p.parts[1] for p in additions} == {"SysModuleEntity_UsrOrder", "SysModule_UsrOrder"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
