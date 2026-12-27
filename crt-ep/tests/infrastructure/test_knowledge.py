"""Folder behavior and the original search checks."""

import json
import os
import tempfile
from pathlib import Path

from crt_ep.application.knowledge import queries as q
from crt_ep.application.knowledge.recipes import PARTS, recipe_part
from crt_ep.application.knowledge.words import tokenize
from crt_ep.infrastructure.knowledge.folder import Folder, default_root

SOURCE = Folder(default_root())
KB = q.KnowledgeBase(SOURCE)
RECIPES, SKIPPED = KB.inventory()


def guide_text(section="", guide="csharp"):
    return q.style(KB, section, guide, True).text


def test_folder():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "UsrPkg"
        area = root / "code/Frontend/Mobile"
        project = area / "template"
        project.mkdir(parents=True)
        (project / "package.json").write_bytes(b"{}")
        (project / "UsrOrder.ts").write_bytes(b"// --- Order ---")
        bad = area / "UsrLead.ts"
        bad.write_bytes(b"\xff")
        source = Folder(root)
        recipes, skipped = q.KnowledgeBase(source).inventory()
        assert not recipes and len(skipped) == 1 and "UsrLead.ts" in skipped[0]
        version = source.version()
        bad.write_bytes(b"// --- Lead ---")
        os.utime(bad, (version[1] + 5,) * 2)
        assert source.version() != version
        assert source.guide("csharp") is None
        assert source.evidence_path("S1-T01") is None
        for prefix in ("dev/tasks/done", "dev/tasks"):
            rel = prefix + "/S1-UsrOrder/T01-UsrCase.md"
            card = Path(tmp) / rel
            card.parent.mkdir(parents=True)
            card.write_text(rel, encoding="utf-8-sig")
            assert source.evidence_path("S1-T01") == rel
            assert source.evidence_text(rel) == rel
            assert source.guide("../" + rel) is None
        older = area / "UsrCase.ts"
        version = source.version()
        older.write_bytes(b"run()")
        os.utime(older, (version[1] - 60,) * 2)
        assert source.version() != version
        (root / "CREATIO_CODE_STYLE.md").write_bytes(b"# Order")
        assert source.guide(" CSharp ") == "# Order"
        ledger = root / "no-code/reference/facts.jsonl"
        ledger.parent.mkdir(parents=True)
        ledger.write_bytes(b'{"id":"P-1"}\n')
        assert source.records() == [{"id": "P-1"}]
        card.write_bytes(b"\xff")
        ledger.write_bytes(b'{"id":"P-1","card":"S1-T01"}')
        kb = q.KnowledgeBase(source)
        assert q.get(kb, "P-1").path == rel
        try:
            q.evidence(kb, "P-1")
        except UnicodeDecodeError:
            pass
        else:
            raise AssertionError("invalid evidence accepted")
        ledger.write_bytes(b"{}\nbroken")
        try:
            source.records()
        except json.JSONDecodeError:
            pass
        else:
            raise AssertionError("broken ledger accepted")


def top(query: str, area: str | None = None) -> str:
    return q.search(KB, query, area or "", limit=1).recipes[0].id


def test_tokenize_splits_dotted_and_camel_and_stems():
    toks = tokenize("crt.OpenLookupPageRequest pagination files")
    assert "crt.openlookuppagerequest" in toks
    assert "lookup" in toks and "page" in toks
    assert tokenize("pagination") == tokenize("paginate")
    assert tokenize("files") == tokenize("file")
    assert tokenize("Freedom UI") == []


def test_index_is_complete_and_headers_parse():
    assert len(RECIPES) >= 430
    assert RECIPES["Frontend/Mobile/HowToCreateMobileRequestHandlerModule"].title.startswith("How to create a Mobile SDK")
    assert not SKIPPED, SKIPPED


def test_ranking_on_known_queries():
    assert top("filter a lookup field", "ClassicUI") == "Frontend/ClassicUI/Fields/HowToFilterLookupField"
    assert top("EntitySchemaQuery pagination") == "Backend/C#/ESQ/HowToPaginateWithEntitySchemaQueryOptions"
    assert top("upload file freedom ui", "FreedomUI") == "Frontend/FreedomUI/HowToUploadAndShowFiles"
    # Area words are stopwords, so this must not surface the JS-library recipe.
    assert "Frontend/FreedomUI/HowToUploadAndShowFiles" in [r.id for r in q.search(KB, "upload file freedom ui", limit=2).recipes]
    assert top("event listener prevent save") == "Backend/C#/HowToPreventRecordSaveWithEventListener"
    assert top("mobile request handler module") == "Frontend/Mobile/HowToCreateMobileRequestHandlerModule"
    assert top("custom angular component remote module") == "Frontend/RemoteModule/HowToCreateCustomAngularViewElement"
    assert top("freedom ui request handler remote module scopes") == "Frontend/RemoteModule/HowToCreateRequestHandlerInRemoteModule"
    # Project template folders (package.json inside) are not indexed as recipes.
    assert not [r for r in RECIPES if "/template/" in r]


def test_clio_area_skills_and_reference():
    assert len([r for r in RECIPES.values() if r.area == "Clio" and r.topic == "reference"]) >= 250
    skill = q.get(KB, "clio-sql-and-data").recipe
    assert skill is not None and skill.id == "no-code/clio-sql-and-data" and skill.area == "Clio"
    assert skill.title == "clio: SQL and data" and skill.description.startswith("Read and change Creatio data")
    assert q.get(KB, "execute-sql-script").recipe.id == "no-code/reference/execute-sql-script"
    assert top("execute sql script", "Clio") == "no-code/reference/execute-sql-script"
    assert top("run sql script with clio") == "no-code/clio-sql-and-data"
    # Without an area filter a platform question is still answered by a platform recipe.
    assert top("upload file freedom ui").startswith("Backend/") or top("upload file freedom ui").startswith("Frontend/")


def test_tool_readmes_are_their_folders():
    assert q.get(KB, "tools/objects").recipe.id == "no-code/tools/objects"
    assert q.get(KB, "sqlscripts").recipe.id == "no-code/tools/sqlscripts"
    assert q.get(KB, "creatio_schemas").recipe.title == "creatio_schemas"
    assert q.get(KB, "no-code/README").recipe is not None  # the area's own README keeps its name
    for query, want in (("add a column to an object as package files", "tools/objects"), ("rename a schema", "tools/process"),
                    ("create a package sql script view", "tools/sqlscripts"), ("business rule required field page", "tools/rules")):
        ids = [r.id for r in q.search(KB, query, area="Tools", limit=3).recipes]
        assert any(i.endswith(want) for i in ids), (query, ids)
    assert q.get(KB, "tools/objects").recipe.area == "Tools" and "Tools" in q.overview(KB).areas and not [r for r in RECIPES.values() if r.area == "Clio" and r.topic == "tools"]
    # Unfiltered, the toolkit README comes first (they used to be damped as clio pages).
    for query, want in (("scaffold entity", "tools/scaffold"), ("data binding rows", "tools/data"), ("push package", "tools/push"),
                    ("describe schema", "tools/describe")):
        assert top(query).endswith(want), (query, top(query))


def test_get_tolerates_ext_and_bare_name_but_not_ambiguity():
    assert q.get(KB, "Backend/C#/HowToRunBackgroundTask.cs").recipe is not None
    assert q.get(KB, "HowToRunBackgroundTask").recipe is not None
    assert q.get(KB, "HowToFilterLookupField").recipe is None
    assert {r.area for r in q.get(KB, "HowToFilterLookupField").twins} == {"ClassicUI", "FreedomUI"}


def test_find_api_matches_bare_and_dotted():
    ids = [r.id for r, _ in q.api(KB, "OpenLookupPageRequest")]
    assert "Frontend/FreedomUI/Navigation/HowToOpenLookupPageAndCreateLinks" in ids


def test_code_style_whole_and_section():
    if not (SOURCE.root / "CREATIO_CODE_STYLE.md").is_file():
        return
    assert guide_text().startswith("# Creatio C# Code Style")
    assert guide_text("5").startswith("## 5. Logging")
    assert guide_text("review checklist").startswith("## 9.")
    assert guide_text("3.8").startswith("### 3.8 ") and "\n## " not in guide_text("3.8")  # gap line 11: one sub-section
    assert guide_text("3").startswith("## 3. ")
    assert guide_text("nonsense") == ""
    if (SOURCE.root / "CREATIO_FRONTEND_CODE_STYLE.md").is_file():
        assert guide_text(guide="frontend").startswith("# Creatio Front-End Code Style")
        assert guide_text("review checklist", "frontend").startswith("## ")
    assert guide_text(guide="cobol") is None


def test_a_recipe_comes_in_parts():
    assert PARTS == ("summary", "code", "traps", "all")
    # a .cs recipe: the `/// <summary>` block is the header, the rest is the code, no bullet opens with Trap / Verified
    cs = RECIPES["Backend/C#/API/HowToCreateCustomWebService"]
    summary, code = recipe_part(cs, "summary"), recipe_part(cs, "code")
    assert summary.startswith("Pattern: minimal Creatio custom web service") and "namespace" in summary.lower()
    assert "/// <summary>" not in code and "[ServiceContract]" in code and code.lstrip().startswith("using System;")
    assert recipe_part(cs, "all") == cs.source and recipe_part(cs, "traps") == ""
    assert len(summary) + len(code) < len(cs.source) + 50 and len(code) < len(cs.source)
    # a .js recipe: the traps are the header bullets that open with TRAP / VERIFIED / GAP, with their continuation lines
    js = RECIPES["Frontend/FreedomUI/Data/HowToLoadDataWithSdkModel"]
    traps = recipe_part(js, "traps").splitlines()
    assert traps[0] == "Traps:" and traps[1].startswith("- TRAP (8.x") and "primaryColumnValue" in traps[1] and any(l.startswith("- GAP") for l in traps)
    assert all(l.startswith("- ") or l.startswith("  ") or l == "Traps:" for l in traps), traps
    assert "viewConfigDiff" in recipe_part(js, "code") and "Traps:" not in recipe_part(js, "code")
    # a .md recipe: the text before the first `##`, the fenced blocks, the Traps section
    md = RECIPES["no-code/clio-sql-and-data"]
    assert recipe_part(md, "summary").startswith("# clio: SQL and data") and "## " not in recipe_part(md, "summary")
    assert recipe_part(md, "code").startswith("```bash") and recipe_part(md, "code").count("```") % 2 == 0
    assert recipe_part(md, "traps").startswith("## Traps (verified)") and "OData after a schema change" in recipe_part(md, "traps")
    assert len(recipe_part(md, "traps")) < len(md.source) / 3
    try:
        recipe_part(md, "nonsense")
    except ValueError as e:
        assert "summary, code, traps, all" in str(e)
    else:
        raise AssertionError("an unknown part")


def test_platform_facts_register_answers_a_platform_question():
    # S29-T01: the facts register wins a fact-shaped question and does not steal a recipe question
    assert top("process must be published") == "no-code/reference/platform-facts"
    assert top("IsChanged before push-pkg") == "no-code/reference/platform-facts"
    assert top("how to filter a lookup field").endswith("HowToFilterLookupField")
    facts = RECIPES["no-code/reference/platform-facts"]
    assert "P-A4" in facts.source and "## Not verified" in facts.source


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
