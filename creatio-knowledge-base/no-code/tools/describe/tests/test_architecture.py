"""arch-check and arch-split (S53): the findings in the domain packages, the split that keeps the effective object."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent.parent
sys.path.insert(0, str(TOOLS))

from creatio_schemas.testing import needs  # noqa: E402
from creatio_schemas import EntitySchema  # noqa: E402
from creatio_schemas.describe.architecture import COLUMNS, DEFAULT, REQUIRED, Config, arch_check, arch_split  # noqa: E402
from creatio_schemas.describe.architecture import arch_problems, place  # noqa: E402
from creatio_schemas.describe.review import precommit  # noqa: E402

CONFIG = {"levels": [{"level": 1, "package": "UsrModel", "dependsOn": ["CrtBase"]}, {"level": 4, "packages": ["UsrDomain"]}]}


def workspace(root: Path) -> Path:
    """UsrPkg (the objects fixture: a replacing Account with its cached base, UsrOrder, UsrOrderStatus) and UsrDomain, a domain
    package that defines UsrThing (a lookup column at UsrOrderStatus) and adds two columns to Account, one required with a default."""
    fixtures = TOOLS / "objects" / "tests" / "fixtures"
    ws = root / "packages"
    shutil.copytree(fixtures / "UsrPkg", ws / "UsrPkg")
    shutil.copytree(fixtures / ".creatio-bases", root / ".creatio-bases")
    shutil.copytree(fixtures / ".creatio-bases" / "UsrPkg", root / ".creatio-bases" / "UsrDomain")
    domain = ws / "UsrDomain"
    shutil.copytree(fixtures / "UsrPkg", domain)
    shutil.rmtree(domain / "Schemas")
    shutil.rmtree(domain / "Resources")
    d = json.loads((domain / "descriptor.json").read_text("utf-8-sig"))
    d["Descriptor"].update({"Name": "UsrDomain", "UId": "11111111-2222-4333-8444-555555555555",
                            "DependsOn": [{"Name": "UsrPkg", "UId": d["Descriptor"]["UId"]}, {"Name": "CrtBase", "UId": "22222222-2222-4333-8444-555555555555"}]})
    (domain / "descriptor.json").write_text(json.dumps(d), "utf-8")
    layer = EntitySchema.create_replacing(domain, "Account")
    layer.add_column("UsrRating", "Integer", "Rating", default=3, required=True)
    layer.add_column("UsrNote", "ShortText", "Note")
    layer.save()
    thing = EntitySchema.create(domain, "UsrThing", "Thing")
    thing.add_column("UsrKind", "Lookup", "Kind", ref="UsrOrderStatus")
    thing.save()
    return ws


def columns_of(layer: EntitySchema) -> dict[str, dict]:
    return {c["A2"]: c for c in layer.own_columns()}


def test_check_lists_definitions_and_new_columns_in_the_domains_only():
    with tempfile.TemporaryDirectory() as tmp:
        ws = workspace(Path(tmp))
        text, code = arch_check(ws, Config(CONFIG))
        assert code == 1, text
        lines = text.splitlines()
        assert "object  UsrThing defined in UsrDomain: move to UsrModel (1 own columns)" in lines, text
        assert "columns Account in UsrDomain: 2 new (UsrRating*=, UsrNote): split to UsrModel   (* required, = default: stay in the domain layer)" in lines, text
        assert not any("UsrOrder" in ln for ln in lines), "UsrPkg is not a domain: its objects are not findings"
        assert lines[-1].startswith("1 object(s) defined outside UsrModel, 1 layer(s) adding columns; domains: UsrDomain; UsrModel does not exist yet"), lines[-1]
        cfg = {"levels": CONFIG["levels"], "exceptions": [{"schema": "UsrThing", "package": "UsrDomain", "why": "retired"}]}
        text, code = arch_check(ws, Config(cfg))
        assert code == 1 and "keep    UsrThing in UsrDomain (exception: retired)" in text and "object  UsrThing" not in text, text
        try:
            Config({"levels": [{"level": 4, "packages": ["UsrDomain"]}]})
            raise AssertionError("a config without level 1 must be refused")
        except ValueError as e:
            assert "level" in str(e)


def test_the_root_of_the_workspace_is_its_packages():
    """The root holds no package itself: the answer was "nothing to split"."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "ws"
        packages = workspace(root)
        for ask in (arch_check, arch_split):
            assert ask(root, Config(CONFIG)) == ask(packages, Config(CONFIG)) and "missing" not in ask(root, Config(CONFIG))[0], ask
        text, code = arch_split(root, Config(CONFIG), apply=True)
        assert code == 0 and text.endswith("split 2 finding(s) into UsrModel") and (packages / "UsrModel/descriptor.json").is_file(), text


def test_split_moves_the_definition_and_the_columns_and_keeps_the_effective_object():
    with tempfile.TemporaryDirectory() as tmp:
        ws = workspace(Path(tmp))
        before = columns_of(EntitySchema(ws / "UsrDomain", "Account"))
        thing_uid = EntitySchema(ws / "UsrDomain", "UsrThing").uid
        text, code = arch_split(ws, Config(CONFIG))
        assert code == 0 and text.endswith("(dry run; --apply writes)") and not (ws / "UsrModel").exists(), text
        assert "create  UsrModel (a plain package)" in text and "depends UsrModel: gains CrtBase, UsrPkg" in text and "depends UsrDomain: gains UsrModel" in text, text
        text, code = arch_split(ws, Config(CONFIG), apply=True)
        assert code == 0 and text.endswith("split 2 finding(s) into UsrModel"), text
        # the definition: the same UId, the package UId of level 1, gone from the domain
        model = EntitySchema(ws / "UsrModel", "UsrThing")
        assert model.uid == thing_uid and not model.replacing and [c["A2"] for c in model.own_columns()] == ["UsrKind"]
        assert model.delta.value("MetaData.Schema.B6") == json.loads((ws / "UsrModel" / "descriptor.json").read_text("utf-8-sig"))["Descriptor"]["UId"]
        assert not (ws / "UsrDomain" / "Schemas" / "UsrThing").exists() and (ws / "UsrModel" / "Resources" / "UsrThing.Entity").is_dir()
        # the columns: level 1 holds them with their UIds and captions, without the required flag and the default
        l1 = EntitySchema(ws / "UsrModel", "Account")
        after = columns_of(l1)
        assert l1.replacing and set(after) == {"UsrRating", "UsrNote"} and {c["UId"] for c in after.values()} == {c["UId"] for c in before.values()}
        assert REQUIRED not in after["UsrRating"] and DEFAULT not in after["UsrRating"] and after["UsrRating"]["A3"] == l1.uid
        assert l1.resources.get("Columns.UsrRating.Caption") == "Rating" and l1.resources.get("Columns.UsrNote.Caption") == "Note"
        # the domain layer: the flag and the default as lines on the inherited column, nothing else of its own
        domain = EntitySchema(ws / "UsrDomain", "Account")
        assert not domain.own_columns() and domain.resources.get("Columns.UsrRating.Caption") is None
        uid = before["UsrRating"]["UId"]
        assert domain.delta.value(f'{COLUMNS}.["{uid}"].{REQUIRED}') == before["UsrRating"][REQUIRED]
        assert domain.delta.value(f'{COLUMNS}.["{uid}"].{DEFAULT}') == before["UsrRating"][DEFAULT]
        assert f"Account layer of UsrDomain: kept (2 line(s) of its own)" in text, text
        # the effective column set is the same: level 1's dict plus the domain's lines equals the column before the split
        rebuilt = dict(after["UsrRating"], **{k: domain.delta.value(f'{COLUMNS}.["{uid}"].{k}') for k in (REQUIRED, DEFAULT)})

        def same(c):  # A3 / A4 (created / modified in schema) name the layer the column sits in: the one thing that changes
            return {k: v for k, v in c.items() if k not in ("A3", "A4")}
        assert same(rebuilt) == same(before["UsrRating"]) and same(after["UsrNote"]) == same(before["UsrNote"])
        # dependencies and the gate afterwards
        names = [e["Name"] for e in json.loads((ws / "UsrModel" / "descriptor.json").read_text("utf-8-sig"))["Descriptor"]["DependsOn"]]
        assert names == ["CrtBase", "UsrPkg"], names
        assert "UsrModel" in [e["Name"] for e in json.loads((ws / "UsrDomain" / "descriptor.json").read_text("utf-8-sig"))["Descriptor"]["DependsOn"]]
        text, code = arch_check(ws, Config(CONFIG))
        assert code == 0 and text.startswith("0 object(s) defined outside UsrModel, 0 layer(s) adding columns"), text
        assert EntitySchema(ws / "UsrModel", "Account").validate() == [] and EntitySchema(ws / "UsrModel", "UsrThing").validate() == []


def _effective(ws: Path) -> dict:
    """What a reader of the workspace sees, whatever the layer it sits in: the schema UIds, per column the identity without
    the layer links plus the required flag and default from any layer, the captions per culture, the DependsOn closure."""
    from creatio_schemas.describe.architecture import _folders, _reach
    folders = _folders(ws)
    lines: dict = {}
    out = {"schemas": {}, "columns": {}, "captions": {}, "reach": {k: v for k, v in _reach(folders).items()}}
    for pkg, folder in folders.items():
        for entry in sorted((folder / "Schemas").glob("*")) if (folder / "Schemas").is_dir() else []:
            layer = EntitySchema(folder, entry.name)
            if not layer.replacing:
                out["schemas"][entry.name] = layer.uid
            for c in layer.own_columns():
                cell = out["columns"].setdefault((entry.name, c["UId"]), {})
                cell.update({k: v for k, v in c.items() if k not in ("A3", "A4", "A5")})  # A3-A5: the layer and package links
            lines.setdefault(entry.name, []).append(layer)
            for culture, items in layer.resources.cultures.items():
                for key, value in items.items():
                    if key.startswith("Columns."):
                        out["captions"][(entry.name, culture, key)] = value
    for (name, uid), cell in out["columns"].items():  # the flag and the default of a column may sit in any layer of the object
        for layer in lines[name]:
            for flag in (REQUIRED, DEFAULT):
                line = layer.delta.value(f'{COLUMNS}.["{uid}"].{flag}')
                if line is not None:
                    cell[flag] = line
    return out


def test_split_keeps_uids_effective_columns_captions_dependencies_and_the_cases_of_the_package():
    with tempfile.TemporaryDirectory() as tmp:
        ws = workspace(Path(tmp))
        layer = EntitySchema(ws / "UsrDomain", "Account")
        layer.resources.set("Columns.UsrNote.Caption", "Notiz", ["de-DE"])
        layer.save()
        cases = ws.parent / "tests" / "UsrDomain" / "integration"
        cases.mkdir(parents=True)
        case = cases / "UsrThing.case.json"
        case.write_text('{"object": "UsrThing", "columns": ["UsrKind"], "account": ["UsrRating", "UsrNote"]}', encoding="utf-8")
        before, case_bytes = _effective(ws), case.read_bytes()
        assert any(culture == "de-DE" for _, culture, _ in before["captions"]), before["captions"]
        _, code = arch_split(ws, Config(CONFIG), apply=True)
        after = _effective(ws)
        assert code == 0 and arch_check(ws, Config(CONFIG))[1] == 0
        assert after["schemas"] == before["schemas"], "a schema keeps its UId"
        assert after["columns"] == before["columns"], "every column keeps its UId, identity, flag and default"
        assert after["captions"] == before["captions"], "captions of every culture follow the column"
        for pkg, names in before["reach"].items():
            assert names <= after["reach"][pkg], (pkg, names, after["reach"][pkg])  # a dependency only grows
        # the cases of the package are untouched, and every schema and column they name resolves in the split workspace
        assert case.read_bytes() == case_bytes
        data = json.loads(case_bytes)
        assert data["object"] in after["schemas"]
        assert set(data["columns"]) | set(data["account"]) <= {c["A2"] for (_, _), c in after["columns"].items()}


def test_split_stops_on_a_lookup_that_lives_in_a_domain_and_deletes_an_emptied_layer():
    with tempfile.TemporaryDirectory() as tmp:
        ws = workspace(Path(tmp))
        # a second domain whose column points at UsrThing, still defined in UsrDomain: a cycle unless UsrThing moves first
        other = ws / "UsrOther"
        shutil.copytree(ws / "UsrDomain", other)
        shutil.rmtree(other / "Schemas")
        shutil.rmtree(other / "Resources")
        d = json.loads((other / "descriptor.json").read_text("utf-8-sig"))
        d["Descriptor"].update({"Name": "UsrOther", "UId": "33333333-2222-4333-8444-555555555555", "DependsOn": [{"Name": "UsrDomain", "UId": "11111111-2222-4333-8444-555555555555"}]})
        (other / "descriptor.json").write_text(json.dumps(d), "utf-8")
        shutil.copytree(Path(tmp) / ".creatio-bases" / "UsrDomain", Path(tmp) / ".creatio-bases" / "UsrOther")
        layer = EntitySchema.create_replacing(other, "Account")
        layer.add_column("UsrThing", "Lookup", "Thing", ref="UsrThing")
        layer.save()
        both = Config({"levels": [{"level": 1, "package": "UsrModel"}, {"level": 4, "packages": ["UsrDomain", "UsrOther"]}]})
        text, code = arch_split(ws, both, schemas=["Account"], apply=True)  # Account only: UsrThing stays in the domain UsrDomain
        assert code == 1 and "stop    cycle: Account.UsrThing -> UsrThing defined in UsrDomain, which must depend on UsrModel: move UsrThing first" in text, text
        assert not (ws / "UsrModel").exists(), "a stop writes nothing"
        only_other = Config({"levels": [{"level": 1, "package": "UsrModel"}, {"level": 4, "packages": ["UsrOther"]}]})
        text, code = arch_split(ws, only_other)
        assert code == 0 and "depends UsrModel: gains UsrDomain" in text, text  # UsrDomain is no domain here: level 1 may depend on it
        text, code = arch_split(ws, both, apply=True)
        assert code == 0 and "Account layer of UsrOther: nothing of its own left, deleted" in text, text
        assert not (other / "Schemas" / "Account").exists() and not (other / "Resources" / "Account.Entity").exists()
        l1 = EntitySchema(ws / "UsrModel", "Account")
        assert {c["A2"] for c in l1.own_columns()} == {"UsrRating", "UsrNote", "UsrThing"}
        assert l1.column("UsrThing")["S4"] == EntitySchema(ws / "UsrModel", "UsrThing").uid


def test_split_stops_on_a_level_1_that_depends_on_a_loser_and_on_a_column_name_added_twice():
    with tempfile.TemporaryDirectory() as tmp:
        ws = workspace(Path(tmp))
        model = ws / "UsrModel"
        (model / "Schemas").mkdir(parents=True)
        d = json.loads((ws / "UsrDomain" / "descriptor.json").read_text("utf-8-sig"))
        d["Descriptor"].update({"Name": "UsrModel", "UId": "44444444-2222-4333-8444-555555555555", "DependsOn": [{"Name": "UsrDomain", "UId": "11111111-2222-4333-8444-555555555555"}]})
        (model / "descriptor.json").write_text(json.dumps(d), "utf-8")
        text, code = arch_split(ws, Config(CONFIG), apply=True)
        assert code == 1 and "stop    cycle: UsrModel depends on UsrDomain, which loses schemas to it" in text, text
        shutil.rmtree(model)
        other = ws / "UsrOther"
        shutil.copytree(ws / "UsrDomain", other)
        shutil.rmtree(other / "Schemas")
        shutil.rmtree(other / "Resources")
        d = json.loads((other / "descriptor.json").read_text("utf-8-sig"))
        d["Descriptor"].update({"Name": "UsrOther", "UId": "33333333-2222-4333-8444-555555555555", "DependsOn": [{"Name": "UsrPkg", "UId": "x"}]})
        (other / "descriptor.json").write_text(json.dumps(d), "utf-8")
        shutil.copytree(Path(tmp) / ".creatio-bases" / "UsrDomain", Path(tmp) / ".creatio-bases" / "UsrOther")
        layer = EntitySchema.create_replacing(other, "Account")
        layer.add_column("UsrNote", "ShortText", "Note again")  # UsrDomain adds UsrNote too: two UIds, one name
        layer.save()
        both = Config({"levels": [{"level": 1, "package": "UsrModel"}, {"level": 4, "packages": ["UsrDomain", "UsrOther"]}]})
        text, code = arch_split(ws, both, apply=True)
        assert code == 1 and "stop    conflict: Account.UsrNote added by UsrDomain and UsrOther (two UIds): one of them goes by hand first" in text, text
        assert not (ws / "UsrModel").exists()
        # a layer whose only line of its own takes the required flag off an inherited column is a customisation: kept, not deleted
        layer = EntitySchema(other, "Account")
        layer.remove_column("UsrNote")
        layer.add_column("UsrExtra", "ShortText", "Extra")  # a new column, so the layer is a finding
        rating = EntitySchema(ws / "UsrDomain", "Account").column("UsrRating")["UId"]
        layer.delta.put("-", f'{COLUMNS}.["{rating}"].{REQUIRED}', None)
        layer.save()
        text, code = arch_split(ws, both, apply=True)
        assert code == 0 and "Account layer of UsrOther: kept (1 line(s) of its own)" in text, text
        kept = EntitySchema(other, "Account")
        assert kept.delta.find(f'{COLUMNS}.["{rating}"].{REQUIRED}', "-") is not None and not kept.own_columns()


def test_place_routes_every_kind_and_uses_domain_globs():
    config = Config({"levels": [
        {"level": 1, "package": "UsrModel"}, {"level": 2, "package": "UsrData"},
        {"level": 3, "package": "UsrCode"},
        {"level": 4, "packages": {"*": "UsrApp", "UsrSales": ["UsrOrder*"], "UsrService": ["UsrCase*"]}},
    ]})
    for kind, package in {
        "object": "UsrModel", "column": "UsrModel", "page": "UsrSales", "process": "UsrSales",
        "process-script": "UsrCode", "rule": "UsrSales", "binding": "UsrData", "page-binding": "UsrSales",
        "sql": "UsrData", "source": "UsrCode",
    }.items():
        assert place(config, kind, "UsrOrder") == package, kind
    assert place(config, "page", "UsrCase") == "UsrService"
    assert place(config, "page", "UsrContact") == "UsrApp"
    assert place(Config(CONFIG), "page", "UsrOrder") == "UsrDomain"
    for cfg, kind, message in [(config, "unknown", "choose from object, column"), (Config(CONFIG), "sql", "level 2")]:
        try:
            place(cfg, kind, "UsrOrder")
        except ValueError as e:
            assert message in str(e), e
        else:
            raise AssertionError(f"expected placement error for {kind}")


def test_precommit_reports_findings_with_workspace_or_project_config():
    with tempfile.TemporaryDirectory() as tmp, patch("creatio_schemas.describe.review._git", return_value=""):
        root = Path(tmp)
        workspace(root)
        notes = []
        assert precommit(root, notes) == []
        assert notes == ["no architecture.json - the layer gate did not run"]
        config = root / "architecture.json"
        config.write_text(json.dumps(CONFIG), encoding="utf-8")
        problems = precommit(root, [])
        assert len(problems) == 2 and problems[0].startswith("arch: columns Account in UsrDomain"), problems
        assert problems[1].startswith("arch: object  UsrThing defined in UsrDomain"), problems
        custom = config.rename(root / "UsrArchitecture.json")
        project = root / "project.json"
        project.write_text(json.dumps({"paths": {"architecture": custom.name}}), encoding="utf-8")
        config.write_text("{}", encoding="utf-8")
        assert precommit(root) == precommit(root, project=project) == problems
        exceptions = [{"schema": name, "package": "UsrDomain", "why": "retired"} for name in ("UsrThing", "Account")]
        custom.write_text(json.dumps(dict(CONFIG, exceptions=exceptions)), encoding="utf-8")
        assert precommit(root) == []
        custom.write_text("{}", encoding="utf-8")
        assert precommit(root)[0].startswith("arch: ")


def test_arch_place_cli_prints_the_package_or_kind_error():
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(CONFIG), encoding="utf-8")
        args = [sys.executable, str(HERE.parent / "describe.py"), "arch-place", str(config)]
        result = subprocess.run([*args, "page-binding", "UsrOrder"], capture_output=True, text=True)
        assert result.returncode == 0 and result.stdout.strip() == "UsrDomain", result
        result = subprocess.run([*args, "unknown", "UsrOrder"], capture_output=True, text=True)
        assert result.returncode == 2 and "choose from object, column" in result.stderr, result


def add_package(ws: Path, name: str, depends: list[str]) -> Path:
    """An empty package `name` (UsrDomain's descriptor renamed) depending on `depends` (names of the workspace)."""
    pkg = ws / name
    (pkg / "Schemas").mkdir(parents=True)
    d = json.loads((ws / "UsrDomain" / "descriptor.json").read_text("utf-8-sig"))
    d["Descriptor"].update({"Name": name, "UId": f"5d2a1c3e-0000-4000-8000-0000000000{len(name):02d}",
                            "DependsOn": [{"Name": n, "UId": "5d2a1c3e-0000-4000-8000-000000000001"} for n in depends]})
    (pkg / "descriptor.json").write_text(json.dumps(d), "utf-8")
    shutil.copytree(ws.parent / ".creatio-bases" / "UsrDomain", ws.parent / ".creatio-bases" / name)
    return pkg


def rules_workspace(root: Path) -> Path:
    """workspace() plus UsrOther, a second domain depending on UsrDomain: its Account layer looks up UsrThing (UsrDomain's),
    a C# file names UsrThing in a string; UsrPkg (level 2) depends on UsrDomain (level 4) - upward, and a cycle."""
    ws = workspace(root)
    other = add_package(ws, "UsrOther", ["UsrDomain"])
    layer = EntitySchema.create_replacing(other, "Account")
    layer.add_column("UsrThing", "Lookup", "Thing", ref="UsrThing")
    layer.save()
    (other / "Files" / "cs").mkdir(parents=True)
    (other / "Files" / "cs" / "UsrThingReader.cs").write_text('namespace Terrasoft.Configuration\n{\n    public class UsrThingReader\n'
                                                               '    {\n        public const string Schema = "UsrThing";\n    }\n}\n', "utf-8")
    d = json.loads((ws / "UsrPkg" / "descriptor.json").read_text("utf-8-sig"))
    d["Descriptor"]["DependsOn"].append({"Name": "UsrDomain", "UId": "11111111-2222-4333-8444-555555555555"})
    (ws / "UsrPkg" / "descriptor.json").write_text(json.dumps(d), "utf-8")
    return ws


RULES_CONFIG = {"levels": [{"level": 1, "package": "UsrModel"}, {"level": 2, "package": "UsrPkg"},
                           {"level": 4, "packages": ["UsrDomain", "UsrOther"]}],
                "rules": [{"id": "no-domain-to-data", "kind": "deny-edge", "from": 4, "to": "UsrPk*", "source": "test 2026-12-01"},
                          {"id": "domain-api", "kind": "contract", "domain": "UsrDomain", "exposes": ["UsrOrder*"], "source": "test"},
                          {"id": "budget", "kind": "budget", "max-depends-on": 1, "max-cross-domain-refs": 0,
                           "max-layers-per-object": 3, "source": "test"}]}


def test_rules_deny_edge_contract_budget_levels_cycle_and_the_json():
    with tempfile.TemporaryDirectory() as tmp:
        ws = rules_workspace(Path(tmp))
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(RULES_CONFIG), encoding="utf-8")
        text, code = arch_check(ws, config)
        assert code == 1, text
        lines = text.splitlines()
        for expected in [
            "kept    UsrOther -> UsrDomain (cross-domain)",
            "rule levels: UsrPkg -> UsrDomain via depends-on [declared] fix: drop the DependsOn; move what UsrPkg uses from UsrDomain down to level 2 or lower",
            "rule cycle: UsrDomain -> UsrPkg via depends-on [declared] fix: drop one DependsOn of the cycle (a lower level never depends on a higher one)",
            "rule no-domain-to-data: UsrDomain/UsrThing -> UsrPkg/UsrOrderStatus via lookup [declared] fix: drop the reference, or move UsrThing out of UsrDomain",
            "rule domain-api: UsrOther/Account -> UsrDomain/UsrThing via lookup [declared] fix: reference an exposed schema of UsrDomain, or add UsrThing to the exposes of rule domain-api",
            "rule budget: UsrDomain -> max-depends-on via depends-on [declared] fix: 2 > 1: drop a DependsOn, or raise max-depends-on in rule budget",
            "rule budget: UsrOther -> max-cross-domain-refs via cross-domain-refs [declared] fix: 2 > 0: reference fewer schemas of other domains, or raise max-cross-domain-refs in rule budget",
        ]:
            assert expected in lines, (expected, text)
        inferred = [ln for ln in lines if ln.startswith("rule domain-api: UsrOther/Files/cs/UsrThingReader.cs -> UsrDomain/UsrThing via ")]
        assert len(inferred) == 1 and "[inferred]" in inferred[0], text
        assert not any("max-layers-per-object" in ln for ln in lines), "Account has 3 copies, the budget allows 3"
        assert not any(ln.startswith("rule no-domain-to-data: UsrOther") for ln in lines), "UsrOther references nothing of UsrPkg"
        assert lines[-1].endswith("; 8 rule violation(s)") and "rule budget: UsrPkg -> max-depends-on via depends-on [declared] fix: 6 > 1: drop a DependsOn, or raise max-depends-on in rule budget" in lines, text
        assert any(p.startswith("arch: rule cycle: ") for p in arch_problems(ws, config))
        # the JSON for CI: status, the config's hash, every violation with its path and confidence; the kept line apart
        report, code = arch_check(ws, config, as_json=True)
        data = json.loads(report)
        assert code == 1 and data["status"] == "blocked" and data["kept"] == ["UsrOther -> UsrDomain (cross-domain)"]
        assert data["configHash"] == hashlib.sha256(config.read_bytes()).hexdigest()
        by_rule = {}
        for v in data["violations"]:
            assert set(v) == {"rule", "source", "target", "via", "path", "confidence", "fix"}, v
            by_rule.setdefault(v["rule"], []).append(v)
        assert set(by_rule) == {"level-1", "levels", "cycle", "no-domain-to-data", "domain-api", "budget"}, by_rule.keys()
        assert {v["path"] for v in by_rule["domain-api"]} == {"UsrOther/Schemas/Account", "UsrOther/Files/cs/UsrThingReader.cs"}
        assert by_rule["levels"][0]["path"] == "UsrPkg/descriptor.json" and by_rule["level-1"][0]["confidence"] == "declared"
        # the CLI says the same
        result = subprocess.run([sys.executable, str(HERE.parent / "describe.py"), "arch-check", str(ws), "--config", str(config), "--json"],
                                capture_output=True, text=True)
        assert result.returncode == 1 and json.loads(result.stdout)["violations"] == data["violations"], result.stderr
        bad = dict(RULES_CONFIG, rules=[{"id": "x", "kind": "deny-edge", "from": 4}])
        try:
            arch_check(ws, Config(bad))
            raise AssertionError("a deny-edge without `to` must be refused")
        except ValueError as e:
            assert "rule x: deny-edge needs 'to'" in str(e), e
        try:
            Config(dict(RULES_CONFIG, rules=[{"id": "x", "kind": "nope"}]))
            raise AssertionError("an unknown rule kind must be refused")
        except ValueError as e:
            assert "deny-edge" in str(e), e


def test_baseline_writes_the_observed_budgets_and_only_lowers_them():
    with tempfile.TemporaryDirectory() as tmp:
        ws = rules_workspace(Path(tmp))
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps({"levels": RULES_CONFIG["levels"]}), encoding="utf-8")
        text, _ = arch_check(ws, config, baseline=True)
        assert "baseline budget: max-depends-on 6, max-cross-domain-refs 2, max-layers-per-object 3" in text, text
        assert "rule budget:" not in text, text
        rule = json.loads(config.read_text("utf-8"))["rules"][0]
        assert rule["kind"] == "budget" and rule["source"].startswith("arch-check --baseline "), rule
        data = json.loads(config.read_text("utf-8"))
        data["rules"][0]["max-depends-on"] = 1
        config.write_text(json.dumps(data), encoding="utf-8")
        text, _ = arch_check(ws, config, baseline=True)  # the ratchet: a limit below the observed value stays
        assert "baseline budget: max-depends-on 1, max-cross-domain-refs 2, max-layers-per-object 3" in text, text
        assert "rule budget: UsrPkg -> max-depends-on via depends-on" in text, text


PACK = {"prefix": "Usr", "levels": [{"level": 1, "package": "UsrModel"}, {"level": 4, "packages": ["UsrDomain", "UsrSib"]}],
        "exceptions": [{"schema": "ExtLegacy", "package": "UsrSib", "why": "retired next release"}],
        "rules": [{"id": "siblings", "kind": "sibling-replacement", "source": "test"},
                  {"id": "prefix", "kind": "prefix", "source": "test"},
                  {"id": "sql", "kind": "sql-backward-compatible", "database": "PostgreSQL", "source": "test"},
                  {"id": "seed-once", "kind": "initial-installation-binding", "source": "test"},
                  {"id": "kinds", "kind": "kinds-per-level", "source": "test"}]}


def pack_workspace(root: Path) -> Path:
    """workspace() plus UsrSib, a domain depending on UsrPkg only: an Account layer beside UsrDomain's (siblings) adding
    ExtNote, ExtThing and the excused ExtLegacy (no prefix), FixData (no prefix, not backward compatible, GETDATE()), its
    MSSQL variant UsrFixMs, UsrSeed (a lookup binding installed once), UsrRecalc (a process with a script task)."""
    from creatio_schemas import DataBinding, ProcessSchema
    from creatio_schemas.sqlscript import SqlScript
    ws = workspace(root)
    sib = add_package(ws, "UsrSib", ["UsrPkg"])
    layer = EntitySchema.create_replacing(sib, "Account")
    layer.add_column("ExtNote", "ShortText", "Note")
    layer.save()
    for name in ("ExtThing", "ExtLegacy"):
        EntitySchema.create(sib, name, name).save()
    SqlScript.create(sib, "FixData", "update \"UsrOrder\" set \"ModifiedOn\" = GETDATE();\n").save()
    SqlScript.create(sib, "UsrFixMs", "update UsrOrder set ModifiedOn = GETDATE();\n", engine="mssql").save()
    DataBinding.create(sib, "UsrSeed", "UsrOrderStatus", ["Id"], [])
    desc = sib / "Data" / "UsrSeed" / "descriptor.json"
    desc.write_bytes(desc.read_bytes().replace(b'"InstallType": 0', b'"InstallType": 1'))
    process = ProcessSchema.create(sib, "UsrRecalc", "Recalc")
    process.add_element("script", "ScriptTask1")
    process.save()
    return ws


def test_rules_pack_siblings_prefix_sql_bindings_kinds_per_level():
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        text, code = arch_check(ws, Config(PACK))
        assert code == 1, text
        rules = sorted(ln for ln in text.splitlines() if ln.startswith("rule "))
        assert rules == sorted([
            "rule siblings: UsrDomain/Account -> UsrSib/Account via replaces [declared] fix: add DependsOn UsrDomain to UsrSib (or UsrSib to UsrDomain), or merge the layers (describe.py merge-plan)",
            "rule prefix: UsrSib/Account.ExtNote -> Usr via column [declared] fix: rename to UsrExtNote, or add an exception with its why",
            "rule prefix: UsrSib/ExtThing -> Usr via schema [declared] fix: rename to UsrExtThing, or add an exception with its why",
            "rule prefix: UsrSib/FixData -> Usr via sql [declared] fix: rename to UsrFixData, or add an exception with its why",
            "rule sql: UsrSib/FixData -> BackwardCompatibilityConfirmed via sql-backward-compatible [declared] fix: mark the script Backward compatible",
            "rule sql: UsrSib/FixData -> 'GETDATE()' via mssql-only-sql [declared] fix: line 1: rewrite 'GETDATE()' for PostgreSQL",
            "rule seed-once: UsrSib/UsrSeed -> InstallType 1 via binding [declared] fix: install it with the package (InstallType 0), or Update / InstallIfNotExists by intent",
            "rule kinds: UsrSib/FixData -> level 4 via sql [declared] fix: a sql belongs to level 2: move it there",
            "rule kinds: UsrSib/UsrFixMs -> level 4 via sql [declared] fix: a sql belongs to level 2: move it there",
            "rule kinds: UsrSib/UsrRecalc -> level 4 via process-script [declared] fix: a process-script belongs to level 3 or 5: move it there",
            "rule kinds: UsrSib/UsrSeed -> level 4 via data [declared] fix: a data belongs to level 2: move it there",
        ]), "\n".join(rules)
        # the scope and the database: a rule's `packages` narrows it; without PostgreSQL the SQL rule says nothing
        narrow = dict(PACK, rules=[dict(PACK["rules"][1], packages=["UsrDomain"]), dict(PACK["rules"][2], database="MSSQL")])
        text, _ = arch_check(ws, Config(narrow))
        assert not [ln for ln in text.splitlines() if ln.startswith("rule prefix") or ln.startswith("rule sql")], text
        project = Path(tmp) / "project.json"
        project.write_text(json.dumps({"environment": {"database": "PostgreSQL"}}), encoding="utf-8")
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(dict(PACK, rules=[{"id": "sql", "kind": "sql-backward-compatible"}])), encoding="utf-8")
        text, _ = arch_check(ws, config)
        assert "rule sql: UsrSib/FixData -> BackwardCompatibilityConfirmed via sql-backward-compatible" in text, text
        try:
            arch_check(ws, Config(dict(PACK, prefix=None, rules=[{"id": "p", "kind": "prefix"}])))
            raise AssertionError("a prefix rule without a prefix must be refused")
        except ValueError as e:
            assert "rule p: prefix needs 'prefix'" in str(e), e


def test_a_binding_that_registers_a_page_or_a_process_belongs_to_level_4():
    from creatio_schemas import DataBinding
    objects = ("SysModule", "VwProcessLibInFolder", "ProcessInModules", "SysSchemaAdminUnitRight", "SysProcessSchemaOperationRight", "Desktop", "SysImage")
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        for name in objects:
            DataBinding.create(ws / "UsrSib", f"UsrOf{name}", "UsrOrderStatus", ["Id"], [])
            desc = ws / "UsrSib" / "Data" / f"UsrOf{name}" / "descriptor.json"
            desc.write_bytes(desc.read_bytes().replace(b'"UsrOrderStatus"', f'"{name}"'.encode()))
        above = Config(dict(PACK, rules=[PACK["rules"][4]]))
        below = Config(dict(PACK, levels=[{"level": 1, "package": "UsrModel"}, {"level": 2, "packages": ["UsrSib"]}], rules=[PACK["rules"][4]]))
        for config, wrong in ((above, {"SysImage"}), (below, set(objects) - {"SysImage"})):
            text, _ = arch_check(ws, config)
            assert {name for name in objects if f"rule kinds: UsrSib/UsrOf{name} -> " in text} == wrong, text


def test_prefix_checks_a_binding_only_when_its_object_carries_the_prefix():
    from creatio_schemas import DataBinding
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        DataBinding.create(ws / "UsrSib", "ExtAccountSeed", "Account", ["Id"], [])  # a platform object: exempt
        DataBinding.create(ws / "UsrSib", "ExtStatusSeed", "UsrOrderStatus", ["Id"], [])  # a Usr object: flagged
        text, _ = arch_check(ws, Config(dict(PACK, rules=[PACK["rules"][1]])))
        found = sorted(ln.split(" [")[0] for ln in text.splitlines() if ln.startswith("rule prefix") and "via binding" in ln)
        assert found == ["rule prefix: UsrSib/ExtStatusSeed -> Usr via binding"], text


def test_baseline_grandfathers_the_old_refuses_the_new_and_only_shrinks():
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(PACK), encoding="utf-8")
        text, code = arch_check(ws, config, baseline=True)
        baseline = json.loads((Path(tmp) / "arch-baseline.json").read_text("utf-8"))["violations"]
        total = len(baseline)
        assert code == 0 and total == 15 and f"baseline arch-baseline.json: {total} violation(s)" in text, text  # 11 rules + 4 level-1
        assert {"rule": "prefix", "source": "UsrSib/ExtThing", "target": "Usr"} in baseline
        report = json.loads(arch_check(ws, config, as_json=True)[0])
        assert report["status"] == "ok" and report["violations"] == [] and report["grandfathered"] == total, report
        assert report["counts"]["prefix"] == 3 and report["counts"]["kinds"] == 4 and report["counts"]["level-1"] == 4, report["counts"]
        # a new violation is refused while the old ones stay grandfathered
        EntitySchema.create(ws / "UsrSib", "ExtNew", "New").save()
        text, code = arch_check(ws, config)
        assert code == 1 and "rule prefix: UsrSib/ExtNew -> Usr via schema" in text and "ExtThing" not in text, text
        assert text.splitlines()[-1].endswith(f"; 1 rule violation(s); {total} grandfathered (arch-baseline.json)"), text
        assert arch_problems(ws, config) == [ln for ln in (f"arch: {x}" for x in text.splitlines()) if ln.startswith(("arch: object ", "arch: columns ", "arch: rule "))]
        # the ratchet: a fixed violation leaves the baseline, a new one never enters it
        shutil.rmtree(ws / "UsrSib" / "SqlScripts" / "FixData")
        text, code = arch_check(ws, config, baseline=True)
        after = json.loads((Path(tmp) / "arch-baseline.json").read_text("utf-8"))["violations"]
        assert len(after) == total - 4 and f"baseline arch-baseline.json: {total - 4} violation(s), 4 gone" in text, text
        assert code == 1 and not any(v["source"] == "UsrSib/ExtNew" for v in after), after
        result = subprocess.run([sys.executable, str(HERE.parent / "describe.py"), "arch-check", str(ws), "--config", str(config),
                                 "--baseline", "write", "--json"], capture_output=True, text=True)
        assert result.returncode == 1 and [v["source"] for v in json.loads(result.stdout)["violations"]] == ["UsrSib/ExtNew"] * 2, result


def _blocked_rules(ws: Path, config: Path) -> set[str]:
    return {v["rule"] for v in json.loads(arch_check(ws, config, as_json=True)[0])["violations"]}


def test_gate_blocks_a_new_violation_of_every_rule_kind_beside_the_same_kind_in_the_baseline():
    from creatio_schemas import DataBinding, ProcessSchema
    from creatio_schemas.sqlscript import SqlScript
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(PACK), encoding="utf-8")
        arch_check(ws, config, baseline=True)
        assert _blocked_rules(ws, config) == set()
        EntitySchema.create(ws / "UsrSib", "ExtMore", "More").save()  # prefix, kinds-per-level are not touched
        assert _blocked_rules(ws, config) == {"prefix", "level-1"}
        SqlScript.create(ws / "UsrSib", "UsrMore", "update \"UsrOrder\" set \"ModifiedOn\" = GETDATE();\n").save()
        assert {"sql", "kinds"} <= _blocked_rules(ws, config)
        DataBinding.create(ws / "UsrSib", "UsrSeedMore", "UsrOrderStatus", ["Id"], [])
        desc = ws / "UsrSib" / "Data" / "UsrSeedMore" / "descriptor.json"
        desc.write_bytes(desc.read_bytes().replace(b'"InstallType": 0', b'"InstallType": 1'))
        assert "seed-once" in _blocked_rules(ws, config)
        process = ProcessSchema.create(ws / "UsrSib", "UsrRecalcMore", "RecalcMore")
        process.add_element("script", "ScriptTask1")
        process.save()
        assert "kinds" in _blocked_rules(ws, config)
        # siblings: another package replacing Account beside the grandfathered pair
        other = add_package(ws, "UsrSib2", ["UsrPkg"])
        layer = EntitySchema.create_replacing(other, "Account")
        layer.add_column("UsrSib2Note", "ShortText", "Note")
        layer.save()
        d = json.loads(config.read_text("utf-8"))
        d["levels"][1]["packages"].append("UsrSib2")
        config.write_text(json.dumps(d), encoding="utf-8")  # the config hash changes, the baseline rows do not
        assert "siblings" in _blocked_rules(ws, config)
        # a cycle: two packages that depend on each other
        add_package(ws, "UsrCycA", ["UsrCycB"])
        add_package(ws, "UsrCycB", ["UsrCycA"])
        assert "cycle" in _blocked_rules(ws, config)


def test_gate_ratchet_blocks_a_violation_removed_and_added_again():
    from creatio_schemas.sqlscript import SqlScript
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(PACK), encoding="utf-8")
        arch_check(ws, config, baseline=True)
        shutil.rmtree(ws / "UsrSib" / "SqlScripts" / "FixData")
        arch_check(ws, config, baseline=True)  # the fixed violation leaves the baseline
        assert _blocked_rules(ws, config) == set()
        SqlScript.create(ws / "UsrSib", "FixData", "update \"UsrOrder\" set \"ModifiedOn\" = GETDATE();\n").save()
        assert {"prefix", "sql", "kinds"} <= _blocked_rules(ws, config)


def test_gate_reports_a_hand_edited_baseline_and_never_adopts_it():
    with tempfile.TemporaryDirectory() as tmp:
        ws = pack_workspace(Path(tmp))
        config = Path(tmp) / "architecture.json"
        config.write_text(json.dumps(PACK), encoding="utf-8")
        arch_check(ws, config, baseline=True)
        EntitySchema.create(ws / "UsrSib", "ExtNew", "New").save()
        assert _blocked_rules(ws, config) == {"prefix", "level-1"}
        path = Path(tmp) / "arch-baseline.json"
        data = json.loads(path.read_text("utf-8"))
        data["violations"].append({"rule": "prefix", "source": "UsrSib/ExtNew", "target": "Usr"})
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")  # the new violation written in by hand
        text, code = arch_check(ws, config)
        assert code == 1 and "rule baseline: arch-baseline.json -> edited" in text, text
        assert "baseline" in _blocked_rules(ws, config)
        try:
            arch_check(ws, config, baseline=True)  # --baseline write does not turn the hand edit into a ratchet
            raise AssertionError("a hand-edited baseline must not be rewritten")
        except ValueError as e:
            assert "edited by hand" in str(e), e


@needs("git")
def test_gate_gives_one_verdict_through_describe_precommit_and_the_pipeline():
    with tempfile.TemporaryDirectory() as tmp, patch("creatio_schemas.describe.review._git", return_value=""):
        root = Path(tmp)
        ws = pack_workspace(root)
        config = root / "architecture.json"
        config.write_text(json.dumps(PACK), encoding="utf-8")
        pipeline = HERE.parents[3].parent / "ci-cd" / "pipeline.py"
        cli = [sys.executable, str(HERE.parent / "describe.py"), "arch-check", str(ws), "--config", str(config), "--json"]

        def verdicts() -> tuple:
            described = subprocess.run(cli, capture_output=True, text=True)
            piped = subprocess.run([sys.executable, str(pipeline), "check", str(ws), "--architecture", str(config)],
                                   capture_output=True, text=True, cwd=str(root))
            via_pipeline = sorted(ln for ln in piped.stdout.splitlines() if ln.startswith("arch: "))
            return (described.returncode, piped.returncode, sorted(precommit(root)), via_pipeline)

        code_cli, code_pipe, via_precommit, via_pipeline = verdicts()
        assert code_cli == code_pipe == 1 and via_precommit and via_precommit == via_pipeline, (verdicts(),)
        arch_check(ws, config, baseline=True)
        assert verdicts() == (0, 0, [], [])
        EntitySchema.create(ws / "UsrSib", "ExtNew", "New").save()
        code_cli, code_pipe, via_precommit, via_pipeline = verdicts()
        assert code_cli == code_pipe == 1 and len(via_precommit) == 2 and via_precommit == via_pipeline, via_precommit


def test_split_stops_on_candidate_cycle_preserves_fb2_literal_and_keeps_caption_override():
    """S77-T04: M7 (configured cycle), M2 (package UId inside E12.FB2 literal), M14 (inherited caption override in any culture)."""
    from creatio_schemas.entity.hierarchy import base_from_workspace, save_base

    # M7: UsrChild defines UsrOrder (level 2), new level 1 UsrBase configured with dependsOn = [UsrChild]
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "packages"
        child = ws / "UsrChild"
        (child / "Schemas").mkdir(parents=True)
        u_child = "5d2a1c3e-0000-4000-8000-000000000002"
        (child / "descriptor.json").write_text(json.dumps({"Descriptor": {
            "UId": u_child, "Name": "UsrChild", "Maintainer": "Customer", "DependsOn": [],
        }}), encoding="utf-8")
        EntitySchema.create(child, "UsrOrder", "Order").save()
        cfg = Config({"levels": [{"level": 1, "package": "UsrBase", "dependsOn": ["UsrChild"]},
                                 {"level": 2, "packages": ["UsrChild"]}]})
        for apply in (False, True):
            text, code = arch_split(ws, cfg, apply=apply)
            assert code == 1 and "cycle: UsrBase -> UsrChild -> UsrBase" in text, text
            assert not (ws / "UsrBase").exists()

    # M2: moving a definition rewrites B6/A5 only, never E12.FB2 holding the old package UId
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "packages"
        base = ws / "UsrBase"
        child = ws / "UsrChild"
        u_base, u_child = "5d2a1c3e-0000-4000-8000-000000000001", "5d2a1c3e-0000-4000-8000-000000000002"
        for pkg, name, uid, deps in ((base, "UsrBase", u_base, []), (child, "UsrChild", u_child, [{"Name": "UsrBase", "UId": u_base}])):
            (pkg / "Schemas").mkdir(parents=True)
            (pkg / "descriptor.json").write_text(json.dumps({"Descriptor": {
                "UId": uid, "Name": name, "Maintainer": "Customer", "DependsOn": deps,
            }}), encoding="utf-8")
        order = EntitySchema.create(child, "UsrOrder", "Order")
        order.add_column("UsrCode", "ShortText", "Code", default=u_child)
        order.save()
        cfg = Config({"levels": [{"level": 1, "package": "UsrBase"}, {"level": 2, "packages": ["UsrChild"]}]})
        text, code = arch_split(ws, cfg, apply=True)
        assert code == 0, text
        moved = EntitySchema(base, "UsrOrder")
        assert moved.delta.value("MetaData.Schema.B6") == u_base
        assert moved.column("UsrCode")["E12"]["FB2"] == u_child

    # M14: domain layer overriding an inherited column's caption is kept (not deleted) on split
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "packages"
        base = ws / "UsrBase"
        child = ws / "UsrChild"
        u_base, u_child = "5d2a1c3e-0000-4000-8000-000000000001", "5d2a1c3e-0000-4000-8000-000000000002"
        for pkg, name, uid, deps in ((base, "UsrBase", u_base, []), (child, "UsrChild", u_child, [{"Name": "UsrBase", "UId": u_base}])):
            (pkg / "Schemas").mkdir(parents=True)
            (pkg / "descriptor.json").write_text(json.dumps({"Descriptor": {
                "UId": uid, "Name": name, "Maintainer": "Customer", "DependsOn": deps,
            }}), encoding="utf-8")
        order = EntitySchema.create(base, "UsrOrder", "Order")
        order.add_column("UsrCode", "ShortText", "UsrCode")
        order.save()
        save_base(child, base_from_workspace(ws, "UsrOrder", "UsrChild"))
        rep = EntitySchema.create_replacing(child, "UsrOrder")
        rep.add_column("UsrNote", "ShortText", "Note")
        rep.resources.set("Columns.UsrCode.Caption", "UsrChild", ["en-US"])
        rep.resources.set("Columns.UsrCode.Caption", "UsrChildDe", ["de-DE"])
        rep.save()
        cfg = Config({"levels": [{"level": 1, "package": "UsrBase"}, {"level": 2, "packages": ["UsrChild"]}]})
        text, code = arch_split(ws, cfg, apply=True)
        assert code == 0 and "resource key(s) of its own" in text, text
        kept = EntitySchema(child, "UsrOrder")
        assert kept.resources.get("Columns.UsrCode.Caption", "en-US") == "UsrChild"
        assert kept.resources.get("Columns.UsrCode.Caption", "de-DE") == "UsrChildDe"
        assert "UsrNote" in {c["A2"] for c in EntitySchema(base, "UsrOrder").own_columns()}


def test_split_review_1_marker_cs_boilerplate_and_preexisting_cycle():
    """S77-T04 review 1: A2 (localized EventsProcessSchema.Caption), B1 (marker + write-before-delete), B2 (non-empty .cs), B4 (pre-existing cycle note)."""
    import creatio_schemas.describe.architecture as arch_mod
    from creatio_schemas.entity.hierarchy import base_from_workspace, save_base
    from creatio_schemas.integrity import IN_PROGRESS_MARKER

    u_m, u_c, u_a, u_b = (f"5d2a1c3e-0000-4000-8000-00000000000{n}" for n in range(1, 5))

    # B1: UsrModel sorts after UsrChild; fault during write leaves marker, keeps source intact, blocks retry
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "packages"
        for name, uid, deps in (("UsrModel", u_m, []), ("UsrChild", u_c, [{"Name": "UsrModel", "UId": u_m}])):
            (ws / name / "Schemas").mkdir(parents=True)
            (ws / name / "descriptor.json").write_text(json.dumps({"Descriptor": {
                "UId": uid, "Name": name, "Maintainer": "Customer", "DependsOn": deps,
            }}), encoding="utf-8")
        EntitySchema.create(ws / "UsrChild", "UsrOrder", "Order").save()
        cfg = Config({"levels": [{"level": 1, "package": "UsrModel"}, {"level": 2, "packages": ["UsrChild"]}]})
        with patch.object(arch_mod, "sync_package_writes", side_effect=OSError("disk full")):
            try:
                arch_split(ws, cfg, apply=True)
            except OSError:
                pass
            else:
                raise AssertionError("expected injected OSError")
        assert (Path(tmp) / IN_PROGRESS_MARKER).is_file()
        assert (ws / "UsrChild" / "Schemas" / "UsrOrder").is_dir()
        t_retry, c_retry = arch_split(ws, cfg, apply=True)
        assert c_retry == 1 and "go back in git" in t_retry and IN_PROGRESS_MARKER in t_retry, t_retry

    # A2 + B2 + B4: localized EventsProcessSchema.Caption does not retain empty layer; non-empty .cs DOES retain it; pre-existing unrelated cycle is noted
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "packages"
        for name, uid, deps in (
            ("UsrBase", u_m, []),
            ("UsrChild", u_c, [{"Name": "UsrBase", "UId": u_m}]),
            ("UsrCycA", u_a, [{"Name": "UsrCycB", "UId": u_b}]),
            ("UsrCycB", u_b, [{"Name": "UsrCycA", "UId": u_a}]),
        ):
            (ws / name / "Schemas").mkdir(parents=True)
            (ws / name / "descriptor.json").write_text(json.dumps({"Descriptor": {
                "UId": uid, "Name": name, "Maintainer": "Customer", "DependsOn": deps,
            }}), encoding="utf-8")
        EntitySchema.create(ws / "UsrBase", "UsrOrder", "Order").save()
        EntitySchema.create(ws / "UsrBase", "UsrItem", "Item").save()
        for obj in ("UsrOrder", "UsrItem"):
            save_base(ws / "UsrChild", base_from_workspace(ws, obj, "UsrChild"))
            rep = EntitySchema.create_replacing(ws / "UsrChild", obj)
            rep.add_column("UsrNote", "ShortText", "Note")
            rep.resources.set("EventsProcessSchema.Caption", "Prozess", ["de-DE"])
            rep.save()
        (ws / "UsrChild" / "Schemas" / "UsrItem" / "UsrItem.cs").write_text("public class UsrItem { int X => 1; }\n", encoding="utf-8")
        cfg = Config({"levels": [{"level": 1, "package": "UsrBase"}, {"level": 2, "packages": ["UsrChild"]}]})
        text, code = arch_split(ws, cfg, apply=True)
        assert code == 0 and "note    cycle   pre-existing dependency cycle:" in text, text
        assert not (ws / "UsrChild" / "Schemas" / "UsrOrder").exists()  # localized boilerplate caption did not keep empty layer
        assert (ws / "UsrChild" / "Schemas" / "UsrItem").is_dir()  # non-empty .cs kept the domain layer
        assert (ws / "UsrChild" / "Schemas" / "UsrItem" / "UsrItem.cs").read_text(encoding="utf-8").startswith("public class UsrItem")


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                if not getattr(fn, "skipped", False):
                    print("ok", name)
            except Exception as e:  # noqa: BLE001
                failed += 1
                import traceback
                traceback.print_exc()
                print("FAIL", name, e)
    sys.exit(1 if failed else 0)
