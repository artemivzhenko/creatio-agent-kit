"""In-memory knowledge queries."""

from crt_ep.application.knowledge import queries as q
from crt_ep.application.knowledge.recipes import recipe_part
from crt_ep.application.ports.knowledge import RecipeFile


class Memory:
    revision = 1

    def version(self):
        return self.revision, 0.0

    def place(self):
        return "dev"

    def files(self):
        yield RecipeFile("ClassicUI", "code/js", "code/js/UsrOrder.js", "// --- Shipment ---\n// Trap: one\nsave()")
        yield RecipeFile("Mobile", "code/ts", "code/ts/UsrOrder.ts", "// --- Contact ---\nshipment shipment shipment")
        yield RecipeFile("Backend", "code/cs", "code/cs/UsrContact.cs", "/// <summary>\n/// Contact.\n/// </summary>\nrun()")
        yield RecipeFile("SQL", "code/sql", "code/sql/UsrCase.sql", f"-- Case {self.revision}\nselect 1")
        yield RecipeFile("Clio", "no-code", "no-code/UsrCase/SKILL.md", "# Case\n\nDetails")
        yield RecipeFile("Clio", "no-code", "no-code/tools/UsrOrder/README.md", "# Order")
        yield RecipeFile("Clio", "no-code", "no-code/README.md", "# Guide")
        yield RecipeFile("Mobile", "code/ts", "code/ts/UsrShipment.ts", None, "unreadable")
        yield RecipeFile("Mobile", "code/ts", "code/ts/UsrLead.ts", "run()")

    def records(self):
        return [dict(id="P-1", objects=["Account"], kinds=["Object"], scope={"platform": ["8.3"]},
                     statement="Order", detail=str(self.revision), card="S1-T01")]

    def evidence_path(self, card):
        return "dev/tasks/UsrOrder.md"

    def evidence_text(self, path):
        return "P-1.2\n\nP-1 found\n\nN-P-1"

    def guide(self, name):
        return None


def test_recipes():
    source = Memory()
    kb = q.KnowledgeBase(source)
    recipes, skipped = kb.inventory()
    assert kb.inventory()[0] is recipes
    assert skipped == ["code/ts/UsrShipment.ts: unreadable",
                       "code/ts/UsrLead.ts: no header block, title derived from filename"]
    assert q.overview(kb).unreadable == ["code/ts/UsrShipment.ts: unreadable"]
    assert q.get(kb, "UsrLead").recipe.title == "Usr lead"
    assert q.get(kb, "UsrOrder").recipe is None and len(q.get(kb, "UsrOrder").twins) == 3
    js = q.get(kb, "js/UsrOrder").recipe
    assert js.title == "Shipment" and q.get(kb, "ts/UsrOrder").recipe.title == "Contact"
    assert recipe_part(js, "traps") == "Trap: one" and recipe_part(js, "code") == "save()"
    assert q.get(kb, "UsrContact").recipe.title == "Contact"
    assert q.get(kb, "sql/UsrCase").recipe.title == "Case 1"
    assert q.get(kb, "no-code/UsrCase").recipe.description == "Details"
    assert q.get(kb, "tools/UsrOrder").recipe.area == "Tools" and q.get(kb, "no-code/README").recipe.title == "Guide"
    assert q.search(kb, "shipment").recipes[0] is js
    assert q.search(kb, "", "SQL", 0, 500).single.recipe.title == "Case 1"
    source.revision += 1
    assert q.search(kb, "", "sql").single.recipe.title == "Case 2"
    assert recipes["sql/UsrCase"].title == "Case 1"


def test_facts():
    source = Memory()
    kb = q.KnowledgeBase(source)
    assert q.facts(kb, "order", "account", "object", "8.3").records == source.records()
    assert q.facts(kb, "order", "ACCOUNT").records == source.records()
    for filters in [("Contact", "", ""), ("", "Page", ""), ("", "", "8")]:
        assert q.facts(kb, "order", *filters).records == []
    assert q.evidence(kb, "p-1").paragraphs == ("P-1 found",)
    source.revision += 1
    assert q.facts(kb, "P-1") == q.Facts(source.records(), True)
    assert q.evidence(kb, "P-2").record is None


def test_pages_and_symbols():
    source = Memory()
    source.files = lambda: (RecipeFile("Mobile", "code", f"code/UsrOrder{i}.ts",
                                       "// --- Order ---\n" + "crt.OpenLookupPageRequest " * (i + 1)) for i in range(30))
    kb = q.KnowledgeBase(source)
    assert q.overview(kb).count == 30
    assert q.overview(kb).areas == {"Mobile": {"(root)": 30}}
    page = q.search(kb, "order", "mobile", 100)
    assert page.total == len(page.recipes) == 25
    assert q.search(kb, "order", limit=0, offset=-1).recipes == page.recipes[:1]
    assert q.search(kb, "order", offset=24).recipes == page.recipes[24:]
    assert not q.search(kb, "order", offset=25).recipes
    assert len(q.search(kb, "", "mobile", 100).recipes) == 25
    assert q.search(kb, "", "mobile", 100, 25).total == 30
    hits = q.api(kb, "LookupPage", 100)
    assert [count for _, count in hits] == list(range(30, 5, -1))
    assert q.api(kb, "LookupPage", 0) == hits[:1]
    source.files = lambda: iter([])
    source.revision += 1
    assert not q.api(kb, "LookupPage")


def test_ranking():
    source = Memory()
    source.files = lambda: [
        RecipeFile("Clio", "no-code", "no-code/UsrCase.md", "# Case\n\nshipment"),
        RecipeFile("Tools", "no-code", "no-code/UsrLead.md", "# Lead\n\nshipment"),
        RecipeFile("SQL", "code", "code/UsrOrder.sql", "-- Order\nshipment"),
    ]
    kb = q.KnowledgeBase(source)
    assert [r.area for r in q.search(kb, "shipment").recipes] == ["Tools", "Clio", "SQL"]
    source.revision += 1
    source.files = lambda: [
        RecipeFile("Mobile", "code", "code/UsrCase.ts", "// --- Shipment ---\nrun()"),
        RecipeFile("Mobile", "code", "code/UsrLead.ts", "// --- Lead ---\n// Shipment order\nrun()"),
        RecipeFile("Backend", "code", "code/UsrOrder.cs", "/// <summary>" + "Contact " * 20 + "\n/// </summary>"),
    ]
    assert q.get(kb, "UsrOrder").recipe.title == "Usr order"
    assert q.search(kb, "shipment order").recipes[0].id == "UsrCase"
    records = [dict(id=f"P-{i}", statement="Order", detail="order " * i) for i in range(12)]
    source.records = lambda: records
    assert q.facts(kb, "order").records == records[::-1][:10]


def test_selection():
    source = Memory()
    kb = q.KnowledgeBase(source)
    assert q.get(kb, " /js/UsrOrder ").recipe.id == "js/UsrOrder"
    assert q.get(kb, "Lead").recipe is None
    assert q.get(kb, "UsrLead", "code", True).whole
    assert q.get(kb, "UsrLead", "unknown").error == "part must be one of summary, code, traps, all"
    assert q.get(kb, "js/UsrOrder").size == 1
    assert q.get(kb, "no-code/README").size == 0
    assert q.get(kb, "no-code/README", "traps").content == ""
    assert q.get(kb, "js/UsrOrder").traps == "Trap: one" and q.get(kb, "js/UsrOrder", "traps").part == "traps"
    assert q.overview(kb).place == "dev" and q.facts(kb, " p-1 ").by_id
    assert q.get(kb, "p-1") == q.Fact("p-1", source.records()[0], "dev/tasks/UsrOrder.md")
    source.guide = lambda name: "# Order\n## 3. Case\n### 3.8 Order\nDetails\n### 3.9 Case\n## 4. Lead"
    assert q.style(kb).text == "## 3. Case\n## 4. Lead"
    assert q.style(kb, "  ") == q.Guide("csharp", "  ", q.style(kb).text, True, False)
    assert q.style(kb, "3.8.", detail=True) == q.Guide("csharp", "3.8.", "### 3.8 Order\nDetails", True, False)
    source.guide = lambda name: "# Order"
    assert q.style(kb).found and not q.style(kb).text
    assert not q.style(kb, "unknown").found


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
