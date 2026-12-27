"""The publisher chooses call syntax and preview boundaries."""

from crt_ep.application.knowledge.queries import Fact, Facts, Guide, Overview, Page, Selection
from crt_ep.application.knowledge.recipes import Recipe
from crt_ep.interfaces.text import knowledge as text


def call(action, args):
    return args if action is None else action if args is None else f"{action}[{args}]"


def cut(action, text):
    return f"<{action}>{text}</{action}>"


ORDER = Recipe("UsrOrder", "Order", "SQL", "", "UsrOrder.sql", "")
HEADER = "# Order\narea: SQL\nfile: UsrOrder.sql\n" + "-" * 70 + "\n"
NEXT = "\n\nnext: style[guide=<guide>] before writing code. Use 'csharp' for C# and 'frontend' for client code."


def test_publisher():
    selection = Selection(ORDER.id, ORDER, [], content="Order\nTrap", traps="Trap\nGap", size=1)
    single = Page("order", "", 8, 0, 1, [ORDER], selection)
    body = HEADER + """Order
Trap

Gap

code: 1 lines - get['UsrOrder', part="code"]"""
    assert text.search(single, call, cut) == '1 recipe for "order": [SQL] UsrOrder\n\n<get>' + body + "</get>" + NEXT
    assert text.get(selection, call) == body + NEXT
    missing = Selection(ORDER.id, ORDER, [], part="traps")
    assert text.get(missing, call) == HEADER + "(this recipe has no traps part)" + NEXT
    for offset, more in [(0, "showing 1 of 2; next: search[query, offset=1]\n"), (1, "")]:
        page = Page("order", "", 8, offset, 2, [ORDER], None)
        assert text.search(page, call, cut) == ("<search>UsrOrder [SQL] Order\n" + more
                                               + "Use get[<id>] to read the full recipe with its code.</search>")
    assert text.api("Order", [(ORDER, 2)], call) == (
        'Recipes using "Order":\n\n[SQL] UsrOrder   (2 mention(s))\n    Order\n\nUse get[<id>] to read one.')
    next_section = "\n\nnext: style[guide='csharp', section=<heading>]"
    assert text.style(Guide("csharp", "1", "Order ", True, True), call, cut) == "<style>Order</style>" + next_section
    assert text.style(Guide("csharp", "", "", True, False), call, cut) == next_section


def test_overview():
    areas = {"Mobile": {"(root)": 1, "Data": 2}}
    lines = text.overview(Overview("dev", 3, areas, []), call).split("\n")
    assert lines[:-1] == [
        "Creatio knowledge base at dev", "3 recipes.",
        "Before writing Creatio code, search with search[] and read the full example with get[<id>].",
        "Read style[] before writing or reviewing code. Use guide='csharp' for C# and guide='frontend' for client code.",
        "For Clio, search[query, area='Clio'] finds block skills and command references. get['execute-sql-script'] shows syntax, options and examples. "
        "get['clio-sql-and-data'] shows workflows and verified traps.",
        "", "Mobile (3)", "     1  (root)", "     2  Data", ""]
    assert lines[-1].startswith("Areas: ClassicUI (Creatio 7.x pages")
    unread = text.overview(Overview("dev", 3, areas, ["UsrOrder.sql: locked", "UsrLead.ts: not UTF-8"]), call).split("\n")
    assert unread == [*lines[:2], "2 more could not be read:", "   UsrOrder.sql: locked", "   UsrLead.ts: not UTF-8", *lines[2:]]


def test_a_whole_recipe_and_a_long_hit():
    recipe = Recipe("UsrOrder", "Order", "SQL", "Views", "UsrOrder.sql", "x" * 170 + ". Second")
    header = HEADER.replace("area: SQL", "area: SQL / Views")
    assert text.get(Selection("UsrOrder", recipe, [], True, "select 1", part="all"), call, cut) == header + "select 1" + NEXT
    assert text.get(Selection("UsrOrder", recipe, [], True, "", part="all"), call, cut) == header.rstrip() + NEXT  # an empty file, not a part that is not there
    assert text.search(Page("order", "", 8, 0, 2, [recipe], None), call).splitlines()[0] == "UsrOrder [SQL] " + "x" * 160
    recipe = Recipe("UsrOrder", "Order", "SQL", "", "UsrOrder.sql", "First. Second")
    assert text.search(Page("order", "", 8, 0, 2, [recipe], None), call).splitlines()[0] == "UsrOrder [SQL] First"


def test_refusals():
    twin = Recipe("js/UsrOrder", "Order", "Mobile", "", "UsrOrder.ts", "")
    assert text.get(Selection("UsrOrder", None, [ORDER, twin]), call) == (
        '"UsrOrder" exists in more than one area. Pick one:\n\n[SQL] UsrOrder\n[Mobile] js/UsrOrder\n'
        "try: get['UsrOrder']")
    assert text.get(Selection("UsrLead", None, []), call) == (
        """No recipe with id "UsrLead". Use search to find the right id.\ntry: search['UsrLead']""")
    assert text.get(Selection("js/UsrLead", None, []), call).endswith("try: search['UsrLead']")
    assert text.search(Page("", "", 8, 0, 0, [], None), call).endswith("try: search['lookup']")
    error = "part must be one of summary, code, traps, all"
    assert text.get(Selection("UsrOrder", ORDER, [], error=error), call) == (
        """error: part must be one of summary, code, traps, all\ntry: get['UsrOrder', part="code"]""")
    assert text.search(Page("lead", "SQL", 8, 0, 0, [], None), call) == (
        'No recipe matched "lead" in area SQL.\nTry fewer or more general words, or call overview to see what exists.\n'
        "try: search['lead']")
    assert text.api("Lead", [], call) == (
        'No recipe mentions "Lead". It may be spelled differently - try search with a description instead.')
    assert text.style(Guide("unknown", "", None, False, False), call) == (
        "No unknown guide next to the knowledge base (csharp = CREATIO_CODE_STYLE.md, frontend = CREATIO_FRONTEND_CODE_STYLE.md).\n"
        "try: style[guide='csharp']")
    assert text.style(Guide("csharp", "5", "", False, True), call) == (
        """No section matches "5".\ntry: style[guide='csharp']""")


def test_facts():
    record = dict(id="P-1", status="dev", statement="Order", detail="x" * 398 + " y z")
    prefix = "P-1 [dev] Order " + "x" * 398
    assert text.facts(Facts([record], False)) == prefix + " ..."
    assert text.facts(Facts([record], True)) == prefix + " y z"
    record["detail"] = record["detail"][:400]
    assert text.facts(Facts([record], False)) == prefix + " y"
    assert text.facts(Facts([], False)) == "No facts matched."
    assert text.get(Fact("P-1", None), call) == "No fact with id P-1.\ntry: facts['ledger']"
    assert text.evidence(Fact("P-1", None)) == "No fact with id P-1."
    record = dict(id="P-1", card="S1-T01")
    assert text.evidence(Fact("P-1", record)) == "P-1 has no local evidence card."
    fact = Fact("P-1", record, "UsrOrder.md")
    assert text.evidence(fact) == "P-1 evidence card S1-T01 contains no explicit reference to the fact."
    assert text.get(fact, call) == '{"id": "P-1", "card": "S1-T01", "evidencePath": "UsrOrder.md"}'


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
