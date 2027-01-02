"""Packages put together anew, from values: the edges there are then, circles, orders, and what each one still has."""

from itertools import product
from random import Random

from crt_ep.domain.package.levels import LOWER, UPPER, Levels, Part
from crt_ep.domain.package.model import Package
from crt_ep.domain.package.regroup import LOST, TURNED, Crossing, Need, apart, crossings, goes_down, regrouped
from crt_ep.domain.schema.identity import NodeId, Reference
from crt_ep.domain.schema.layers import Layer, ordered


def item(package, name=None):
    return NodeId(package, "Schemas", name or f"Of{package}")


def packages(**needs):
    """{name: the packages it names}; one that has no key here is a stock one."""
    return {name: Package.of(f"uid-{name}", name, "1", [Reference(f"uid-{other}", other) for other in others.split()]) for name, others in needs.items()}


def levels(needs=None, **number):
    return Levels(number, {}, needs or {}, {}, {}, {})


def whole(**homes):
    """{the item of each package: its one part, in the package it goes to}."""
    return {item(name): (Part(item(name), home, "", ()),) for name, home in homes.items()}


def need(parts, source, target, via="x"):
    return Need(parts[item(source)][0], parts[item(target)][0], via, True)


def all_of(**given):
    """What `regrouped` is asked, with nothing where nothing is said."""
    return regrouped(given["packages"], given["parts"], frozenset(given.get("gone", ())), given.get("needs", ()), given.get("after", ()), given.get("levels", levels()))


def outside(then):
    return {name: [said.name for said in found] for name, found in then.outside.items()}


def test_every_small_workspace():
    """Every relation between the items of up to three packages and every way to put them into three, and some of four: against a closure and a search that know nothing of the code."""
    targets, chance, tried = ("UsrX", "UsrY", "UsrZ"), Random(1), 0
    for size in (1, 2, 3, 4):
        names = [f"Usr{letter}" for letter in "ABCD"[:size]]
        pairs = [(a, b) for a in names for b in names if a != b]
        every = product(product((0, 1), repeat=len(pairs)), product(targets, repeat=size)) if size < 4 else (
            ([chance.randint(0, 2) // 2 for _ in pairs], [chance.choice(targets) for _ in names]) for _ in range(2000))
        for chosen, homes in every:
            tried += 1
            to = dict(zip(names, homes))
            parts = whole(**to)
            needs = [need(parts, *pair) for pair, there in zip(pairs, chosen) if there]
            then = all_of(packages=packages(**dict.fromkeys(names, "")), parts=parts, gone=names, needs=needs, levels=levels(UsrX=1, UsrY=2, UsrZ=3))
            edges = {(to[a], to[b]) for (a, b), there in zip(pairs, chosen) if there and to[a] != to[b]}
            assert set(then.edges) == set(then.gains) == edges and then.packages == tuple(sorted(set(homes))) and not then.drops
            reach = {name: set() for name in then.packages}
            for _ in targets:
                for a, b in edges:
                    reach[a] |= {b} | reach[b]
            assert then.reach == reach
            knots = {frozenset(b for b in reach if b in reach[a] and a in reach[b]) for a in reach if a in reach[a]}
            assert len(then.circles) == len(knots) and {next(knot for knot in knots if set(way) <= knot) for way in then.circles} == knots
            assert all((one, other) in edges for way in then.circles for one, other in zip(way, (*way[1:], way[0])))
            assert set(then.upward) == {(a, b) for a, b in edges if a < b} and all(set(then.edges[edge]) == set(why) for edge, why in then.upward.items())
    assert tried > 3700


def test_what_is_not_touched():
    """Packages that need each other in every way, items that need each other in every way, and each package kept, one of level 1, or put into one of level 4; with a stock package behind each. Where all stay, nothing is
    gained. And always: who goes, or needs one that goes, reaches it; two that stay reach each other if they did; what nothing covered is said, and makes no edge, but where
    it would be turned round: then it stands in a circle that has a package of a level, and such a one stops."""
    def closure(edges, names):
        found = set(edges)
        for middle in names:
            found |= {(a, b) for a in names for b in names if (a, middle) in found and (middle, b) in found}
        return found

    chance, tried, turned = Random(4), 0, 0
    for size in (2, 3, 4):
        names = [f"Usr{letter}" for letter in "ABCD"[:size]]
        pairs = [(a, b) for a in names for b in names if a != b]
        every = product(product((0, 1), repeat=len(pairs)), product((0, 1), repeat=len(pairs)), product((1, 2, 0), repeat=size)) if size == 2 else (
            ([chance.randint(0, 2) // 2 for _ in pairs], [chance.randint(0, 1) for _ in pairs], [n % 4 == 0 or chance.randint(0, 2) for _ in names]) for n in range(3000))
        for named, needed, stay in every:
            tried += 1
            today, wanted = ({pair for pair, there in zip(pairs, some) if there} for some in (named, needed))
            to = {name: name if stays else "UsrPages" for name, stays in zip(names, stay)}
            gone, parts = {name for name in names if to[name] != name}, whole(**to)
            given = packages(**{name: " ".join([b for a, b in today if a == name] + [f"Crt{name}"]) for name in names})
            then = all_of(packages=given, parts=parts, gone=gone, needs=[need(parts, *pair) for pair in wanted], levels=levels(UsrPages=4, **{name: 1 for name, how in zip(names, stay) if how == 2}))
            case, before = (today, wanted, to), closure(today, names)
            free = {name for name, how in zip(names, stay) if how == 1}  # stays, and no level asks anything of it
            if free == {*names}:
                assert (then.gains, then.outside, then.drops, set(then.edges)) == ((), {}, (), today), case
            for way in then.circles:  # without a package of a level in it, it is there today
                knot = {way[0], *(name for name in then.reach[way[0]] if way[0] in then.reach[name])}
                assert not knot <= free or (way[0], way[0]) in before, case
            missing = {(one.source.node.package, one.target.node.package) for one in then.missing}
            for a, b in wanted:
                has = to[a] == to[b] or to[b] in then.reach[to[a]]
                assert has or a in free and b not in gone and (a, b) not in before, (case, a, b)
                assert ((a, b) in missing) == (not has), (case, a, b)
                if a in free and b not in gone and a in then.reach[b] and (b, a) not in before:
                    turned += 1
                    assert b in then.reach[a] and any(a in then.reach[name] and name in then.reach[a] for name in then.packages if name not in free), (case, a, b)
    assert tried == 16 * 9 + 6000 and turned > 100


def test_what_covered_a_need_and_goes_is_made_up_for():
    """Two that stay, through one of a level that no longer names the one in the middle: nobody hands that on, so the need makes its edge."""
    given = packages(UsrPortal="UsrModel", UsrModel="UsrMid", UsrMid="UsrFar", UsrFar="")
    parts = whole(UsrPortal="UsrPortal", UsrModel="UsrModel", UsrMid="UsrPages", UsrFar="UsrFar")
    then = all_of(packages=given, parts=parts, gone=["UsrMid"], needs=[need(parts, "UsrPortal", "UsrFar")], levels=levels(UsrModel=1, UsrPages=4))
    assert ("UsrPortal", "UsrFar") in then.gains and then.missing == ()


def test_two_of_one_package_that_part_need_each_others():
    """The mathematician's M8 of the design: the lookup was inside, or came from one in the middle."""
    page, thing = Part(NodeId("UsrOld", "Schemas", "UsrOrder"), "UsrPages", "", ()), Part(NodeId("UsrOld", "Schemas", "UsrStatus"), "UsrModel", "", ())
    then = all_of(packages=packages(UsrOld="CrtBase"), parts={page.node: (page,), thing.node: (thing,)}, gone=["UsrOld"], needs=[Need(page, thing, "entity", True)], levels=levels(UsrModel=1, UsrPages=4))
    assert then.gains == (("UsrPages", "UsrModel"),) and outside(then) == {"UsrModel": ["CrtBase"]}  # the upper one has it through the lower one


def test_what_a_line_says_can_close_a_circle():
    """`dependsOn` of the file, with an edge that is there. And a name of it that is no package here; and one that is taken away, which is no package from outside then."""
    parts = whole(UsrChild="UsrChild", UsrModel="UsrModel")
    then = all_of(packages=packages(UsrChild="", UsrModel=""), parts=parts, needs=[need(parts, "UsrChild", "UsrModel")], levels=levels({"UsrModel": ("UsrChild", "CrtBase")}, UsrModel=1, UsrChild=2))
    assert then.circles == (("UsrChild", "UsrModel"),) and then.upward == {("UsrModel", "UsrChild"): []} and outside(then) == {"UsrModel": ["CrtBase"]} and then.gone_needs == ()
    away = all_of(packages=packages(UsrB="", UsrModel=""), parts=whole(UsrB="UsrPages", UsrModel="UsrModel"), gone=["UsrB"], levels=levels({"UsrModel": ("UsrB",)}, UsrModel=1, UsrPages=4))
    assert away.gone_needs == (("UsrModel", "UsrB"),) and away.gains == () and away.outside == {}


def test_a_package_that_names_itself():
    """In its descriptor: a circle of one, as long as the package is there. Items that come together are none."""
    given = packages(UsrA="UsrA", UsrB="")
    assert all_of(packages=given, parts=whole(UsrA="UsrA", UsrB="UsrB")).circles == (("UsrA",),)
    assert all_of(packages=given, parts=whole(UsrA="UsrX", UsrB="UsrX"), gone=["UsrA", "UsrB"]).circles == ()
    parts = whole(UsrA="UsrX", UsrB="UsrX")
    assert all_of(packages=packages(UsrA="", UsrB=""), parts=parts, gone=["UsrA", "UsrB"], needs=[need(parts, "UsrA", "UsrB"), need(parts, "UsrB", "UsrA")]).circles == ()


def copies(before, **homes):
    layers = {name: Layer(item(name, "UsrPage"), f"u-{name}", "M", "u-base") for name in before}
    return ordered(layers.values(), before), {layers[name].node: (Part(layers[name].node, home, "", ()),) for name, home in homes.items()}


def test_an_order_is_kept_where_it_closes_no_circle():
    """The upper copy stays behind the lower one by an edge of its own; where the lower one needs the upper package already, nothing is added and the pair is said (M9 of the design)."""
    before = {"UsrLow": set(), "UsrHigh": {"UsrLow"}}
    schema, pages = copies(before, UsrLow="UsrA", UsrHigh="UsrB")
    parts = {**pages, **whole(UsrLow="UsrA", UsrHigh="UsrB")}
    [(low, high)] = pairs = list(apart(schema, parts, before, "UsrModel"))
    assert (low.node.package, high.node.package) == ("UsrLow", "UsrHigh")
    after = [Need(high, low, "order", True)]
    for needs, now in (([], None), ([("UsrLow", "UsrHigh")], TURNED), ([("UsrLow", "UsrHigh"), ("UsrHigh", "UsrLow")], LOST)):
        then = all_of(packages=packages(UsrLow="", UsrHigh="UsrLow"), parts=parts, gone=before, needs=[need(parts, *one) for one in needs], after=after)
        assert crossings(pairs, then.reach) == ([Crossing(low, high, now)] if now else []), now
        assert (after[0] in then.edges.get(("UsrB", "UsrA"), ())) is (now is None) and len(then.circles) == (now == LOST)
    schema, together = copies(before, UsrLow="UsrA", UsrHigh="UsrA")
    assert list(apart(schema, together, before, "UsrModel")) == []  # put together in the order of today
    schema, stays = copies(before, UsrLow="UsrA", UsrHigh="UsrHigh")
    then = all_of(packages=packages(UsrLow="", UsrHigh="UsrLow"), parts={**stays, **whole(UsrLow="UsrA", UsrHigh="UsrHigh")}, gone=["UsrLow"])
    assert crossings(apart(schema, stays, before, "UsrModel"), then.reach) == []


def test_every_pair_of_wishes():
    """Every two relations between three packages, one that has to be and one that is wished for: no wish closes a circle, and each one that is not taken is in one with others."""
    names = ("UsrA", "UsrB", "UsrC")
    links = [(a, b) for a in names for b in names if a != b]
    parts = whole(**{name: name for name in names})

    def closure(edges):
        found = set(edges)
        for middle in names:
            found |= {(a, b) for a in names for b in names if (a, middle) in found and (middle, b) in found}
        return found

    for chosen in product((0, 1, 2, 3), repeat=len(links)):
        must, wished = ({link for link, how in zip(links, chosen) if how & bit} for bit in (1, 2))
        then = all_of(packages=packages(**dict.fromkeys(names, "")), parts=parts, needs=[need(parts, *link) for link in must], after=[need(parts, *link, "order") for link in wished], levels=levels(UsrA=1, UsrB=2, UsrC=3))
        taken, known, every = set(then.edges) - must, closure(must), closure(must | wished)
        assert taken <= wished and not any((b, a) in closure(must | taken) for a, b in taken) and all((b, a) in every for a, b in wished - set(then.edges) - known)


def test_a_copy_that_lay_between_two_that_come_together():
    before = {"UsrLow": set(), "UsrMid": {"UsrLow"}, "UsrHigh": {"UsrLow", "UsrMid"}}
    schema, parts = copies(before, UsrLow="UsrA", UsrMid="UsrB", UsrHigh="UsrA")
    [found] = crossings(apart(schema, parts, before, "UsrModel"), {"UsrA": set(), "UsrB": {"UsrA"}})
    assert (found.first.node.package, found.second.node.package, found.now) == ("UsrMid", "UsrHigh", TURNED)


def test_which_parts_can_have_an_order():
    """A lower one with a lower one, an upper one with an upper one, a whole one with what it says something of. Of an own copy only the upper part, for it becomes a copy beside the others: it was before all of them."""
    own, over = Layer(item("UsrA", "UsrX"), "u-a", "M", None), Layer(item("UsrB", "UsrX"), "u-b", "M", "u-a")
    schema, before = ordered([own, over], {}), {"UsrA": set(), "UsrB": {"UsrA"}}
    mine = Part(own.node, "UsrModel", LOWER, ()), Part(own.node, "UsrPages", UPPER, ())
    assert list(apart(schema, {own.node: mine, over.node: (Part(over.node, "UsrCode", UPPER, ()), Part(over.node, "UsrModel", LOWER, ()))}, before, "UsrModel")) == [(mine[1], Part(over.node, "UsrCode", UPPER, ()))]
    assert list(apart(schema, {own.node: mine, over.node: (Part(over.node, "UsrCode", "", ()),)}, before, "UsrModel")) == [(mine[1], Part(over.node, "UsrCode", "", ()))]
    third = Layer(item("UsrC", "UsrX"), "u-c", "M", "u-a")
    three, known = ordered([own, over, third], {}), {**before, "UsrC": {"UsrA", "UsrB"}}
    for words, others in ((("required",), 0), ((), 0), (("columns",), 1), (("columns", "required"), 1), (("raised",), 0)):  # one that says nothing of the table has no order to what goes down
        parts = {over.node: (Part(over.node, "UsrPages", "", words),), third.node: (Part(third.node, "UsrPages", UPPER, ()), Part(third.node, "UsrModel", LOWER, ("columns",)))}
        assert len(list(apart(three, parts, known, "UsrModel"))) == others, words
    assert list(apart(schema, {own.node: mine[:1], over.node: (Part(over.node, "UsrCode", "", ()),)}, before, "UsrModel")) == []  # what it stands on is a need and no order


def test_a_package_that_stays():
    """It names those that took over what a gone one had, each part of it, and all that one named; one of a level takes only what its items need."""
    given = packages(UsrPortal="UsrTop CrtUi", UsrTop="UsrLow UsrKept", UsrLow="CrtBase", UsrKept="", UsrModel="UsrLow CrtOwn")
    parts = whole(UsrPortal="UsrPortal", UsrTop="UsrPages", UsrLow="UsrData", UsrKept="UsrKept", UsrModel="UsrModel")
    then = all_of(packages=given, parts=parts, gone=["UsrTop", "UsrLow"], levels=levels(UsrModel=1, UsrData=2, UsrPages=4))
    assert set(then.edges) == {("UsrPortal", "UsrPages"), ("UsrPortal", "UsrData"), ("UsrPortal", "UsrKept")} and then.drops == (("UsrModel", "UsrLow"), ("UsrPortal", "UsrTop"))
    assert outside(then) == {"UsrData": ["CrtBase"], "UsrModel": ["CrtBase"], "UsrPages": ["CrtBase"]} and then.packages == ("UsrData", "UsrKept", "UsrModel", "UsrPages", "UsrPortal")
    both = {**parts, item("UsrTop"): (Part(item("UsrTop"), "UsrModel", LOWER, ()), Part(item("UsrTop"), "UsrPages", UPPER, ()))}
    parted = all_of(packages=given, parts=both, gone=["UsrTop", "UsrLow"], levels=levels(UsrModel=1, UsrData=2, UsrPages=4))
    assert {name for package, name in parted.edges if package == "UsrPortal"} == {"UsrPages", "UsrData", "UsrKept", "UsrModel"}


def test_what_comes_from_outside():
    """In a circle two packages are not left to each other. Each part of an item brings what its source had. The UId is kept, also when another source knows only the name."""
    parts = whole(UsrA="UsrX", UsrB="UsrY")
    then = all_of(packages=packages(UsrA="CrtBase", UsrB="CrtBase"), parts=parts, gone=["UsrA", "UsrB"], needs=[need(parts, "UsrA", "UsrB"), need(parts, "UsrB", "UsrA")])
    assert outside(then) == {"UsrX": ["CrtBase"], "UsrY": ["CrtBase"]}
    both = {item("UsrA"): (Part(item("UsrA"), "UsrModel", LOWER, ()), Part(item("UsrA"), "UsrPages", UPPER, ()))}
    assert outside(all_of(packages=packages(UsrA="CrtFar"), parts=both, gone=["UsrA"])) == {"UsrModel": ["CrtFar"], "UsrPages": ["CrtFar"]}
    named = Package.of("uid-UsrB", "UsrB", "1", [Reference("", "CrtBase")])
    for order in (("UsrA", "UsrB"), ("UsrB", "UsrA")):
        given = {**packages(UsrA="CrtBase"), "UsrB": named}
        [(_, [said])] = all_of(packages={name: given[name] for name in order}, parts=whole(UsrA="UsrX", UsrB="UsrX"), gone=order).outside.items()
        assert said == Reference("uid-CrtBase", "CrtBase")
    assert all_of(packages=packages(UsrA="UsrPages"), parts=whole(UsrA="UsrPages"), gone=["UsrA"]).outside == {}  # the plan stops for the name; a package is not its own neighbour


def test_what_has_to_follow_when_something_goes_down():
    """What is called, and all it needs that lies higher, each to the lowest package it is needed in; what lies low enough stays. A call inside one package counts as any other."""
    parts = whole(UsrScript="UsrCode", UsrCalled="UsrPages", UsrFurther="UsrPages", UsrThing="UsrModel", UsrFree="UsrPages", UsrRows="UsrData")
    needs = [need(parts, *one) for one in (("UsrScript", "UsrCalled"), ("UsrCalled", "UsrFurther"), ("UsrFurther", "UsrCalled"), ("UsrFurther", "UsrThing"), ("UsrFree", "UsrCalled"))]
    known = levels(UsrModel=1, UsrData=2, UsrCode=3, UsrPages=4)
    assert goes_down({("UsrCode", "UsrPages"): needs[:1]}, needs, parts, known) == {item("UsrCalled"): "UsrCode", item("UsrFurther"): "UsrCode"}
    lower = need(parts, "UsrRows", "UsrFurther")
    assert goes_down({("UsrCode", "UsrPages"): needs[:1], ("UsrData", "UsrPages"): [lower]}, [*needs, lower], parts, known) == {item("UsrCalled"): "UsrData", item("UsrFurther"): "UsrData"}
    assert goes_down({}, needs, parts, known) == {}


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
