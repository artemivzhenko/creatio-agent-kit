"""Checks of the application manifest and its three verbs (S69-T03). Run: python tests/test_spec.py"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

TOOLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS))
from creatio_schemas import spec  # noqa: E402
from creatio_schemas.toon import ToonError  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
UID = "5d2a1c3e-0000-4000-8000-000000000001"


def _tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def _copy() -> Path:
    """A temp copy of the fixtures: a test that writes never touches them."""
    tmp = Path(tempfile.mkdtemp(prefix="spec-test-")) / "fixtures"
    shutil.copytree(FIXTURES, tmp)
    return tmp


def _fake_clio(cmd, cwd=None, **_):
    """clio create-workspace and add-package as files: what scaffold and write_package_project read back."""
    if cmd[1] == "create-workspace":
        ws = Path(cmd[cmd.index("--directory") + 1]) / cmd[2]
        (ws / ".clio").mkdir(parents=True, exist_ok=True)
        (ws / ".clio" / "workspaceSettings.json").write_text('{"Packages": []}', encoding="utf-8")
        (ws / "packages").mkdir(exist_ok=True)
    elif cmd[1] == "add-package":
        files = Path(cwd) / "packages" / cmd[2] / "Files"
        files.mkdir(parents=True)
        for name in (f"{cmd[2]}.csproj", "Directory.Build.targets"):
            (files / name).write_text("<Project />", encoding="utf-8")
    return SimpleNamespace(returncode=0, stdout="", stderr="")


def _rows(sql):
    return [{"Name": "CrtCoreBase", "UId": UID, "Version": "7.8.0"}]


def _validate(name: str) -> tuple[list[str], int]:
    return spec.validate(FIXTURES / "tasks" / name)


def test_manifest_blocks_and_lines():
    m = spec.Manifest(FIXTURES / "tasks" / "ok" / "application.toon")
    assert m.application.cells == ["UsrShipApp", "Shipments", "", "UsrNoCode"]
    assert [r.cell(0) for r in m.packages] == ["UsrObjects", "UsrData", "UsrSourceCode", "UsrNoCode", "UsrBatch"]
    assert m.packages[0].line == 5 and m.packages[2].ids(2) == ["UsrData"]
    assert m.requirements[0].ids(2) == ["AC-01", "AC-02"]
    assert [r.cell(1) for r in m.spec] == ["UsrObjects", "UsrNoCode"] and m.contracts == [] and len(m.tests) == 1


def test_contract_reader_and_validation():
    root = _copy()
    task = root / "tasks" / "ok"
    manifest = task / "application.toon"
    original = manifest.read_text(encoding="utf-8")
    row = ('service,UsrShipmentService,UsrSourceCode,/rest/UsrShipmentService/Get,'
           '"id:Guid, label:string","result:string",UsrShipment,UsrShipment,,AC-01')
    good = original.replace("contracts\n", f"contracts\n{row}\n"
                            "listener,UsrShipmentListener,UsrSourceCode,UsrShipment.OnSaving,,,,,,AC-02\n"
                            "js-module,UsrShipmentClient,UsrSourceCode,UsrShipmentModule,,,,,,AC-01\n"
                            "sql-script,UsrShipmentScript,UsrSourceCode,,,,,,,AC-01\n")
    manifest.write_text(good, encoding="utf-8")
    contract = spec.Manifest(manifest).contracts[0]
    assert contract.inputs == ["id:Guid", "label:string"] and contract.outputs == ["result:string"]
    assert contract.reads == ["UsrShipment"] and contract.writes == ["UsrShipment"] and contract.ac == ["AC-01"]
    lines, code = spec.validate(task)
    assert code == 0, lines

    bad = good.replace(row, "service,UsrShipment,UsrPkg,/rest/UsrOther/Get,id,,,,UsrMissingPage,AC-01")
    bad = bad.replace("UsrShipment.OnSaving", "UsrMissing.OnUnknown")
    bad = bad.replace("js-module,UsrShipmentClient,UsrSourceCode,UsrShipmentModule", "js-module,UsrShipment,UsrSourceCode,")
    bad = bad.replace("sql-script,UsrShipmentScript,UsrSourceCode,,,,,,,AC-01",
                      "unknown,,UsrSourceCode,,,,UsrMissing,UsrMissing,,AC-01")
    manifest.write_text(bad, encoding="utf-8")
    lines, code = spec.validate(task)
    assert code == 1, lines
    messages = [line.split(" contract ", 1)[1].split(": ", 1)[1] for line in lines]
    assert messages == [
        "name already used by a contract or schema", "package 'UsrPkg' is not in packages",
        "calledBy UsrMissingPage is not a known spec page or process", "in must be a comma-separated list of name:type",
        "expected endpoint /rest/<Service>/<Method> for this service", "service requires in and out",
        "listener object 'UsrMissing' is not a known object", "unknown listener event 'OnUnknown'",
        "name already used by a contract or schema", "expected a module name in endpoint",
        "expected a component name", "reads UsrMissing is not a known object",
        "writes UsrMissing is not a known object", "unknown kind 'unknown'",
    ], lines


def test_manifest_errors_name_the_line():
    tmp = Path(tempfile.mkdtemp()) / "application.toon"
    for text, wanted in (("packets\nUsrA,1\n", "line 1: unknown block"), ("packages\n  UsrA,1\n", "line 2: a manifest row is never indented"),
                         ("tests,extra\n", "line 1: the head row"), ("packages\nUsrA,1,x,y\n", "line 2: 4 cells")):
        tmp.write_text(text, encoding="utf-8")
        try:
            spec.Manifest(tmp)
        except ToonError as e:
            assert wanted in str(e), (wanted, e)
        else:
            raise AssertionError(f"no error for {text!r}")


def test_ac_tiers_from_plan():
    assert spec.ac_tiers(FIXTURES / "tasks" / "ok") == {"AC-01": "backend", "AC-02": "unit"}


def test_validate_ok_writes_nothing():
    before = _tree(FIXTURES)
    lines, code = _validate("ok")
    assert code == 0 and lines == ["ok: 3 files, 2 schemas, 1 tests"], lines
    assert _tree(FIXTURES) == before


def test_validate_missing_file():
    lines, code = _validate("missing")
    assert code == 1 and "application.toon:16 missing spec file spec/objects/UsrNoSuchFile.toon not found" in lines, lines


def test_validate_dry_run_stop():
    lines, code = _validate("dryrun")
    assert code == 1 and any(line.startswith("spec/objects/UsrBadShipment.toon:2 ") and " dry-run " in line and "nosuchtype" in line
                             for line in lines), lines


def test_validate_architecture():
    lines, code = _validate("arch")
    assert code == 1
    assert "application.toon:6 arch UsrData (level 2) depends on UsrNoCode (level 4): upward" in lines, lines
    assert "application.toon:15 level spec/objects/UsrArchShipment.toon: objects go to level 1, UsrNoCode is level 4" in lines, lines
    assert any(" arch rule cycle: " in line for line in lines), lines


def test_validate_lock():
    lines, code = _validate("lock")
    assert code == 1 and lines == ["application.toon:15 lock UsrObjects/UsrLockedShipment is locked by task other"], lines


def test_validate_coverage():
    lines, code = _validate("coverage")
    assert code == 1 and lines == ["application.toon:13 coverage requirement R-2 has no AC id",
                                   "application.toon:12 coverage AC-01 has no test row (tier backend)",
                                   "application.toon:16 coverage spec/objects/UsrCoverShipment.toon: requirement R-9 is not in requirements"], lines


def test_validate_ownership():
    lines, code = _validate("ownership")
    assert code == 1 and lines == [
        "application.toon:22 ownership tests/UsrShipment.act is named by line 21 too",
        "application.toon:16 ownership UsrObjects/UsrDupShipment is written by spec/objects/UsrDupShipment.toon and spec/objects/UsrDupShipmentAgain.toon"], lines


def test_scaffold_five_layers_and_the_application():
    root = _copy()
    task, ws = root / "tasks" / "ok", root / "ws"
    lines, code = spec.scaffold(task, dry_run=True, run=_fake_clio)
    assert code == 0 and not (ws / ".clio").exists() and "application UsrShipApp: would write UsrNoCode/Files/app-descriptor.json" in lines, lines
    lines, code = spec.scaffold(task, rows_of=_rows, run=_fake_clio)
    assert code == 0, lines
    assert "UsrSourceCode: wrote level 3 assembly package (8 paths)" in lines and "UsrObjects: wrote level 1 package (5 paths)" in lines, lines
    desc = {p.name: json.loads((p / "descriptor.json").read_text(encoding="utf-8-sig"))["Descriptor"] for p in (ws / "packages").iterdir() if p.is_dir()}
    assert desc["UsrSourceCode"]["Type"] == 1 and (ws / "packages" / "UsrSourceCode" / "Files" / "UsrSourceCode.csproj").is_file()
    assert "Type" not in desc["UsrObjects"] and not (ws / "packages" / "UsrObjects" / "Files").exists()
    assert desc["UsrObjects"]["DependsOn"] == [{"UId": UID, "PackageVersion": "7.8.0", "Name": "CrtCoreBase"}]
    assert desc["UsrData"]["DependsOn"][0] == {"UId": desc["UsrObjects"]["UId"], "PackageVersion": "7.8.0", "Name": "UsrObjects"}
    arch = json.loads((ws / "architecture.json").read_text(encoding="utf-8"))
    assert [lv["level"] for lv in arch["levels"]] == [1, 2, 3, 4, 5] and arch["levels"][3]["packages"] == ["UsrNoCode"]
    app = json.loads((ws / "packages" / "UsrNoCode" / "Files" / "app-descriptor.json").read_text(encoding="utf-8"))
    assert app["Code"] == "UsrShipApp" and app["Name"] == "Shipments" and app["RequiredPlatformVersion"] == "8.3.2"
    assert app["Packages"] == [{"UId": desc[n]["UId"], "Name": n} for n in ("UsrObjects", "UsrData", "UsrSourceCode", "UsrNoCode")]  # level 5 is above the application
    assert json.loads((ws / ".clio" / "workspaceSettings.json").read_text(encoding="utf-8"))["Packages"][0] == "UsrObjects"
    again, _ = spec.scaffold(task, rows_of=_rows, run=_fake_clio)
    assert again[:3] == ["workspace: exists", "architecture.json: exists", "UsrObjects: exists"] and again[-1] == "application UsrShipApp: exists", again


def test_apply_in_order_and_the_first_stop():
    root = _copy()
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 1 and lines[0].startswith("stop: no package folder for UsrObjects"), lines
    spec.scaffold(root / "tasks" / "ok", rows_of=_rows, run=_fake_clio)
    ws = root / "ws" / "packages"
    before = _tree(ws)
    lines, code = spec.apply(root / "tasks" / "ok", dry_run=True)
    assert code == 0 and lines[-1].startswith("dry run: nothing written;") and _tree(ws) == before, lines
    lines, code = spec.apply(root / "tasks" / "dryrun")
    assert code == 1 and lines[-1] == "stopped: nothing written" and _tree(ws) == before, lines
    (root / "spec" / "pages").mkdir()
    (root / "spec" / "pages" / "UsrShipment.pages").write_text("# the form\nnew UsrShipment_FormPage --entity UsrShipment --template form\n", encoding="utf-8")
    manifest = root / "tasks" / "ok" / "application.toon"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("UsrNoCode,R-1\n", "UsrNoCode,R-1\nspec/pages/UsrShipment.pages,UsrNoCode,R-1\n"), encoding="utf-8")
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 0 and lines[-1] == "written: " + lines[-1].split(" ", 1)[1] and "in UsrNoCode, UsrObjects" in lines[-1], lines
    assert (ws / "UsrObjects" / "Schemas" / "UsrShipment" / "metadata.json").is_file()
    assert (ws / "UsrNoCode" / "Schemas" / "UsrShipmentBusinessRule").is_dir() and (ws / "UsrNoCode" / "Schemas" / "UsrShipment_FormPage").is_dir()
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 0 and "  pages new UsrShipment_FormPage: exists, kept" in lines and lines[-1] == "written: 0 file(s) in none", lines
    assert (root / "tasks" / "ok" / "spec-applied.json").is_file()
    # a call-module line (S69-T05) is an ordinary pages row: it runs once, then is kept
    script = root / "spec" / "pages" / "UsrShipment.pages"
    script.write_text(script.read_text(encoding="utf-8") + "call-module UsrShipment_FormPage --module UsrShipUtils --handler crt.HandleViewModelAttributeChangeRequest --method onAmount\n", encoding="utf-8")
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 0 and any(l.startswith("  pages call-module UsrShipment_FormPage:") for l in lines) and not lines[-1].startswith("written: 0"), lines
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 0 and "  pages call-module UsrShipment_FormPage: applied before, kept" in lines and lines[-1] == "written: 0 file(s) in none", lines
    # the fix path: an edited script runs its new line only; a command that refuses a repeat (add-label) is not run again
    script = root / "spec" / "pages" / "UsrShipment.pages"
    script.write_text(script.read_text(encoding="utf-8") + "add-label UsrShipment_FormPage UsrHint --text en-US=hint\n", encoding="utf-8")
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 0 and lines[-1].startswith("written: ") and not lines[-1].startswith("written: 0"), lines
    lines, code = spec.apply(root / "tasks" / "ok")
    assert code == 0 and "  pages add-label UsrShipment_FormPage: applied before, kept" in lines and lines[-1] == "written: 0 file(s) in none", lines
    lines, code = spec.validate(root / "tasks" / "ok")
    assert code == 1 and lines == ["application.toon:17 lock UsrNoCode/UsrShipment_FormPage is written and not in the task's schemas.json"], lines


def test_validate_never_answers_a_copy_from_another_folder():
    """validate makes two copies of the packages folder in the process that already read the original (E007): every Workspace
    lists the folders of its own root, and the original answers from itself afterwards."""
    from unittest.mock import patch
    from creatio_schemas.workspace import Workspace
    root = _copy()
    spec.scaffold(root / "tasks" / "ok", rows_of=_rows, run=_fake_clio)
    assert spec.apply(root / "tasks" / "ok")[1] == 0
    ws = root / "ws" / "packages"
    Workspace.forget()
    Workspace(ws / "UsrNoCode")
    real, opened = Workspace.__init__, []

    def spy(self, package):
        real(self, package)
        opened.append((self.root, [s["dir"] for s in self.schemas]))

    with patch.object(Workspace, "__init__", spy):
        lines, code = spec.validate(root / "tasks" / "ok")
        Workspace(ws / "UsrNoCode")
    assert code == 0 and len({r for r, _ in opened}) >= 3, (lines, opened)  # the scratch copy, the kept copy, the original
    assert all(d.is_relative_to(r) for r, dirs in opened for d in dirs), opened
    shutil.rmtree(root.parent, ignore_errors=True)


def test_cli_validate():
    from spec.spec import main
    assert main(["validate", str(FIXTURES / "tasks" / "ok")]) == 0
    assert main(["validate", str(FIXTURES / "tasks" / "lock")]) == 1


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        fn()
        print(f"ok {name}")
    print(f"{len(tests)} ok")
