"""The three questions, asked of facts that are values."""

from crt_ep.application.index.queries import Line, find_schema, find_text, lookups, searched
from crt_ep.application.ports.files import Text
from crt_ep.application.ports.store import Binding, Dependent, ItemFiles, ObjectFact, Referrer
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.references import SchemaEdge
from crt_ep.shared.errors import QueryError


def schema(name, package="UsrPkg"):
    return NodeId(package, "Schemas", name)


class Facts:
    def __init__(self, **given):
        self.given = given

    def __getattr__(self, question):
        return lambda *asked: self.given[question](*asked) if callable(self.given.get(question)) else self.given.get(question, [])


class Files:
    def __init__(self, **texts):
        self.texts = texts

    def text(self, package, path):
        if path not in self.texts:
            raise FileNotFoundError(path)
        return self.texts[path]

    def without_descriptor(self, name):
        return [f"/ws/{name}"] if name == "UsrLost" else []


class Kinds:
    def stock_lookups(self, platform):
        self.asked = platform
        return frozenset({"AccountType"})


def test_lookups_by_the_chain_of_their_parents():
    def fact(name, parent, summary="", package="UsrPkg"):
        return ObjectFact(schema(name, package), parent, "", summary)

    facts = [fact("UsrStatus", "BaseLookup", "3 columns (2 own), parent BaseLookup"), fact("UsrChild", "UsrStatus"), fact("UsrOfStock", "AccountType"), fact("UsrOrder", "BaseEntity"),
             fact("UsrFar", "UsrNobody"), fact("UsrBare", None), fact("UsrRing", "UsrRing2"), fact("UsrRing2", "UsrRing"), fact("UsrStatus", "UsrStatus", "replacing UsrStatus", "UsrNext")]
    row = Binding(NodeId("UsrPkg", "Data", "UsrRows"), "UsrChild", 2)
    said = lookups(Facts(objects=facts, bindings=[row], referrer_counts={"usrchild": (3, 1)}, unreadable={schema("UsrX"): "?"}, half_read={}), Kinds(), [])
    # a layer names itself as its parent, and the last layer decides: its chain is a ring, as before
    assert [found.fact.node.name for found in said.found] == ["UsrOfStock"] and [(fact.node.name, parent) for fact, parent in said.undecided] == [("UsrFar", "UsrNobody"), ("UsrBare", None)]
    said = lookups(Facts(objects=facts[:-1], bindings=[row], referrer_counts={"usrchild": (3, 1)}, unreadable={schema("UsrX"): "?"}, half_read={}), Kinds(), [])
    assert [(found.fact.node.name, found.replacing, found.chain, found.own_columns, found.bindings, found.users, found.mentioned) for found in said.found] == [
        ("UsrStatus", False, [], "2", [], 0, 0), ("UsrChild", False, ["UsrStatus"], "", [row], 3, 1), ("UsrOfStock", False, ["AccountType"], "", [], 0, 0)] and said.skipped == {schema("UsrX"): "?"}
    far = Binding(NodeId("UsrFar", "Data", "UsrRows"), "UsrChild", 1)
    said = lookups(Facts(objects=facts[:-1], bindings=[row, far], referrer_counts={}, unreadable={schema("UsrX"): "?"}, half_read={schema("UsrHalf"): "sql"}), Kinds(), [])
    assert said.found[1].bindings == [row, far] and said.skipped == {schema("UsrX"): "?", schema("UsrHalf"): "sql"}


def test_lookups_whatever_the_spelling():
    """A parent, a stock object, a layer and a binding name the same object in any case, Latin or Cyrillic."""
    kind, upper, lower = "\u0423\u0441\u0440\u0412\u0438\u0434", "\u0423\u0421\u0420\u0412\u0418\u0414", "\u0443\u0441\u0440\u0432\u0438\u0434"
    objects = [ObjectFact(schema(name), parent, "", "") for name, parent in (
        ("UsrStatus", "BASELOOKUP"), ("UsrChild", "usrstatus"), (kind, "UsrChild"), ("UsrOfKind", upper), ("UsrOfStock", "accountTYPE"), ("ACCOUNTTYPE", "AccountType"), ("UsrOrder", "baseentity"),
        ("UsrRing", "USRRING2"), ("UsrRing2", "usrring"))]
    of_kind, of_nobody = Binding(NodeId("UsrPkg", "Data", "UsrRows"), lower, 2), Binding(NodeId("UsrPkg", "Data", "UsrBare"), None, 0)
    said = lookups(Facts(objects=objects, bindings=[of_kind, of_nobody], referrer_counts={lower: (2, 1)}, unreadable={}, half_read={}), Kinds(), [])
    assert [(found.fact.node.name, found.chain, found.bindings, found.users, found.mentioned) for found in said.found] == [
        ("UsrStatus", [], [], 0, 0), ("UsrChild", ["usrstatus"], [], 0, 0), (kind, ["UsrChild", "usrstatus"], [of_kind], 2, 1), ("UsrOfKind", [upper, "UsrChild", "usrstatus"], [], 0, 0),
        ("UsrOfStock", ["accountTYPE"], [], 0, 0), ("ACCOUNTTYPE", ["AccountType"], [], 0, 0)] and said.undecided == []


def test_the_first_version_that_is_named_rules():
    for heads, version in (([], ""), ([{"platform": ""}, {}, {"platform": "8.2.3"}, {"platform": "8.3.2"}], "8.2.3")):
        kinds = Kinds()
        lookups(Facts(referrer_counts={}, unreadable={}, half_read={}), kinds, iter(heads))
        assert kinds.asked == version


def test_a_schema_and_what_touches_it():
    order, code, broken = schema("UsrOrder"), NodeId("UsrPkg", "Files", "Files/cs/UsrOrder.Part.cs"), schema("UsrBroken")
    named = [(code, {"kind": "csharp"}), (order, {"kind": "object"})]
    uses = {"dependents": [Dependent(code, "csharp", SchemaEdge("object", "UsrOrder", None, "table"))], "referrers": [Referrer(code, "csharp", "type")], "bindings": []}
    facts = Facts(named=lambda name: named, unreadable={}, half_read={}, on_sites=[], **{question: lambda node, answer=answer: answer if node == order else [] for question, answer in uses.items()})
    said = find_schema(facts, Files(), "usrorder")
    assert [(found.node, found.dependents, found.referrers) for found in said.found] == [(order, uses["dependents"], uses["referrers"])] and said.without_descriptor == []
    for name in ("Files/cs/UsrOrder.Part.cs", "usrorder.part.cs", "UsrOrder.Part"):  # its path, its file name, its stem
        assert [found.node for found in find_schema(facts, Files(), name).found] == [code], name
    asked = Facts(named=[(broken, {"error": "x"})], unreadable={broken: "?"}, half_read={}, on_sites=[], bindings=lambda node: 1 / 0, dependents=lambda node: 1 / 0, referrers=lambda node: 1 / 0)
    said = find_schema(asked, Files(), "UsrBroken")  # nothing more is asked about one that cannot be read
    said_half = find_schema(Facts(named=[], unreadable={broken: "?"}, half_read={code: "csharp"}, on_sites=[]), Files(), "UsrOrder")
    assert said_half.skipped == {broken: "?", code: "csharp"} and said_half.half_read == {code: "csharp"}
    hit, script = object(), NodeId("UsrPkg", "SqlScripts", "UsrFar")
    for node, expected in ((schema("UsrFar"), []), (script, [hit])):  # a script of the name is no schema
        assert find_schema(Facts(named=[(node, {"error": "x"})], unreadable={}, half_read={}, on_sites=[hit]), Files(), "UsrFar").on_sites == expected, node
    assert said.found[0].entry == {"error": "x"} and said.skipped == {broken: "?"} and find_schema(facts, Files(), "UsrLost").without_descriptor == ["/ws/UsrLost"]


def test_a_text_with_its_context():
    order, code = schema("UsrOrder"), NodeId("UsrPkg", "Files", "x.cs")
    facts = Facts(unreadable={schema("UsrBroken"): "?"}, half_read={order: "object"}, files_of=lambda kind: [item for item in (
        ItemFiles(order, "object", ["a.js", "gone.js", "Resources/r.xml"]), ItemFiles(code, "csharp", ["x.cs", "b.cs", "wide.cs"])) if kind in ("", item.kind)])
    files = Files(**{"a.js": Text("0\nhit\n2\n3\n4\nhit\nhit"), "Resources/r.xml": Text("hit"), "x.cs": Text("none"), "b.cs": Text("hit\0", binary=True), "wide.cs": Text(refused="UTF-16", where="wide.cs")})
    said = find_text(facts, files, searched("^hit$", 1), "", 1)
    assert said.lines == [Line(order, "object", number, is_hit, text) for number, is_hit, text in ((1, False, "0"), (2, True, "hit"), (3, False, "2"), (5, False, "4"), (6, True, "hit"), (7, True, "hit"))]
    assert said.unreadable == {schema("UsrBroken"): "?"} and said.skipped == {schema("UsrBroken"): "?", order: "object", code: "csharp"}
    assert [line.node for line in find_text(facts, files, searched("hit", 0), "resource").lines] == [order] and find_text(facts, files, searched("hit", 0), "csharp").lines == []
    for wrong in (("(", 0), ("x", -1)):
        try:
            searched(*wrong)
            raise AssertionError(wrong)
        except QueryError:
            pass


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
