"""The words of the index, from values."""

from crt_ep.application.index.queries import Found, Hits, Line, QueryError, Whereabouts
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.references import SchemaEdge
from crt_ep.interfaces.text.index import Place, cut, edge_line, hits, package, whereabouts

ORDER, BINDING, VIEW = NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrRows"), NodeId("UsrFar", "SqlScripts", "UsrView")
PLACES = {"UsrPkg": Place("UsrShown", "C:\\ws\\packages\\UsrPkg"), "UsrFar": Place("UsrFar", "/ws/packages/UsrFar")}


def test_cut():
    lines = [str(number) for number in range(5)]
    assert cut(lines, 0) == lines and cut(lines, 5) == lines and cut([], 1, offset=3) == [] and cut(lines) == lines
    assert cut(lines, 2) == ["0", "1", "  ... 3 more; add limit=0 for all"] and cut(lines, 2, "or ask") == ["0", "1", "  ... 3 more; add limit=0 for all; or ask"]
    assert cut(lines, 2, paged=True) == ["0", "1", "  ... 3 more; next: offset=2; add limit=0 for all"]
    assert cut(lines, 2, offset=2) == ["2", "3", "  ... 1 more; next: offset=4; add limit=0 for all"] and cut(lines, 2, offset=4) == ["4"] and cut(lines, 0, offset=3) == ["3", "4"]
    assert cut(lines, 2, offset=9) == ["  (offset 9 is past the end: 5 lines)"]
    for wrong in ({"limit": -1}, {"offset": -1}):
        try:
            cut(lines, **wrong)
        except QueryError:
            continue
        raise AssertionError(wrong)


def test_an_edge():
    assert edge_line(SchemaEdge("object", "UsrOrder", "u", "lookup", detail=("UsrA", "UsrB"))) == "object UsrOrder  lookup: UsrA, UsrB"
    assert edge_line(SchemaEdge("object", "UsrOrder", None, "table", "text")) == "object UsrOrder  table  [text]"


def test_the_lines_of_a_package():
    entries = {ORDER: {"kind": "object", "caption": "Order", "summary": "2 columns"}, VIEW: {"kind": "?", "error": "broken"}, BINDING: {"error": "empty"}, NodeId("UsrPkg", "Data", "UsrGood"): {"rows": 1}}
    whole, view, rows = f"  object    {'UsrOrder':<36} {repr('Order'):<34} 2 columns", f"  ?         {'UsrView':<36} {'':<34} cannot read: broken", f"  data      {'Data/UsrRows':<36} {'':<34} cannot read: empty"
    for kind, expected in (("", [whole, view, rows]), ("error", [view, rows]), ("schema", [view]), ("object", [whole]), ("page", []), ("data", [])):
        assert package(entries, kind) == expected, kind


def test_a_schema_and_a_script_of_one_name():
    script, line = NodeId("UsrPkg", "SqlScripts", "UsrOrder"), "UsrOrder is both a schema and an SQL script. Bindings, dependents and users are found by name, so both show the same ones."

    def said(*found):
        return whereabouts("usrorder", Whereabouts([Found(node, {"kind": "x", "summary": "", "caption": "", "files": {}, **entry}, [], [], []) for node, entry in found], [], [], {}), PLACES, 0, 0)

    both = said((ORDER, {}), (script, {}))
    assert both[0] == line and [text for text in both if text.startswith("UsrOrder  ")] == ["UsrOrder  x in UsrShown  (C:\\ws\\packages\\UsrPkg)"] * 2
    for one in (((ORDER, {}),), ((script, {}),), ((ORDER, {}), (NodeId("UsrFar", "Schemas", "usrorder"), {})), ((ORDER, {}), (script, {"error": "x"}))):
        assert not any("both" in text for text in said(*one)), one
    assert said((ORDER, {}), (NodeId("UsrFar", "SqlScripts", "UsrOrder"), {}))[0] == line
    assert said((ORDER, {}), (NodeId("UsrFar", "SqlScripts", "usrorder"), {}))[0] == (
        "UsrOrder and usrorder are one name, of a schema and an SQL script. Bindings, dependents and users are found by name, so both show the same ones.")
    assert hits("x", Hits([Line(node, "x", 1, True, "x") for node in (ORDER, script)], {}, {}), PLACES, "", 40)[0] == "2 lines match /x/ in 2 items"


def test_a_search_says_what_it_could_not_read():
    line, refused = Line(ORDER, "object", 3, True, "  x  "), {VIEW: "sql"}
    assert hits("x", Hits([line, Line(ORDER, "object", 4, False, "y" * 200)], {}, {}), PLACES, "", 40) == [
        "1 lines match /x/ in 1 items", "UsrShown/UsrOrder (object) 3: x", "UsrShown/UsrOrder (object) 4- " + "y" * 160]
    assert hits("x", Hits([], {}, {}), PLACES, "", 40) == ["no line matches /x/ in UsrPkg, UsrFar"]
    assert hits("x", Hits([], {}, refused), PLACES, "", 40) == ["/x/ not found in what could be read", "partial: skipped 1 unreadable items (UsrFar/UsrView)"]  # the index itself could read it
    assert hits("x", Hits([], refused, refused), PLACES, "page", 40) == [
        "no line matches /x/ in UsrPkg, UsrFar", "outside scope: skipped 1 unreadable items (UsrFar/UsrView) - 1 items unreadable (describe.py package /ws/packages/UsrFar --kind error lists them)"]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
