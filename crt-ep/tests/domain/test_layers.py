"""The layers of a schema in order, from values: who reaches whom is given."""

from itertools import permutations, product

from crt_ep.domain.schema.identity import Identity, NodeId, Reference
from crt_ep.domain.schema.layers import CHAIN, NO_BASE, NO_ORDER, NO_OWN, ONE_UID, OTHER_MANAGER, SEVERAL_OWN, Layer, across, by_schema, in_order, is_before, layer_of, ordered

PAGES = "ClientUnitSchemaManager"


def layer(package, base="u-base", name="UsrOrder", manager="EntitySchemaManager"):
    """`base` None: the own copy."""
    return Layer(NodeId(package, "Schemas", name), "u-base" if base is None else f"u-{package}", manager, base)


def reach(**needs):
    """{package: all it needs}, closed."""
    found = {package: set(direct.split()) for package, direct in needs.items()}
    for _ in found:
        for package, known in found.items():
            known |= {further for near in tuple(known) for further in found.get(near, ())}
    return found


def packages(groups):
    return [[one.node.package for one in group] for group in groups]


def test_what_a_descriptor_makes():
    node, base = NodeId("UsrPkg", "Schemas", "UsrOrder"), Reference("U-BASE", "UsrOrder")
    assert layer_of(node, Identity("U1", "UsrOrder", "M", base)) == Layer(node, "u1", "M", None)  # a parent is no base
    assert layer_of(node, Identity("U1", "UsrOrder", "M", base, True)) == Layer(node, "u1", "M", "u-base")
    assert layer_of(node, Identity("U1", "UsrOrder", "M", None, True)) == Layer(node, "u1", "M", "")
    assert layer_of(node, Identity("U1", "UsrOrder", None)) is None is layer_of(node, None)  # without a manager it is no schema
    assert layer_of(node, Identity("U1", "UsrOrder", "M", base, None)) is None  # whether it replaces is not said in words we know


def test_the_own_copy_and_then_a_package_after_what_it_reaches():
    chain = reach(UsrA="", UsrB="UsrA", UsrC="UsrB", UsrD="UsrC")
    layers = [layer("UsrC"), layer("UsrA"), layer("UsrB", None), layer("UsrD")]  # the own copy first, whatever its package needs
    for given in permutations(layers):
        found = ordered(given, chain)
        assert packages([found.own]) == [["UsrB"]] and packages(found.replacing) == [["UsrA"], ["UsrC"], ["UsrD"]] and found.findings == ()
    assert ordered([], {}) == ordered([], chain) and ordered([], {}).own == ordered([], {}).replacing == ordered([], {}).findings == ()
    alone = ordered([layer("UsrA", None)], {})
    assert packages([alone.own]) == [["UsrA"]] and alone.replacing == alone.findings == ()


def test_what_nothing_orders_is_one_group():
    """Neither the name nor the depth decides, and a layer between two siblings is ordered against both."""
    own = layer("UsrBase", None)
    for needs, expected in (
            (reach(UsrA="", UsrB=""), [["UsrA", "UsrB"]]),
            (reach(UsrZ="", UsrY="UsrZ", UsrA=""), [["UsrA", "UsrZ", "UsrY"]]),  # UsrA has no order to either of two that have one
            (reach(UsrA="", UsrB="UsrA", UsrC="UsrA", UsrD="UsrB UsrC"), [["UsrA"], ["UsrB", "UsrC"], ["UsrD"]]),
            (reach(UsrA="", UsrB="", UsrC="UsrA UsrB", UsrD="UsrC", UsrE="UsrC"), [["UsrA", "UsrB"], ["UsrC"], ["UsrD", "UsrE"]]),
            ({}, None)):
        replacing = [layer(package) for package in needs]
        for given in permutations([own, *replacing]):
            found = ordered(given, needs)
            assert packages(found.replacing) == (expected or []), needs
            assert packages(group for what, group in found.findings if what == NO_ORDER) == [group for group in expected or [] if len(group) > 1]
    many = ordered([own, *(layer(f"Usr{number:03}") for number in range(300))], {})
    assert len(many.replacing) == 1 and [what for what, _ in many.findings] == [NO_ORDER]  # one group and not 44,850 pairs


def test_two_of_a_group_can_have_an_order():
    """The group says that it has none as a whole, and is the same with and without that one need."""
    own, a, b, c = layers = [layer("UsrBase", None), *map(layer, ("UsrA", "UsrB", "UsrC"))]
    for needs, known in (({}, []), (reach(UsrA="", UsrB="", UsrC="UsrA"), [(a, c)]), (reach(UsrA="UsrC", UsrC="UsrA"), [])):
        assert packages(ordered(layers, needs).replacing) == [["UsrA", "UsrB", "UsrC"]] and ordered(layers, needs).findings == ((NO_ORDER, (a, b, c)),)
        assert [(one, two) for one in layers for two in layers if is_before(one, two, needs)] == [(own, a), (own, b), (own, c), *known], needs


def test_what_is_said_and_never_dropped():
    own, a, b = layer("UsrA", None), layer("UsrA"), layer("UsrB")
    twice = ordered([layer("UsrB", None), own], reach(UsrB="UsrA"))
    assert packages([twice.own]) == [["UsrA", "UsrB"]] and [(what, packages([group])) for what, group in twice.findings] == [(SEVERAL_OWN, [["UsrA", "UsrB"]])]
    assert ordered([b, a], reach(UsrB="UsrA")).findings == ((NO_OWN, (a, b)),)
    c, d, e = map(layer, ("UsrC", "UsrD", "UsrE"))
    for given, needs, groups in (([c, b, d], reach(UsrB="UsrC", UsrC="UsrB", UsrD="UsrB"), [[b, c], [d]]), ([b], reach(UsrB="UsrB"), [[b]]), ([b], reach(UsrA="UsrB", UsrB="UsrA"), [[b]]),
                                 ([b, c, d, e], reach(UsrB="UsrC", UsrC="UsrB", UsrD="UsrE", UsrE="UsrD"), [[b, c, d, e]])):  # a circle is a fact of the packages and is said there: here it is no order
        found = ordered([own, *given], needs)
        assert [list(group) for group in found.replacing] == groups and found.findings == tuple((NO_ORDER, tuple(group)) for group in groups if len(group) > 1), needs
    second = layer("UsrB", name="UsrOrder2")  # one package has two layers of one schema, and may need itself
    for needs in (reach(UsrB=""), reach(UsrB="UsrB")):
        assert ordered([own, second, b], needs).findings == ((NO_ORDER, (b, second)),)
    nothing = layer("UsrB", "")
    assert ordered([nothing], {}).findings == ((NO_BASE, (nothing,)),)


def test_a_schema_is_a_manager_and_a_base():
    """Not a name: that of the folder can be another one."""
    own, over, page = layer("UsrA", None), layer("UsrB", name="UsrOrderOld"), layer("UsrB", None, manager=PAGES)
    other = Layer(NodeId("UsrC", "Schemas", "UsrOrder"), "u-other", "EntitySchemaManager", None)
    bare = [layer("UsrD", ""), layer("UsrE", "")]
    found = by_schema([page, over, own, other, *bare])
    assert found == {("ClientUnitSchemaManager", "u-base"): [page], ("EntitySchemaManager", "u-base"): [over, own], ("EntitySchemaManager", "u-other"): [other],
                     **{("EntitySchemaManager", one.uid): [one] for one in bare}}  # two that do not say what they replace are not of one schema


def test_what_goes_beyond_one_schema():
    """A copy that replaces a replacing one, one whose base has another manager, and two with one UId: each is said with all that it is about, and none is followed."""
    own, over = layer("UsrA", None), layer("UsrB")
    last = layer("UsrC", "u-UsrB", name="UsrFar")
    assert across([own, over]) == across([]) == across([layer("UsrB", ""), layer("UsrC", "")]) == () and across([last, own, over]) == ((CHAIN, (last, over)),)
    itself = layer("UsrB", "u-UsrB")
    assert across([itself]) == ((CHAIN, (itself,)),)
    one, two = layer("UsrB", "u-UsrC"), layer("UsrC", "u-UsrB")
    assert across([two, one]) == ((CHAIN, (one, two)), (CHAIN, (two, one)))
    page = layer("UsrP", None, manager=PAGES)
    assert across([over, page]) == ((OTHER_MANAGER, (over, page)),)
    assert across([own, over, page]) == ((ONE_UID, (own, page)),)  # its base is here as well
    assert across([own, layer("UsrD", None)]) == ()  # several own copies: `ordered` says it
    second = over._replace(node=NodeId("UsrC", "Schemas", "UsrOrder"))
    assert across([second, own, over]) == ((ONE_UID, (over, second)),)
    taken = over._replace(uid="u-base")
    assert across([own, taken]) == ((ONE_UID, (own, taken)),)


def test_every_schema_with_its_order_and_all_that_is_said():
    """A finding that goes beyond one schema stands in each one that a layer of it belongs to, once, behind those of its own."""
    manager = "EntitySchemaManager"
    own, over, far = layer("UsrA", None), layer("UsrB"), layer("UsrC", "u-UsrB", name="UsrFar")
    page = layer("UsrP", None, manager=PAGES)
    twins = [layer(package, "u-twin")._replace(uid="u-one") for package in ("UsrC", "UsrD")]
    found = in_order(iter([far, over, own, *twins, page]), reach(UsrB="UsrA"))
    assert {key: (packages([one.own]), packages(one.replacing)) for key, one in found.items()} == {
        (manager, "u-base"): ([["UsrA"]], [["UsrB"]]), (manager, "u-UsrB"): ([[]], [["UsrC"]]), (manager, "u-twin"): ([[]], [["UsrC", "UsrD"]]), (PAGES, "u-base"): ([["UsrP"]], [])}
    chain, twice, taken = (CHAIN, (far, over)), (ONE_UID, tuple(twins)), (ONE_UID, (own, page))
    assert found[manager, "u-base"].findings == (taken, chain) and found[PAGES, "u-base"].findings == (taken,)
    assert found[manager, "u-UsrB"].findings == ((NO_OWN, (far,)), chain) and found[manager, "u-twin"].findings == ((NO_OWN, tuple(twins)), (NO_ORDER, tuple(twins)), twice)
    apart = in_order([over, page], {})
    assert apart[manager, "u-base"].findings == ((NO_OWN, (over,)), (OTHER_MANAGER, (over, page))) and apart[PAGES, "u-base"].findings == ((OTHER_MANAGER, (over, page)),)
    assert in_order([], {}) == {}


def test_every_small_graph():
    """Every relation on up to four packages, closed: between two groups there is always an order, and no group falls into two that have one."""
    names = ("UsrA", "UsrB", "UsrC", "UsrD")
    for size in range(1, 5):
        pairs = [(a, b) for a in names[:size] for b in names[:size] if a != b]
        for chosen in product((False, True), repeat=len(pairs)):
            needs = reach(**{a: " ".join(b for (one, b), is_there in zip(pairs, chosen) if is_there and one == a) for a in names[:size]})

            def comes_first(one, two):
                return one in needs[two] and two not in needs[one]

            assert all(is_before(layer(one), layer(two), needs) == comes_first(one, two) for one in names[:size] for two in names[:size])
            groups = packages(ordered([layer(name) for name in names[:size]], needs).replacing)
            assert sorted(name for group in groups for name in group) == list(names[:size])
            assert all(comes_first(one, two) for at, group in enumerate(groups) for later in groups[at + 1:] for one in group for two in later), (needs, groups)
            for group in groups:
                for cut in range(1, 2 ** len(group) - 1):
                    low = [name for at, name in enumerate(group) if cut >> at & 1]
                    assert not all(comes_first(one, two) for one in low for two in group if two not in low), (needs, groups)


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
