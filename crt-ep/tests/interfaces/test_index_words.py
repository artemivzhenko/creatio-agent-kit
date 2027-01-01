"""The words of the index, from values."""

import re
from pathlib import Path

from crt_ep.application.index.queries import Found, Hits, Line, Lookup, Lookups, Whereabouts
from crt_ep.application.ports.store import ObjectFact, Referrer
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.references import SchemaEdge
from crt_ep.interfaces.text import default_call, render
from crt_ep.interfaces.text.index import Place, edge_line, hits, lookups, package, page, statistics, whereabouts
from crt_ep.shared.errors import QueryError

ORDER, BINDING, VIEW = NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrRows"), NodeId("UsrFar", "SqlScripts", "UsrView")
PLACES = {"UsrPkg": Place("UsrShown", "C:\\ws\\packages\\UsrPkg"), "UsrFar": Place("UsrFar", "/ws/packages/UsrFar")}
LEGACY_NAMES = re.compile(
    r"\b(?:describe\.py|push\.py|scaffold\.py|creatio\.py|describe_package|describe_schema|describe_item|describe_brief|"
    r"list_lookups|search_recipes|get_recipe|get_code_style|kb_overview|schema_deps|schema_impact|"
    r"who_sets|who_reads_message|resolve_caption|merge_plan|page_audit|creatio-kb)\b"
)


def test_page():
    lines = [str(number) for number in range(5)]
    assert page(lines, default_call, 0) == lines and page(lines, default_call, 5) == lines and page([], default_call, 1, offset=3) == [] and page(lines, default_call) == lines
    assert page(lines, default_call, 2) == ["0", "1", "  ... 3 more; add limit=0 for all"] and page(lines, default_call, 2, "or ask") == ["0", "1", "  ... 3 more; add limit=0 for all; or ask"]
    assert page(lines, default_call, 2, paged=True) == ["0", "1", "  ... 3 more; next: offset=2; add limit=0 for all"]
    assert page(lines, default_call, 2, offset=2) == ["2", "3", "  ... 1 more; next: offset=4; add limit=0 for all"] and page(lines, default_call, 2, offset=4) == ["4"] and page(lines, default_call, 0, offset=3) == ["3", "4"]
    assert page(lines, default_call, 2, offset=9) == ["  (offset 9 is past the end: 5 lines)"]
    cli_call = lambda name, args: "--" + args.replace("=", " ") if name is None else f"crt-ep index {name} {args or ''}".strip()
    assert page(lines, cli_call, 2, paged=True) == ["0", "1", "  ... 3 more; next: --offset 2; add --limit 0 for all"]
    assert render("find", ["a", "b"], cut=lambda name, text: f"<{name}>{text}</{name}>") == "<find>a\nb</find>"
    assert statistics(None, "p.sqlite", cli_call) == ["p.sqlite: no store yet (the first crt-ep index index builds it)"]
    for wrong in ({"limit": -1}, {"offset": -1}):
        try:
            page(lines, default_call, **wrong)
        except QueryError:
            continue
        raise AssertionError(wrong)


def test_no_legacy_command_or_tool_names_outside_bridge():
    root = Path(__file__).resolve().parents[2] / "crt_ep"
    found = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if rel.startswith("infrastructure/legacy/"):
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if match := LEGACY_NAMES.search(line):
                found.append(f"{rel}:{lineno}: {match.group(0)}")
    assert not found, found


def test_an_edge():
    assert edge_line(SchemaEdge("object", "UsrOrder", "u", "lookup", detail=("UsrA", "UsrB"))) == "object UsrOrder  lookup: UsrA, UsrB"
    assert edge_line(SchemaEdge("object", "UsrOrder", None, "table", "text")) == "object UsrOrder  table  [text]"
    uid = "5d2a1c3e-0000-4000-8000-000000000001"
    assert edge_line(SchemaEdge("object", uid, uid, "lookup", detail=("UsrStatus",))) == f"object {uid} (not found)  lookup: UsrStatus"
    assert edge_line(SchemaEdge("object", "UsrGhost", None, "query", "name", detail=("UsrCode?",))) == "object UsrGhost  query: UsrCode?  [name]"


def test_the_lines_of_a_package():
    entries = {ORDER: {"kind": "object", "caption": "Order", "summary": "2 columns"}, VIEW: {"kind": "?", "error": "broken"}, BINDING: {"error": "empty"}, NodeId("UsrPkg", "Data", "UsrGood"): {"rows": 1}}
    whole, view, rows = f"  object    {'UsrOrder':<36} {repr('Order'):<34} 2 columns", f"  ?         {'UsrView':<36} {'':<34} cannot read: broken", f"  data      {'Data/UsrRows':<36} {'':<34} cannot read: empty"
    for kind, expected in (("", [whole, view, rows]), ("error", [view, rows]), ("schema", [view]), ("object", [whole]), ("page", []), ("data", [])):
        assert package(entries, kind) == expected, kind
    entries = {ORDER: {"kind": "object", "caption": "", "summary": "", "deps_error": "KeyError: 'a'", "unread": ["a.cs"]}, BINDING: {"rows": 1, "unread": ["a.json", "b.json"]}}
    assert package(entries, "error") == [f"  object    {'UsrOrder':<36} {'':<34} its references: KeyError: 'a'", f"  data      {'Data/UsrRows':<36} {'':<34} did not open or is another one now: a.json, b.json"]
    assert package(entries) == package(entries, "object") == [f"  object    {'UsrOrder':<36} {repr(''):<34} ; not read whole"]


def test_a_schema_and_a_script_of_one_name():
    script, line = NodeId("UsrPkg", "SqlScripts", "UsrOrder"), "UsrOrder is both a schema and an SQL script. Bindings, dependents and users are found by name, so both show the same ones."

    def said(*found):
        return whereabouts("usrorder", Whereabouts([Found(node, {"kind": "x", "summary": "", "caption": "", "files": {}, **entry}, [], [], []) for node, entry in found], [], [], {}), PLACES, 0, 0, default_call)

    both = said((ORDER, {}), (script, {}))
    assert both[0] == line and [text for text in both if text.startswith("UsrOrder  ")] == ["UsrOrder  x in UsrShown  (C:\\ws\\packages\\UsrPkg)"] * 2
    for one in (((ORDER, {}),), ((script, {}),), ((ORDER, {}), (NodeId("UsrFar", "Schemas", "usrorder"), {})), ((ORDER, {}), (script, {"error": "x"}))):
        assert not any("both" in text for text in said(*one)), one
    assert said((ORDER, {}), (NodeId("UsrFar", "SqlScripts", "UsrOrder"), {}))[0] == line
    assert said((ORDER, {}), (NodeId("UsrFar", "SqlScripts", "usrorder"), {}))[0] == (
        "UsrOrder and usrorder are one name, of a schema and an SQL script. Bindings, dependents and users are found by name, so both show the same ones.")
    assert hits("x", Hits([Line(node, "x", 1, True, "x") for node in (ORDER, script)], {}, {}), PLACES, "", 40, default_call)[0] == "2 lines match /x/ in 2 items"


def test_a_search_says_what_it_could_not_read():
    line, refused = Line(ORDER, "object", 3, True, "  x  "), {VIEW: "sql"}
    assert hits("x", Hits([line, Line(ORDER, "object", 4, False, "y" * 200)], {}, {}), PLACES, "", 40, default_call) == [
        "1 lines match /x/ in 1 items", "UsrShown/UsrOrder (object) 3: x", "UsrShown/UsrOrder (object) 4- " + "y" * 160]
    assert hits("x", Hits([], {}, {}), PLACES, "", 40, default_call) == ["no line matches /x/ in UsrPkg, UsrFar"]
    assert hits("x", Hits([], {}, refused), PLACES, "", 40, default_call) == ["/x/ not found in what could be read", "partial: skipped 1 unreadable items (UsrFar/UsrView)"]  # the index itself could read it
    assert hits("x", Hits([], refused, refused), PLACES, "page", 40, default_call) == [
        "no line matches /x/ in UsrPkg, UsrFar", "outside scope: skipped 1 unreadable items (UsrFar/UsrView) - 1 items unreadable (package('/ws/packages/UsrFar', kind='error') lists them)"]
    assert hits("x", Hits([], {}, {}), PLACES, "", 40, default_call, incomplete=True) == ["/x/ not found in what could be read"]
    assert whereabouts("UsrNone", Whereabouts([], [], [], {}), PLACES, 0, 0, default_call, incomplete=True) == ["UsrNone: not found in what could be read"]


def test_an_item_that_is_shown_is_not_called_unreadable():
    broken, half, lists = {BINDING: "data"}, {VIEW: "sql"}, "package('/ws/packages/UsrFar', kind='error')"
    for skipped, line in ((half, f"partial: 1 items not read whole (UsrFar/UsrView) - 1 items not read whole ({lists} lists them)"),
                          (broken | half, f"partial: skipped 1 unreadable items (UsrPkg/Data/UsrRows), 1 items not read whole (UsrFar/UsrView) - 1 items unreadable, 1 items not read whole (package('C:/ws/packages/UsrPkg', kind='error'), {lists} lists them)")):
        for said in (whereabouts("UsrNone", Whereabouts([], [], [], skipped, half), PLACES, 0, 0, default_call), lookups(Lookups([], [], skipped, half), PLACES, 0, 0, default_call)):
            assert said[-1] == line, said


def test_typed_refs_and_lookups_words():
    entry = {"kind": "object", "summary": "2 columns", "caption": "Order", "files": {},
             "refs": ["UsrA", "UsrB", "UsrC", "UsrD"], "reasons": {"UsrA": "uid", "UsrB": "literal", "UsrC": "type", "UsrD": "text"}}
    refs_in = [Referrer(NodeId("UsrPkg", "Schemas", "UsrPage"), "page", "metadata"), Referrer(VIEW, "sql", "text"), Referrer(NodeId("UsrPkg", "Files", "Files/a.cs"), "csharp", "literal")]
    both = whereabouts("UsrOrder", Whereabouts([Found(ORDER, entry, [], [], refs_in)], [], [], {}), PLACES, 0, 0, default_call)
    assert "  refers to: UsrA (uid), UsrC (type)" in both and "  mentions, uncertain: UsrB (literal), UsrD (text)" in both, both
    assert "  used by: UsrPage (page, metadata)" in both and "  mentioned by, uncertain: UsrView (sql, UsrFar, text), Files/a.cs (csharp, literal)" in both, both
    only_uncertain = whereabouts("UsrOrder", Whereabouts([Found(ORDER, entry | {"refs": ["UsrD"], "reasons": {"UsrD": "text"}}, [], [], [Referrer(VIEW, "sql", "text")])], [], [], {}), PLACES, 0, 0, default_call)
    assert "  used by: nothing confirmed" in only_uncertain and "  mentioned by, uncertain: UsrView (sql, UsrFar, text)" in only_uncertain and "nothing in the workspace" not in "\n".join(only_uncertain), only_uncertain
    assert not any(line.startswith("  refers to: ") for line in only_uncertain) and "  mentions, uncertain: UsrD (text)" in only_uncertain, only_uncertain
    partial_uncertain = whereabouts("UsrOrder", Whereabouts([Found(ORDER, entry, [], [], [Referrer(VIEW, "sql", "text")])], [], [], {}), PLACES, 0, 0, default_call, incomplete=True)
    assert "  used by: not found in what could be read" in partial_uncertain and "  mentioned by, uncertain: UsrView (sql, UsrFar, text)" in partial_uncertain and "nothing" not in "\n".join(partial_uncertain), partial_uncertain
    lk = lookups(Lookups([Lookup(ObjectFact(ORDER, "BaseLookup", "Order", ""), False, [], "1", [], 3, 12),
                          Lookup(ObjectFact(NodeId("UsrPkg", "Schemas", "UsrKind"), "BaseLookup", "Kind", ""), False, [], "0", [], 2, 0)], [], {}), PLACES, 0, 0, default_call)
    assert lk[1].endswith("bindings: none  used by 3, mentioned by 12") and lk[2].endswith("bindings: none  used by 2") and "mentioned by" not in lk[2], lk
    one = Lookup(ObjectFact(ORDER, "BaseLookup", "Order", ""), False, [], "", [], 0, 0)
    lost = "not found in what could be read"
    for skipped, given, said, users in (({}, {}, "none", "0"), ({VIEW: "sql"}, {}, "none", "0 in what could be read"), ({BINDING: "data"}, {}, lost, "0 in what could be read"),
                                        ({}, {"incomplete": True, "unseen": True}, lost, "0 in what could be read"), ({}, {"incomplete": True}, "none", "0 in what could be read")):
        assert lookups(Lookups([one], [], skipped), PLACES, 0, 0, default_call, **given)[1].endswith(f"  bindings: {said}  used by {users}"), (skipped, given)
    assert lookups(Lookups([Lookup(one.fact, False, [], "", [], 3, 12)], [], {VIEW: "sql"}), PLACES, 0, 0, default_call)[1].endswith("  used by 3, mentioned by 12 in what could be read")
    try:
        whereabouts("UsrOrder", Whereabouts([Found(ORDER, entry | {"refs": ["UsrA"], "reasons": {}}, [], [], [])], [], [], {}), PLACES, 0, 0, default_call)
        raise AssertionError("missing reason must raise KeyError")
    except KeyError:
        pass


def test_call_is_required_in_index_words():
    for call_without in (
        lambda: page(["a"]),
        lambda: whereabouts("UsrOrder", Whereabouts([], [], [], {}), PLACES, 0, 0),
        lambda: hits("x", Hits([], {}, {}), PLACES, "", 40),
        lambda: statistics(None, "p.sqlite"),
    ):
        try:
            call_without()
        except TypeError:
            continue
        raise AssertionError("expected TypeError without call")


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
