"""The plan of a merge: against a made-up workspace whose answers were written down by who made it, and by hand where a small value says more."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from collections import Counter
from dataclasses import replace
from itertools import combinations, product
from pathlib import Path
from random import Random
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import merge_workspace as M  # noqa: E402

from crt_ep.application.merge.making import loose_files, plan, things_of  # noqa: E402
from crt_ep.application.merge.numbers import numbers  # noqa: E402
from crt_ep.application.merge.plan import FINDINGS, Drop, Fold, Gain, Move, Remove, Split  # noqa: E402
from crt_ep.application.merge.references import references  # noqa: E402
from crt_ep.application.ports.store import Dependent, Inventory, ItemFact, Mention  # noqa: E402
from crt_ep.domain.package.architecture import levels_of  # noqa: E402
from crt_ep.domain.package.levels import Part  # noqa: E402
from crt_ep.domain.package.model import Package  # noqa: E402
from crt_ep.domain.package.regroup import goes_down  # noqa: E402
from crt_ep.domain.schema.identity import NodeId, Reference, path_of  # noqa: E402
from crt_ep.domain.schema.layers import Layer  # noqa: E402
from crt_ep.domain.schema.references import SchemaEdge  # noqa: E402
from crt_ep.infrastructure.files.csproj import references_of  # noqa: E402
from crt_ep.infrastructure.files.workspace import Workspace  # noqa: E402
from crt_ep.interfaces import index  # noqa: E402


def planned(root: Path, config: dict, projects=None):
    with index.refreshed(root) as (parts, done, _):
        found, look = done.store.inventory(), parts.files.look()
        assert done.looked == look.digest
    files = loose_files(look, found.packages)
    projects = {where: references_of(text) for where, text in (projects or {}).items()}
    levels = levels_of(config, things_of(found, files).keys(), {folder: package.name for folder, package in found.packages.items()})
    return found, files, levels, plan(found, files, levels, projects)


def name_of(part):
    return path_of(part.node) + (f": {part.role}" if part.role else "")


def told(finding):
    """What it is about, as short words for a test."""
    return tuple(path_of(one) if isinstance(one, NodeId) else name_of(one) if isinstance(one, Part) else f"{one.name} {one.uid}".strip() if isinstance(one, Reference) else one for one in finding.about)


def pairs(needs):
    return frozenset((path_of(need.source.node), path_of(need.target.node)) for need in needs)


def plain(step) -> tuple:
    match step:
        case Move(item, to):
            return "move", path_of(item), to
        case Fold(kind, to, parts, ordered):
            return "fold", kind, to, tuple(map(name_of, parts)), None if ordered is None else frozenset((path_of(one), path_of(two)) for one, two in ordered)
        case Split(part, is_new):
            return "split", path_of(part.node), part.role, part.package, part.words, is_new
        case Gain(package, needs, is_here, uid, because):
            return "gain", package, needs, is_here, uid, pairs(because)
        case Drop(package, named):
            return "drop", package, named
        case Remove(package, files):
            return "remove", package, frozenset(files)


def differ(made, said) -> str:
    """What is missing and what is too much, in words."""
    out, count = [], numbers(made)
    for what, found, wanted in (("places", {(path_of(node), parts[0].package) for node, parts in made.parts.items()}, set(said.to.items())), ("steps", set(map(plain, made.steps)), said.steps),
                                ("findings", {(one.what, frozenset(told(one)), pairs(one.needs)) for one in made.findings}, said.findings),
                                ("numbers", {(name, str(getattr(count, name) if name != "folds" else sorted(count.folds.items()))) for name in said.numbers},
                                 {(name, str(number if name != "folds" else sorted(number.items()))) for name, number in said.numbers.items()}),
                                ("packages", {(row.package, row.has, row.gets, row.then, row.leaves, row.is_new) for row in count.rows}, said.rows)):
        out += [f"{what}: too much {one}"[:600] for one in sorted(found - wanted, key=str)[:6]] + [f"{what}: missing {one}"[:600] for one in sorted(wanted - found, key=str)[:6]]
    assert len(set(map(plain, made.steps))) == len(made.steps)
    return "\n".join(out)


def checked(size, planted):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        said = M.write(Path(temp) / "ws", size, planted)
        found, files, levels, made = planned(Path(temp) / "ws", said.config, said.projects)
    assert not differ(made, said), f"{planted}\n{differ(made, said)}"
    return found, files, levels, made, said


def test_each_case_is_found_and_nothing_else():
    """With all of them, with none, and with each one taken out: every time the answers that were written down, so a case takes exactly its own lines away."""
    *_, everything = checked(M.SMALL, M.PLANTED)
    checked(M.SMALL, ())
    for what in M.PLANTED:
        *_, said = checked(M.SMALL, tuple(other for other in M.PLANTED if other != what))
        assert (everything.steps | everything.findings) - said.steps - said.findings, what


def test_the_big_workspace():
    """35 packages and some 5,200 items. In any order the same plan, and the same digest; and no byte of the workspace is another one."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp) / "ws"
        said = M.write(root, M.BIG)
        before = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file()}
        found, files, levels, made = planned(root, said.config, said.projects)
        assert {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in root.rglob("*") if path.is_file() and ".creatio-index" not in path.parts} == before
    assert not differ(made, said), differ(made, said)
    counts = Counter(type(step).__name__ for step in made.steps)
    assert counts["Remove"] == 33 and sum(isinstance(step, Fold) and step.kind != "object" for step in made.steps) == 92 - 36 + 12 + 2 and len(made.parts) > 5100
    chance = Random(3)

    def mixed(some):
        return chance.sample(list(some), len(some))

    other = Inventory({name: found.packages[name] for name in mixed(found.packages)}, mixed(found.items), mixed(found.edges), mixed(found.mentions), ())
    again = plan(other, {name: mixed(files[name]) for name in mixed(files)}, levels, {where: references_of(text) for where, text in said.projects.items()})
    assert again == made and again.digest == made.digest
    down = goes_down({(one.about[0], one.about[1]): one.needs for one in made.findings if one.what == "upward" and one.about[0] == M.CODE}, made.needs, made.parts, levels)
    assert {node.name for node in down} == {*(f"UsrCalled{n:02}" for n in range(17)), "UsrOpened_FormPage"}


# ---------- by hand ----------

LEVELS = {"levels": [{"level": 1, "package": "UsrModel"}, {"level": 2, "package": "UsrData"}, {"level": 3, "package": "UsrCode"}, {"level": 4, "package": "UsrPages"}]}
WORDS = [{"line": word, "by": "the owner", "on": "2027-01-02"} for word in ("installed-together", "gains-allowed", "without-a-site")]


def fact(package, name, kind="page", *, collection="Schemas", base=None, traits=(), lookups=(), defaults=(), records=(), missing="", nobody=False, manager=""):
    node = NodeId(package, collection, name)
    layer = Layer(node, f"u-{package}-{name}".lower(), manager or kind, base) if collection == "Schemas" and not nobody else None
    return ItemFact(node, kind, "" if nobody else f"u-{package}-{name}".lower(), "" if nobody else name, tuple(traits), tuple(lookups), tuple(defaults), tuple(records), layer, missing)


def edge(source, target, via="parent", ref="uid", detail=(), name=""):
    return Dependent(source.node, source.kind, SchemaEdge(target.kind if target else "object", target.name or target.node.name if target else name, target.uid if target else None, via, ref, detail))


def by_hand(items, edges=(), mentions=(), *, needs=None, config=None, files=None, withheld=(), lines=None, projects=None, inputs=None):
    """`needs`: {package: the packages it names}. `lines`: those of the map."""
    named = {**{item.node.package: "" for item in items}, **(needs or {})}
    packages = {name: Package.of(f"uid-{name}", name, "1", [Reference(f"uid-{other}", other) if isinstance(other, str) else other for other in (others.split() if isinstance(others, str) else others)]) for name, others in named.items()}
    found = Inventory(packages, list(items), list(edges), [Mention(source.node, name, reason) for source, name, reason in mentions], tuple(withheld))
    levels = levels_of({**(config or LEVELS), "map": lines or {"said": WORDS}}, things_of(found, files or {}).keys(), {name: name for name in packages})
    return plan(found, files or {}, levels, projects or {}, inputs)


def said(made, *but):
    return {(one.what, one.weight, *told(one)) for one in made.findings if one.what not in ("not-here", *but)}


def test_nothing_and_little():
    empty = by_hand([])
    assert (empty.steps, empty.findings, empty.packages) == ((), (), ()) and empty.digest == by_hand([]).digest != by_hand([], lines={"said": WORDS[:1]}).digest
    one = by_hand([fact("UsrOld", "UsrPage")])
    assert one.steps == (Move(NodeId("UsrOld", "Schemas", "UsrPage"), "UsrPages"), Remove("UsrOld", ())) and said(one) == set() and one.packages == ("UsrPages",)
    there = by_hand([fact("UsrPages", "UsrPage")], needs={"UsrOld": ""})
    assert there.steps == (Remove("UsrOld", ()),) and there.packages == ("UsrPages",)


def test_what_is_not_whole():
    """A package nobody could look at, an item that cannot be read, one that says nobody, one whose references are not all known; and two packages with one UId, after which nothing can be said of any."""
    page, broken, nobody, half = fact("UsrOld", "UsrPage"), fact("UsrOld", "UsrBroken", "?", missing="all", nobody=True), fact("UsrOld", "UsrNobody", "schema", nobody=True), fact("UsrOld", "UsrHalf", missing="its references")
    made = by_hand([page, broken, nobody, half], mentions=[(page, "UsrNobody", "metadata")], withheld=["UsrFar"])
    assert said(made) == {("withheld", "stops", "UsrFar"), ("unreadable", "stops", "UsrOld/Schemas/UsrBroken"), ("says-nobody", "stops", "UsrOld/Schemas/UsrNobody"), ("half-read", "stops", "UsrOld/Schemas/UsrHalf"),
                          ("not-emptied", "know", "UsrOld", "UsrOld/Schemas/UsrBroken", "UsrOld/Schemas/UsrNobody")}
    assert [pairs(one.needs) for one in made.findings if one.what == "says-nobody"] == [{("UsrOld/Schemas/UsrPage", "UsrOld/Schemas/UsrNobody")}] and not any(isinstance(step, Remove) for step in made.steps)
    by_line = by_hand([page, broken], lines={"said": WORDS, "items": [{"item": "UsrOld/Schemas/UsrBroken", "to": "UsrPages"}]})
    assert said(by_line) == {("unreadable", "stops", "UsrOld/Schemas/UsrBroken")} and Remove("UsrOld", ()) in by_line.steps  # a line places it, and it is unknown all the same
    found = Inventory({name: Package.of("one", name, "1", []) for name in ("UsrA", "UsrB")}, [fact("UsrA", "UsrPage")], [], [], ())
    twice = plan(found, {}, levels_of(LEVELS, set(), {}), {})
    assert [one.what for one in twice.findings] == ["no-graph"] and twice.steps == () and len(twice.parts) == 1


def test_who_is_meant():
    """A UId before a name, an own copy before a layer; a name of several is one of them, and no matter when they come into one package; what is not here was not here before."""
    page, one, two, over = fact("UsrOld", "UsrPage"), fact("UsrA", "UsrThing", "object"), fact("UsrB", "UsrThing", "object"), fact("UsrC", "UsrThing", "object", base="u-usra-usrthing")
    rows = fact("UsrC", "UsrThing", "data", collection="Data")
    for edges, mentions, others, targets, unclear in (
            ([edge(page, one, "entity")], [], [one, two, over, rows], {one}, False), ([], [(page, "UsrThing", "metadata")], [one, over, rows], {one}, False), ([], [(page, "usrthing", "uid")], [one, two], {one, two}, False),
            ([], [(page, "UsrThing", "uid")], [over, rows], set(), False), ([edge(page, over, "entity")], [], [one, over], {over}, False), ([edge(page, None, "entity", "name", name="UsrThing")], [], [one], {one}, False),
            ([edge(page, one, "string", "text")], [(page, "UsrThing", "literal")], [one], set(), False)):
        made = by_hand([page, *others], edges, mentions)
        found = {need.target.node for step in made.steps if isinstance(step, Gain) for need in step.because if need.source.node == page.node}
        found |= {over.node} if over in targets else set()  # both in one package: no edge
        assert found == {target.node for target in targets}, (edges, mentions)
    apart = {"said": WORDS, "items": [{"item": "UsrB/Schemas/UsrThing", "to": "UsrCode"}]}
    for reason, weight in (("uid", "stops"), ("text", "know")):
        made = by_hand([page, one, two], [], [(page, "UsrThing", reason)], lines=apart)
        assert ("unclear", weight, "UsrOld/Schemas/UsrPage", "UsrA/Schemas/UsrThing", "UsrB/Schemas/UsrThing") in said(made)
    odd = by_hand([page], [edge(page, None, "uncovered", "text", name="dynamic strings")], [(page, "UsrGone", "metadata")])
    assert {(finding.what, told(finding)) for finding in odd.findings} == {("computed", ("UsrOld/Schemas/UsrPage",)), ("not-here", ("UsrGone", "UsrOld/Schemas/UsrPage"))}


def gains(made):
    return {(step.package, step.needs): {(name_of(need.source).partition("/")[2], name_of(need.target).partition("/")[2], need.via) for need in step.because} for step in made.steps if isinstance(step, Gain) and step.is_here}


def line(path, to):
    return {"said": WORDS, "items": [{"item": path, "to": to}]}


def kept(*packages):
    return {"said": WORDS, "packages": [{"package": package, "to": package} for package in packages]}


def test_an_object_in_the_lower_package_needs_only_objects():
    """A circle of lookups is inside. What its column looks up and what is its parent is needed below, all else above. A lookup of something that is no object there stops, with the column."""
    two = fact("UsrB", "UsrTwo", "object", traits=["columns", "link"])
    one = fact("UsrA", "UsrOne", "object", traits=["columns", "default"], defaults=[(two.uid, "r1")])
    rows, process = fact("UsrA", "UsrRows", "data", collection="Data", records=["r1"]), fact("UsrB", "UsrFlow", "process")
    made = by_hand([one, two, rows, process], [edge(one, two, "lookup", detail=("UsrTwo",)), edge(two, one, "lookup", detail=("UsrOne",)), edge(rows, two, "binds")], [(one, "UsrFlow", "uid")])
    upper = "Schemas/UsrOne: upper"
    assert said(made) == set() and gains(made) == {("UsrPages", "UsrModel"): {(upper, "Schemas/UsrOne: lower", "part")}, ("UsrPages", "UsrData"): {(upper, "Data/UsrRows", "default")},
                                                   ("UsrData", "UsrModel"): {("Data/UsrRows", "Schemas/UsrTwo", "binds")}}
    assert [step for step in made.steps if isinstance(step, Split)] == [Split(Part(one.node, "UsrPages", "upper", ("default",)), True)]
    parted = by_hand([one, two, rows], [edge(one, two, "lookup", detail=("UsrTwo",))], lines=line("UsrB/Schemas/UsrTwo", "UsrCode"))
    assert [(finding.about, finding.needs[0].via) for finding in parted.findings if finding.what == "level-1-needs"] == [(("UsrModel", "UsrCode"), "lookup UsrTwo")]
    quiet = by_hand([two, process], [], [(two, "UsrFlow", "uid")])  # nothing of it goes up, so nobody else can need it
    assert ("level-1-needs", "stops", "UsrModel", "UsrPages") in said(quiet) and "upward" not in {finding.what for finding in quiet.findings}


def test_both_ways_of_a_split():
    own, over = fact("UsrA", "UsrThing", "object", traits=["columns", "rights", "key D99", "raised"]), fact("UsrB", "UsrThing", "object", base="u-usra-usrthing", traits=["columns", "index", "required"])
    made = by_hand([own, over])
    up, down = Part(own.node, "UsrPages", "upper", ("key D99", "rights")), Part(over.node, "UsrModel", "lower", ("columns", "index"))
    assert [step for step in made.steps if isinstance(step, Split)] == [Split(up, False), Split(down, False)]
    assert [step for step in made.steps if isinstance(step, Fold)] == [Fold("object", "UsrModel", (made.parts[own.node][0], down), None), Fold("object", "UsrPages", (up, made.parts[over.node][0]), None)]
    alone = by_hand([over])  # of a stock object: its columns need a copy below
    assert [step for step in alone.steps if isinstance(step, Split)] == [Split(down, True)] and alone.packages == ("UsrModel", "UsrPages")
    lower = {"levels": LEVELS["levels"][:1]}
    assert ("no-place-above", "stops", "UsrA/Schemas/UsrThing") in said(by_hand([own], config=lower))
    assert by_hand([own], lines=kept("UsrA")).steps == ()


# ---------- answers that were wrong once without a word ----------

def test_a_package_that_names_itself():
    thing = fact("UsrModel", "UsrThing", "object")
    assert said(by_hand([thing], needs={"UsrModel": "UsrModel"})) == {("circle", "stops", "UsrModel")}
    try:
        by_hand([thing], config={"levels": [{**LEVELS["levels"][0], "dependsOn": ["UsrModel"]}]})
        raise AssertionError("taken")
    except ValueError as error:
        assert str(error) == "UsrModel: needs itself"


def test_a_package_that_is_gone_and_one_that_has_the_name_of_another():
    config = {"levels": [{**LEVELS["levels"][0], "dependsOn": ["UsrB"]}, *LEVELS["levels"][1:]]}
    made = by_hand([fact("UsrModel", "UsrThing", "object"), fact("UsrB", "UsrPage")], config=config)
    assert said(made) == {("needs-a-gone-one", "stops", "UsrModel", "UsrB")} and not any(isinstance(step, Gain) for step in made.steps)
    named = by_hand([fact("UsrB", "UsrPage")], needs={"UsrB": "UsrPages"})
    assert said(named) == {("name-from-outside", "stops", "UsrPages"), ("outside-needs-none-of-ours", "decide", "UsrPages uid-usrpages")} and not any(isinstance(step, Gain) for step in named.steps)


def test_what_was_one_copy_is_seen_as_both_parts():
    thing = fact("UsrA", "UsrThing", "object", traits=["columns", "required"])
    made = by_hand([thing, fact("UsrB", "UsrPage")], needs={"UsrB": "UsrA"}, lines=kept("UsrB"))
    assert {edge[1] for edge in gains(made) if edge[0] == "UsrB"} == {"UsrModel", "UsrPages"} and said(made) == set()
    over = fact("UsrA", "UsrStock", "object", base="u-stock", traits=["columns", "required"])
    lower = by_hand([fact("UsrModel", "UsrThing", "object"), over], needs={"UsrA": "UsrFar"})
    assert ("sees-more", "know", "UsrModel", "UsrA/Schemas/UsrStock: lower") in said(lower) and [(step.package, step.uid) for step in lower.steps if isinstance(step, Gain) and not step.is_here] == [("UsrModel", "uid-UsrFar")]
    there = by_hand([fact("UsrModel", "UsrThing", "object", traits=["rights"])])  # what level 1 itself had as one copy
    assert said(there) == {("sees-less", "know", "UsrModel", "UsrModel/Schemas/UsrThing: upper")}


def test_a_lookup_goes_with_its_column():
    over, other = fact("UsrA", "UsrOrder", "object", base="u-stock", traits=["columns"]), fact("UsrC", "UsrOther", "object")
    made = by_hand([over, other], [edge(over, other, "lookup", detail=("UsrLink",))], lines=line("UsrC/Schemas/UsrOther", "UsrCode"))
    assert gains(made) == {("UsrModel", "UsrCode"): {("Schemas/UsrOrder: lower", "Schemas/UsrOther", "lookup UsrLink")}, ("UsrPages", "UsrModel"): {("Schemas/UsrOrder: upper", "Schemas/UsrOrder: lower", "part")}}
    assert said(made) == {("level-1-needs", "stops", "UsrModel", "UsrCode")}


def test_level_1_needs_nothing_whatever_level_the_other_has():
    one, other = fact("UsrA", "UsrOrder", "object"), fact("UsrC", "UsrOther", "object")
    made = by_hand([one, other], [edge(one, other, "lookup", detail=("UsrLink",))], lines=kept("UsrC"))
    assert said(made, "sees-more") == {("level-1-needs", "stops", "UsrModel", "UsrC")}


def test_a_mention_of_two_does_not_hide_a_lookup_of_one():
    use = fact("UsrA", "UsrUse", "object", traits=["columns", "required"])
    one, two = fact("UsrB", "UsrShared", "object"), fact("UsrC", "UsrShared", "object")
    lines = {"said": WORDS, "items": [{"item": "UsrB/Schemas/UsrShared", "to": "UsrCode"}, {"item": "UsrC/Schemas/UsrShared", "to": "UsrCode"}]}
    made = by_hand([use, one, two], [edge(use, one, "lookup", detail=("UsrLink",))], [(use, "UsrShared", "uid")], lines=lines)
    assert gains(made)["UsrModel", "UsrCode"] == {("Schemas/UsrUse: lower", "Schemas/UsrShared", "lookup UsrLink")} and ("level-1-needs", "stops", "UsrModel", "UsrCode") in said(made)
    assert {(via) for *_, via in gains(made)["UsrPages", "UsrCode"]} == {"uid"}
    unsure = by_hand([use, one], [edge(use, one, "lookup", detail=("UsrLink",)), edge(use, one, "string", "text")], [(use, "UsrShared", "text")], lines=line("UsrB/Schemas/UsrShared", "UsrCode"))
    assert set(gains(unsure)) == {("UsrModel", "UsrCode"), ("UsrPages", "UsrModel")}  # what is not sure adds nothing, and takes nothing away


def test_a_line_places_a_copy_and_not_its_parts():
    own, over = fact("UsrA", "UsrThing", "object", traits=["columns"]), fact("UsrB", "UsrThing", "object", base="u-usra-usrthing", traits=["required"])
    made = by_hand([own, over], lines=line("UsrB/Schemas/UsrThing", "UsrModel"))
    assert [(step.part.package, step.part.words) for step in made.steps if isinstance(step, Split)] == [("UsrPages", ("required",))]
    there = by_hand([fact("UsrModel", "UsrThing", "object", traits=["rights"])], lines=kept("UsrModel"))
    assert [(step.part.package, step.part.words) for step in there.steps if isinstance(step, Split)] == [("UsrPages", ("rights",))]


def test_a_record_is_one_of_an_object():
    """Another object with a record of that UId is no help. Of an inherited column nobody knows the object: said, and a stop where the package does not have those rows anyway."""
    order, other, use = fact("UsrA", "UsrOrder", "object"), fact("UsrA", "UsrOther", "object"), fact("UsrA", "UsrUse", "object", traits=["default"], defaults=[("u-usra-usrorder", "r")])
    def rows(name, of):
        item = fact("UsrA", name, "data", collection="Data", records=["r"])
        return item, edge(item, of, "binds")

    wrong, right = rows("UsrRowsOfOther", other), rows("UsrRowsOfOrder", order)
    made = by_hand([order, other, use, wrong[0]], [wrong[1]])
    assert ("UsrPages", "UsrData") not in gains(made) and [one.about for one in made.findings if one.what == "not-here"] == [("record r", use.node)]
    both = by_hand([order, other, use, wrong[0], right[0]], [wrong[1], right[1]])
    assert {target for _, target, _ in gains(both)["UsrPages", "UsrData"]} == {"Data/UsrRowsOfOrder"}
    nobody = use._replace(defaults=(("", "r"),))
    assert ("unknown-default", "stops", "UsrA/Schemas/UsrUse", "UsrA/Data/UsrRowsOfOrder") in said(by_hand([order, nobody, right[0]], [right[1]]))
    page = fact("UsrA", "UsrPage")
    assert ("unknown-default", "know", "UsrA/Schemas/UsrUse", "UsrA/Data/UsrRowsOfOrder") in said(by_hand([order, nobody, right[0], page, fact("UsrA", "UsrDo", "sql", collection="SqlScripts")], [right[1]], [(page, "UsrDo", "uid")]))


def test_what_the_reader_cannot_place_stops():
    assert said(by_hand([fact("UsrA", "UsrThing", "object", traits=["unclear"])])) == {("unclear-object", "stops", "UsrA/Schemas/UsrThing")}


def test_what_goes_with_a_package_and_is_lost():
    files = {"UsrA": ["Properties/UsrHelper.cs", "Properties/AssemblyInfo.cs", "Files/UsrA.csproj"]}
    path = ("UsrA", "Files/UsrA.csproj")
    made = by_hand([fact("UsrA", "UsrPage")], files=files, projects={path: [("UsrLib", "")]})
    assert ("no-place", "stops", "UsrA/Properties/UsrHelper.cs") in said(made)
    files["UsrA"] = files["UsrA"][1:]
    assert said(by_hand([fact("UsrA", "UsrPage")], files=files, projects={path: [("UsrLib", "")]})) == {("project-names", "waits", "UsrA/Files/UsrA.csproj", "UsrLib")}
    assert said(by_hand([fact("UsrA", "UsrPage")], files=files, projects={path: None})) == {("unreadable-project", "stops", "UsrA/Files/UsrA.csproj")}


def test_who_a_package_from_outside_is():
    """By its UId, in the step, in the question and so in the digest. Two of one name cannot be told apart in the file of the map."""
    page, other = fact("UsrA", "UsrPage"), fact("UsrB", "UsrOther")
    one, two = Reference("uid-1", "UsrFar"), Reference("uid-2", "UsrFar")
    made, changed = (by_hand([page], needs={"UsrA": [far]}) for far in (one, two))
    assert made != changed and made.digest != changed.digest and ("outside-needs-none-of-ours", "decide", "UsrFar uid-1") in said(made) and Gain("UsrPages", "UsrFar", False, "uid-1", ()) in made.steps
    both = by_hand([page, other], needs={"UsrA": [one], "UsrB": [two]})
    assert ("two-of-one-name", "stops", "UsrFar", "uid-1", "uid-2") in said(both) and len([step for step in both.steps if isinstance(step, Gain)]) == 1


def test_rows_of_another_generation():
    """A file did not open once, so the heads had no digest; then all is read. Another process that was late saves the older rows of one package: this call left it in line, so that head is not its own."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp) / "ws"
        M.write(root, planted=())
        path = root / "packages" / M.CODERS / "Files/cs/UsrFirst.cs"
        real = Workspace.text

        def closed(self, package, inside):
            if inside.endswith("UsrFirst.cs"):
                raise PermissionError("closed")
            return real(self, package, inside)

        with patch.object(Workspace, "text", closed), index.refreshed(root) as (parts, done, _):
            old = done.store.head(M.LONE), done.store.entries(M.LONE)
            assert old[0]["seen"] == "" and (done.looked == parts.files.look().digest) and done.is_incomplete  # this call says itself that it did not see all
        descriptor = root / "packages" / M.LONE / "descriptor.json"
        descriptor.write_text(descriptor.read_text(encoding="utf-8") + " ", encoding="utf-8")
        path.touch()
        coordinator_refresh = index.refresh

        def late(*given, **more):
            done = coordinator_refresh(*given, **more)
            done.store.save(M.LONE, {key: value for key, value in old[0].items() if key != "save"}, old[1])
            return done

        with patch.object(index, "refresh", late), index.refreshed(root) as (parts, done, _):
            assert not (done.looked == parts.files.look().digest) and not done.is_incomplete
        with index.refreshed(root) as (parts, done, _):
            assert (done.looked == parts.files.look().digest)


def test_a_fold_without_an_order_keeps_the_pairs_that_have_one():
    def made(**needs):
        return by_hand([fact(name, "UsrPage", base="u-stock") for name in ("UsrA", "UsrB", "UsrC")], needs=needs)

    first, second, chain = made(UsrC="UsrA"), made(UsrC="UsrB"), made(UsrC="UsrB", UsrB="UsrA")
    orders = [[step.pairs and [(one.package, two.package) for one, two in step.pairs] for step in each.steps if isinstance(step, Fold)] for each in (first, second, chain)]
    assert orders == [[[("UsrA", "UsrC")]], [[("UsrB", "UsrC")]], [None]] and first.digest != second.digest
    [fold] = [step for step in chain.steps if isinstance(step, Fold)]
    assert [part.node.package for part in fold.parts] == ["UsrA", "UsrB", "UsrC"]  # all of them in order: the order is that of the parts


def test_a_changed_lookup_belongs_to_level_1():
    """Whether the index has an edge for it or not; and it is one need, not two, where it has."""
    own, other = fact("UsrA", "UsrOrder", "object"), fact("UsrC", "UsrOther", "object")
    over = fact("UsrB", "UsrOrder", "object", base=own.uid, traits=["link"], lookups=[("u-column", other.uid)])
    made = by_hand([own, over, other], [], [(over, "UsrOther", "uid")], lines=line("UsrC/Schemas/UsrOther", "UsrCode"))
    assert gains(made)["UsrModel", "UsrCode"] == {("Schemas/UsrOrder: lower", "Schemas/UsrOther", "lookup u-column")} and ("UsrPages", "UsrCode") not in gains(made)
    assert said(made) == {("level-1-needs", "stops", "UsrModel", "UsrCode")}
    both = over._replace(lookups=(("UsrX", other.uid), ("UsrFar", "u-nobody")))
    made = by_hand([own, both, other], [edge(both, other, "lookup", detail=("UsrX",)), edge(both, None, "lookup", detail=("UsrFar",), name="Contact")], lines=line("UsrC/Schemas/UsrOther", "UsrCode"))
    assert gains(made)["UsrModel", "UsrCode"] == {("Schemas/UsrOrder: lower", "Schemas/UsrOther", "lookup UsrX")} and [one.about for one in made.findings if one.what == "not-here"] == [("Contact", both.node)]


def test_a_changed_lookup_and_a_later_default_from_the_disk():
    """One line changes what an inherited column looks up: the toolkit gives no edge for it. One sets the default of a column that the line before adds: the object is known."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp) / "ws"
        M.write(root, planted=("parted", "record"))
        path, other, rows = "UsrOld05/Schemas/UsrKnown", M.uid("schema", M.MODEL, "UsrThing0000"), M.uid("row", "UsrSide01", "UsrStates")
        column = M.uid("new")
        (root / "packages" / path / "metadata.json").write_text(f"""= MetaData.Schema.D2.["{M.uid("column", "UsrKnown")}"].S4 "{other}"
+ MetaData.Schema.D2 {{"UId": "{column}", "A2": "UsrNew", "S4": "{other}"}}
+ MetaData.Schema.D2.["{column}"].E12 {{"FB1": 1, "FB2": "{rows}"}}
""", encoding="utf-8")
        found = planned(root, LEVELS)[0]
    [item] = [item for item in found.items if path_of(item.node) == path]
    assert (item.traits, set(item.lookups), item.defaults) == (("columns", "default", "link"), {(M.uid("column", "UsrKnown"), other), ("UsrNew", other)}, ((other, rows),))
    said_of = [(one.via, path_of(one.suppliers[0])) for one in references(found).found if path_of(one.source) == path and one.via.startswith(("lookup", "default"))]
    assert sorted(said_of) == sorted([("default", "UsrSide01/Data/UsrStates"), ("lookup UsrNew", "UsrModel/Schemas/UsrThing0000"), (f"lookup {M.uid('column', 'UsrKnown')}", "UsrModel/Schemas/UsrThing0000")])


def test_the_uid_of_an_outside_package_is_known_to_all():
    config = {"levels": [{**LEVELS["levels"][0], "dependsOn": ["UsrFar"]}, *LEVELS["levels"][1:3], {**LEVELS["levels"][3], "dependsOn": ["UsrModel"]}]}
    words = {"said": [*WORDS, {"line": "outside-needs-none-of-ours", "by": "x", "on": "y", "packages": ["UsrFar"]}]}
    one, two = (by_hand([fact("UsrB", "UsrPage"), fact("UsrModel", "UsrThing", "object")], needs={"UsrB": [Reference(uid, "UsrFar")]}, config=config, lines=words) for uid in ("uid-1", "uid-2"))
    assert [step for step in one.steps if isinstance(step, Gain) and not step.is_here] == [Gain("UsrModel", "UsrFar", False, "uid-1", ())] and one.digest != two.digest and said(one) == said(two) == set()


def test_columns_that_do_not_go_down_are_needed_by_every_later_copy():
    """A package is kept, in no level, and adds a column; a later copy says something of it. Where the later one goes it has to come after, or the plan stops."""
    own, adds = fact("UsrA", "UsrOrder", "object", traits=["columns"]), fact("UsrB", "UsrOrder", "object", base="u-usra-usrorder", traits=["columns"])
    last = fact("UsrC", "UsrOrder", "object", base=own.uid, traits=["required"])
    needs = {"UsrB": "UsrA", "UsrC": "UsrA UsrB"}
    made = by_hand([own, adds, last], needs=needs, lines=kept("UsrB"))
    assert gains(made)["UsrPages", "UsrB"] == {("Schemas/UsrOrder", "Schemas/UsrOrder", "order")} and not [one for one in made.findings if one.weight == "stops"]
    there = by_hand([own, adds, last, fact("UsrPages", "UsrThere")], needs={**needs, "UsrB": "UsrA UsrPages"}, lines=kept("UsrB"))
    assert [(one.weight, told(one)) for one in there.findings if one.what == "order"] == [("stops", ("UsrB/Schemas/UsrOrder", "UsrC/Schemas/UsrOrder", "turned round"))]
    down = by_hand([own, adds, last], needs=needs)  # the columns are in level 1, and no order is asked for
    assert not [need for step in down.steps if isinstance(step, Gain) for need in step.because if need.via == "order"] and said(down) == set()
    first = by_hand([own, last, adds], needs={"UsrC": "UsrA", "UsrB": "UsrA UsrC"}, lines=line("UsrC/Schemas/UsrOrder", "UsrCode"))
    assert [(one.what, one.about[:2]) for one in first.findings if one.what == "order"] == []  # what the application says first is no matter for a column that comes later


def test_no_order_at_all_is_not_a_full_one():
    def fold(**needs):
        made = by_hand([fact(name, "UsrPage", base="u-stock") for name in ("UsrA", "UsrB", "UsrC")], needs=needs, lines=line("UsrA/Schemas/UsrPage", "UsrCode"))
        [step] = [step for step in made.steps if isinstance(step, Fold)]
        assert [part.node.package for part in step.parts] == ["UsrB", "UsrC"] and ("no order as a whole", "waits", *(f"{name}/Schemas/UsrPage" for name in ("UsrA", "UsrB", "UsrC"))) in said(made)
        return step.pairs, made.digest

    (none, one), (every, two) = fold(), fold(UsrC="UsrB")
    assert (none, every) == ((), None) and one != two


def test_the_same_words_in_any_order():
    texts = set()
    for names in (("UsrA", "UsrB"), ("UsrB", "UsrA")):
        found = Inventory({name: Package.of("one", name, "1", []) for name in names}, [], [], [], ())
        texts.add(plan(found, {}, levels_of(LEVELS, set(), {}), {}).digest)
    for needs in (["CrtA", "CrtB"], ["CrtB", "CrtA"]):
        texts.add(by_hand([fact("UsrA", "UsrThing", "object")], config={"levels": [{**LEVELS["levels"][0], "dependsOn": needs}]}).digest)
    assert len(texts) == 2


def test_every_object_in_every_place():
    """An own copy and one over it, with words of both kinds, and another object; each in one of three packages, one of them level 1. Asked without the code that parts them: no word in level 1 that may not
    stand there, each word and each reference in one part, and every part reaches what it needs, or a finding names it."""
    may_stay, number = {"columns", "index"}, 0
    own_words = [words for n in range(4) for words in combinations(("columns", "required", "default"), n)]
    over_words = [words for n in range(4) for words in combinations(("columns", "index", "required"), n)]
    for mine, its, homes, refers in product(own_words, over_words, product(("UsrModel", "UsrCode", "UsrPages"), repeat=3), product((False, True), repeat=3)):
        if refers[0] and "columns" not in mine or refers[1] and "columns" not in its:
            continue
        number += 1
        other, rows, process = fact("UsrC", "UsrOther", "object"), fact("UsrC", "UsrRows", "data", collection="Data", records=["r"]), fact("UsrC", "UsrFlow", "process")
        own = fact("UsrA", "UsrThing", "object", traits=mine, defaults=[(other.uid, "r")] if "default" in mine else ())
        over = fact("UsrB", "UsrThing", "object", base=own.uid, traits=its)
        edges = [edge(rows, other, "binds"), *([edge(own, other, "lookup", detail=("UsrX",))] if refers[0] else []), *([edge(over, other, "lookup", detail=("UsrY",))] if refers[1] else [])]
        lines = {"said": WORDS, "items": [{"item": path_of(item.node), "to": home} for item, home in zip((own, over, other), homes)]}
        made = by_hand([own, over, other, rows, process], edges, [(over, "UsrFlow", "uid")] if refers[2] else [], needs={"UsrB": "UsrA"}, lines=lines)
        case = (mine, its, homes, refers)

        placed = {item.node: [(part.package, set(part.words)) for part in made.parts[item.node]] for item in (own, over)}
        for item, words in ((own, mine), (over, its)):
            assert sorted(word for _, part in placed[item.node] for word in part) == sorted(words), case
            assert all(part <= may_stay for package, part in placed[item.node] if package == "UsrModel"), case
            assert len({package for package, _ in placed[item.node]}) == len(placed[item.node]) <= 2, case
        reach = {name: {name} for name in made.packages}
        for _ in made.packages:
            for step in made.steps:
                if isinstance(step, Gain) and step.is_here:
                    reach[step.package] |= reach[step.needs]
        named = {one.about for one in made.findings if one.what in ("level-1-needs", "upward", "circle")}

        def where(item, word):
            """The package of the part that says this word; of what is a matter of the application, the one that is not level 1 when there are two."""
            parts = placed[item.node]
            return next((package for package, said in parts if word in said), None) or next((package for package, _ in parts if package != "UsrModel"), parts[0][0])

        home = {name: made.parts[item.node][0].package for name, item in (("other", other), ("rows", rows), ("flow", process))}
        ground = next(package for package, said in placed[own.node] if len(placed[own.node]) == 1 or package == "UsrModel")
        wanted = [(where(own, "columns"), home["other"])] * refers[0] + [(where(over, "columns"), home["other"])] * refers[1] + [(where(own, "default"), home["rows"])] * ("default" in mine)
        wanted += [(where(over, "required"), home["flow"])] * refers[2] + [(package, ground) for item in (own, over) for package, _ in placed[item.node]]
        for package, needed in wanted:
            assert needed in reach[package], (case, package, needed)
            assert package == needed or package != "UsrModel" or (package, needed) in named, (case, package, needed)
        # the own copy was before the other one: when both have something of the application, or a rest nobody knows, the packages of these parts have to keep that; else nothing is said
        upper = [[package for package, part in placed[item.node] if part - may_stay or not words or len(placed[item.node]) == 2 and package != "UsrModel"] for item, words in ((own, mine), (over, its))]
        turned = len(placed[own.node]) == 2 and bool(upper[1]) and upper[0] != upper[1] and (upper[0][0] not in reach[upper[1][0]] or upper[1][0] in reach[upper[0][0]])
        assert turned is any(one.what == "order" for one in made.findings), case
        reasons = Counter((need.source.node, need.target.node, need.via) for step in made.steps if isinstance(step, Gain) for need in step.because if need.via not in ("base", "order"))
        assert set(reasons.values()) <= {1}, (case, reasons)
    assert number > 7000


def test_a_map_that_keeps_every_package_does_nothing_and_stops_nothing():
    """What is so today and is not touched: needs without a dependency, a circle, a copy without an order, a reference that can mean two, an item that cannot be read. None of it is a step or a stop."""
    def steps_and_stops(made):
        return made.steps, [(one.what, told(one)) for one in made.findings if one.weight == "stops"]

    def closure(named):
        found = {package: set(others) for package, others in named.items()}
        for _ in named:
            for package, others in found.items():
                found[package] = others | {further for other in others for further in found[other]}
        return found

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp) / "ws"
        written = M.write(root)
        named = {path.parent.name: {said["Name"] for said in json.loads(path.read_text(encoding="utf-8"))["Descriptor"]["DependsOn"]} for path in root.glob("packages/*/descriptor.json")}
        *_, made = planned(root, {"levels": [{"level": 1, "package": "UsrNew"}], "map": kept(*named)}, written.projects)
    assert steps_and_stops(made) == ((), []) and made.packages == made.today == tuple(sorted(named))
    reach = closure({package: others & named.keys() for package, others in named.items()})
    of = {path: path.partition("/")[0] for path in written.to}
    wanted = {(source, target) for source, target in written.needs if of[target] not in reach[of[source]] | {of[source]}}
    [missing] = [pairs(one.needs) for one in made.findings if one.what == "missing-today"]
    assert wanted and wanted <= missing and all(of[target] not in reach[of[source]] for source, target in missing)

    names, every = ("UsrA", "UsrB", "UsrC"), [(one, two) for one in range(3) for two in range(3) if one != two]
    relations = [{one for n, one in enumerate(every) if bits >> n & 1} for bits in range(64)]
    for own, needed in product((("object", ("columns", "required")), ("object", ()), ("process", ("script",))), (*relations[1::9], set())):
        kind, words = own
        for depends in relations:
            first = fact(names[0], "UsrThing", kind, traits=words)
            items = [first, *(fact(name, "UsrThing", kind, base=first.uid, traits=words) for name in names[1:]), *(fact(name, f"Usr{name}Page") for name in names)]
            made = by_hand(items, [edge(items[3 + one], items[3 + two]) for one, two in needed], needs={names[one]: " ".join(names[two] for a, two in depends if a == one) for one in range(3)}, lines=kept(*names))
            assert steps_and_stops(made) == ((), []), (own, needed, depends)


def test_what_a_step_makes_new_still_stops():
    """Beside a circle of today a wider one; an item that cannot be read, when another one goes away that it may need; a reference to two, and only one of them stays."""
    page, other, far = fact("UsrA", "UsrPage"), fact("UsrB", "UsrOther"), fact("UsrC", "UsrFar")
    circle, keep = {"UsrA": "UsrB", "UsrB": "UsrA"}, kept("UsrA", "UsrB", "UsrC")
    moves = {**keep, "items": [{"item": "UsrC/Schemas/UsrFar", "to": "UsrPages"}]}
    assert {one.what: one.weight for one in by_hand([page, other, far], needs=circle, lines=moves).findings if one.what == "circle"} == {"circle": "know"}
    wide = by_hand([page, other, far, fact("UsrC", "UsrLow")], [edge(far, page), edge(page, far)], needs=circle, lines=moves)
    assert {one.weight for one in wide.findings if one.what == "circle"} == {"stops"}
    broken = fact("UsrA", "UsrBroken", "?", missing="all", nobody=True)
    only = kept("UsrA", "UsrC")
    for lines, weight in ((only, "know"), ({**only, "items": moves["items"]}, "stops")):
        assert [one.weight for one in by_hand([page, broken, far], lines=lines).findings if one.what == "unreadable"] == [weight]
    one, two = (fact(package, "UsrDo", "sql", collection="SqlScripts") for package in ("UsrB", "UsrC"))
    use = fact("UsrA", "UsrUse")
    for lines, weight in ((keep, "know"), ({**keep, "items": [{"item": "UsrC/SqlScripts/UsrDo", "to": "UsrData"}]}, "stops")):
        assert [found.weight for found in by_hand([one, two, use], mentions=[(use, "UsrDo", "metadata")], lines=lines).findings if found.what == "unclear"] == [weight]


def test_what_was_open_and_would_be_wrong_then_stops():
    """A page needs one of another package, and no dependency says so; both packages stay. What the other one needs moves, and needs the page: then the order is no longer open but the wrong way round."""
    page, called, asks, goes = fact("UsrA", "UsrPage"), fact("UsrB", "UsrCalled"), fact("UsrB", "UsrAsks"), fact("UsrC", "UsrGoes")
    open_, others = edge(page, called), [edge(asks, goes), edge(goes, page)]
    made = by_hand([page, called, asks, goes], [open_, *others], lines=kept("UsrA", "UsrB"))
    assert gains(made)["UsrA", "UsrB"] == {("Schemas/UsrPage", "Schemas/UsrCalled", "parent")} and ("circle", "stops", "UsrA", "UsrB", "UsrPages") in said(made) and not [one for one in made.findings if one.what == "missing-today"]
    for edges, needs in ((others, {}), ([open_, *others[:1]], {}), ([open_, *others], {"UsrB": "UsrA"})):  # nobody needs it; nothing turns it; it is the wrong way round today
        less = by_hand([page, called, asks, goes], edges, needs=needs, lines=kept("UsrA", "UsrB"))
        assert ("UsrA", "UsrB") not in gains(less) and not [one for one in less.findings if one.weight == "stops"]
    one, two = (fact(package, "UsrDo", "sql", collection="SqlScripts") for package in ("UsrB", "UsrPages"))
    unclear = by_hand([page, one, two, asks, goes], others, [(page, "UsrDo", "metadata")], lines=kept("UsrA", "UsrB"))
    assert [found.weight for found in unclear.findings if found.what == "unclear"] == ["stops"]


def test_a_plan_without_a_step_asks_nothing():
    for words in ([], WORDS):
        made = by_hand([fact("UsrA", "UsrPage"), fact("UsrB", "UsrOther")], needs={"UsrA": "CrtBase"}, lines={**kept("UsrA", "UsrB"), "said": words})
        assert made.steps == () and said(made) == set()
    assert {weight for _, weight, *_ in said(by_hand([fact("UsrA", "UsrPage"), fact("UsrB", "UsrOther")], lines={"packages": kept("UsrB")["packages"], "said": []}))} == {"decide"}


def test_a_third_copy_in_every_place():
    """An own copy, one over it that may add columns and may be in a package that is kept, and one after both. Wherever the columns of the second one are, what comes later has to come after them, or a finding
    names the two; and where the columns are in level 1 and both say something of the application, the same holds for that."""
    number = 0
    for its, home, last, goes, is_there in product([words for n in range(3) for words in combinations(("columns", "index", "required"), n)], ("UsrModel", "UsrCode", "UsrPages", "UsrB"),
                                                   ((), ("required",), ("index",)), ("UsrModel", "UsrCode", "UsrPages"), (False, True)):
        number += 1
        own = fact("UsrA", "UsrThing", "object", traits=["columns"])
        over, third = fact("UsrB", "UsrThing", "object", base=own.uid, traits=its), fact("UsrC", "UsrThing", "object", base=own.uid, traits=last)
        lines = {"said": WORDS, "items": [{"item": "UsrC/Schemas/UsrThing", "to": goes}, *([{"item": "UsrB/Schemas/UsrThing", "to": home}] if home != "UsrB" else [])], "packages": [{"package": "UsrB", "to": "UsrB"}] if home == "UsrB" else []}
        made = by_hand([own, over, third, *([fact("UsrPages", "UsrThere")] if is_there else [])], needs={"UsrB": "UsrA UsrPages" if is_there else "UsrA", "UsrC": "UsrA UsrB"}, lines=lines)
        edges = {edge for edge in gains(made)} | ({("UsrB", "UsrPages")} if is_there and "UsrB" in made.packages else set())
        reach = {name: {name} for name in made.packages}
        for _ in made.packages:
            for package, needed in edges:
                reach[package] |= reach[needed]
        named = {(path_of(finding.about[0].node), path_of(finding.about[1].node)) for finding in made.findings if finding.what == "order"}
        columns = [part.package for part in made.parts[over.node] if "columns" in part.words]
        for package in columns:
            for later in {part.package for part in made.parts[third.node]} - {package}:
                is_after = package in reach[later] and later not in reach[package]
                assert is_after or ("UsrB/Schemas/UsrThing", "UsrC/Schemas/UsrThing") in named, (its, home, last, goes, is_there)
        if home == goes != "UsrModel":  # there, a copy of which nothing is known stays below what goes up of an earlier one
            assert not named, (its, home, last, goes, is_there)
    assert number == 7 * 4 * 3 * 3 * 2


def test_what_the_owner_says_changes_the_weight_and_no_number():
    """A package that is there before and after, and what it sees then."""
    items = [fact("UsrPortal", "UsrPortalPage"), fact("UsrOld", "UsrPage"), fact("UsrFar", "UsrFarPage")]
    keep = [{"package": "UsrPortal", "to": "UsrPortal"}]
    needs = {"UsrPortal": "UsrOld CrtBase"}
    silent, spoken = (by_hand(items, needs=needs, lines={"packages": keep, "said": words}) for words in ([], [*WORDS, {"line": "outside-needs-none-of-ours", "by": "x", "on": "y", "packages": ["CrtBase"]}]))
    assert said(silent) == {("sees-more", "decide", "UsrPortal", "UsrFar/Schemas/UsrFarPage"), ("installed-together", "decide", "UsrPages", "UsrPortal"), ("outside-needs-none-of-ours", "decide", "CrtBase uid-crtbase"), ("without-a-site", "decide")}
    assert said(spoken) == {("sees-more", "know", "UsrPortal", "UsrFar/Schemas/UsrFarPage")} and silent.steps == spoken.steps and silent.digest != spoken.digest
    assert Drop("UsrPortal", "UsrOld") in silent.steps and Gain("UsrPortal", "UsrPages", True, "", ()) in silent.steps
    for words, weight in (([], "stops"), (WORDS, "know")):  # one of a level takes only what it needs
        less = by_hand([fact("UsrModel", "UsrThing", "object"), fact("UsrOld", "UsrPage")], needs={"UsrModel": "UsrOld"}, lines={"said": words})
        assert ("sees-less", weight, "UsrModel", "UsrOld/Schemas/UsrPage") in said(less)
    more = by_hand([fact("UsrOld", "UsrPage")], needs={"UsrOld": "CrtA CrtB"}, lines={"said": [*WORDS, {"line": "outside-needs-none-of-ours", "by": "x", "on": "y", "packages": ["CrtA"]}]})
    assert said(more) == {("outside-needs-none-of-ours", "decide", "CrtB uid-crtb")}  # said of another one


def test_two_of_one_path():
    """In every folder: scripts, files, schemas of two managers; spelled in two cases. Not for two that were there together, nor for copies of one schema."""
    for collection, kind, weight in (("SqlScripts", "sql", "stops"), ("Files", "csharp", "stops"), ("Data", "data", "waits")):
        made = by_hand([fact("UsrA", "UsrX", kind, collection=collection), fact("UsrB", "USRX", kind, collection=collection)])
        assert [(one.weight, set(told(one))) for one in made.findings if one.what == "one-path"] == [(weight, {path_of(NodeId("UsrA", collection, "UsrX")), path_of(NodeId("UsrB", collection, "USRX"))})]
    two = by_hand([fact("UsrA", "UsrX", manager="M1"), fact("UsrB", "UsrX", "classic", manager="M2")])
    assert ("one-path", "stops", "UsrA/Schemas/UsrX", "UsrB/Schemas/UsrX") in said(two)
    files = {"UsrA": ["Resources/UsrX.Entity/resource.en-US.xml", "Resources/UsrX.Entity/resource.ru-RU.xml", "Files/src/a.js", "Files/UsrA.csproj", "Files/obj/x"], "UsrB": ["Files/src/a.js"]}
    both = by_hand([fact("UsrB", "UsrX")], files=files, needs={"UsrA": "", "UsrB": ""})
    assert said(both) == {("one-path", "waits", "UsrA/Resources/UsrX.Entity", "UsrB/Schemas/UsrX"), ("one-path", "stops", "UsrA/Files/src/a.js", "UsrB/Files/src/a.js"), ("several-projects", "stops", "UsrCode", "UsrA", "UsrB")}
    assert Remove("UsrA", ("Files/UsrA.csproj", "Files/obj/x")) in both.steps
    kept_by_hand = by_hand([fact("UsrB", "UsrX")], files={"UsrA": ["Files/bin/UsrScript.js"], "UsrB": []}, needs={"UsrA": "", "UsrB": ""})  # no project builds there: somebody put it there, and it moves
    assert Move(NodeId("UsrA", "Files", "Files/bin/UsrScript.js"), "UsrCode") in kept_by_hand.steps
    for names, moves in (((), False), (("bin\\UsrScript.js",), True), (None, True)):  # what a project names it does not make, and of one that cannot be read nobody knows what it makes
        named = by_hand([fact("UsrB", "UsrX")], files={"UsrA": ["Files/UsrA.csproj", "Files/bin/UsrA.dll", "Files/bin/UsrScript.js"], "UsrB": []}, needs={"UsrA": "", "UsrB": ""}, inputs={("UsrA", "Files/UsrA.csproj"): names})
        assert (Move(NodeId("UsrA", "Files", "Files/bin/UsrScript.js"), "UsrCode") in named.steps) is moves and [("Files/bin/UsrScript.js" in step.files, "Files/bin/UsrA.dll" in step.files) for step in named.steps if isinstance(step, Remove) and step.package == "UsrA"] == [(not moves, names is not None)], names
    made = by_hand([fact("UsrModel", "UsrX", "object", traits=["required"]), fact("UsrPages", "UsrX")])  # the new copy would lie where a page does
    assert ("one-path", "stops", "UsrModel/Schemas/UsrX", "UsrPages/Schemas/UsrX") in said(made)
    there = by_hand([fact("UsrPages", "UsrX"), fact("UsrPages", "usrx", manager="other"), fact("UsrPages", "UsrY", base="u-usrpages-usrx")])
    assert said(there) == set() and there.steps == ()


def test_an_answer_of_one_moment():
    """The workspace changes between the read and the second look, or another process saved rows of another moment: then no plan may be made. Files that did not open say so elsewhere."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp) / "ws"
        M.write(root, planted=())
        for _ in range(2):  # the second time nothing is made
            with index.refreshed(root) as (parts, done, _):
                assert (done.looked == parts.files.look().digest) and done.open == ()
                heads = {state.package: state.head for state in done.states}
                assert done.read_with(heads).looked == done.looked
                for seen in ("another", ""):
                    assert done.read_with({**heads, M.LONE: {**heads[M.LONE], "seen": seen}}).looked == "", seen
                descriptor = root / "packages" / M.LONE / "descriptor.json"
                descriptor.write_text(descriptor.read_text(encoding="utf-8") + " ", encoding="utf-8")
                assert not (done.looked == parts.files.look().digest)
        descriptor.write_text("{", encoding="utf-8")
        with index.refreshed(root) as (parts, done, _):
            assert done.unseen and (done.looked == parts.files.look().digest) and done.store.inventory().withheld == (M.LONE,)


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            began = time.perf_counter()
            test()
            print("ok", name, f"{time.perf_counter() - began:.1f} s" if time.perf_counter() - began > 1 else "")
