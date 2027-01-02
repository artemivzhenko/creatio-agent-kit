"""The state of an object over its copies, from lines: every key it can have changed once, what is left out on purpose, and two ways to say the same."""

import json
from itertools import permutations
from pathlib import Path
from random import Random

from crt_ep.domain.object.state import IDENTITY, OWNERS, read, state_of
from crt_ep.domain.schema.state import BY_DECISION, DIFFERENT, EQUAL, NOT_KNOWN, Allowed, Key, Mark, Reason, State, differences, judge

SHAPES = json.loads(Path(__file__).with_name("object-shapes.json").read_text(encoding="utf-8"))
COLUMN, OTHER, INDEX, INSIDE, FAR = (f"{n}0000000-0000-4000-8000-00000000000{n}" for n in range(1, 6))
PROCESS = "e{}000000-0000-4000-8000-000000000000"
VALUES = {"bool": (True, False), "int": (1, 2), "float": (1.5, 2.5), "text": ("x", "y"), "list": (["x"], ["y"]), "dict": ({"k": 1}, {"k": 2})}


def line(operation, path, value=None):
    at = ".".join(f'["{step[0]}"]' if isinstance(step, tuple) else step for step in path)
    return f"{operation} MetaData.Schema.{at}" + ("" if operation == "-" else f" {json.dumps(value)}")


def copy(number, *lines, **more):
    """The first one is the own one."""
    text = "\n".join(one if isinstance(one, str) else line(*one) for one in lines)
    files = {"metadata.json": text.encode(), **({"properties.json": json.dumps({"Properties": more["properties"]}).encode()} if "properties" in more else {})}
    return read(f"UsrP{number}/Schemas/UsrX", files, {name: f"digest of {raw!r}" for name, raw in files.items()} | more.get("digests", {}), more.get("texts", {}), f"uid-{number}", number > 0)


def state(*copies, parent="base"):
    return state_of([copy(number, *lines) for number, lines in enumerate(copies)], [parent])


def paths(one, other):
    return [found.path for found in differences(one, other)]


def whole(change=None, without=None):
    """An object with every key that was ever seen. `change`, `without`: of one shape."""
    found = {}
    for shape, kind in SHAPES.items():
        if shape == without or shape.startswith("EG1"):
            continue
        *way, last = shape.split(".")
        node = found
        for step, following in zip(way, (*way[1:], last)):
            if step == "[]":
                node = node[0]
            else:
                node = node.setdefault(step, [{}] if following == "[]" else {})
        owner = {"D2": COLUMN, "D6": INDEX}.get(way[0] if way else "", "") if last == "UId" and len(way) == 2 else INSIDE
        node[last] = owner if last == "UId" and way else "uid-0" if last == "A3" and shape != change and way and way[-1] == "[]" else VALUES[kind][shape == change]
    return found


def own(**more):
    return [("+", [key], value[0] if key in ("D2", "D6") else value) for key, value in whole(**more).items()]


def place(shape):
    """The shape as a path of a line, in the one column and the one index there are."""
    uids = iter([(COLUMN,)] if shape.startswith("D2.") else [(INDEX,), (INSIDE,)])
    return [next(uids) if step == "[]" else step for step in shape.split(".")]


def test_every_key_an_object_can_have_is_seen_when_it_changes():
    """Each one changed and taken away, in the own copy and in each of two above it. The difference has exactly that place, or the key is one of those that are left out, and the list of these is here as well."""
    tried, silent = 0, set()
    for shape, kind in SHAPES.items():
        last = shape.rsplit(".", 1)[-1]
        if last == "UId" and "[]" in shape or shape.startswith("EG1"):
            continue  # with another UId it is another thing: below. And of the event process the file has the owners alone
        at = place(shape)
        for where in range(3):
            for operation in ("=", "-"):
                tried += 1
                lines = [[], [], []]
                lines[0] = own(**({"change" if operation == "=" else "without": shape} if where == 0 else {}))
                if where:
                    lines[where] = [(operation, at, VALUES[kind][1])]
                found = paths(state(own(), [], []), state(*lines))
                wanted = [("object", *at, *(["k"] if kind == "dict" and operation == "=" else []))]
                if last == "A3" and isinstance(at[-2] if len(at) > 1 else None, tuple):
                    wanted = [("object", *at[:-1], Key.OWNED)] 
                elif last in ("A3", "A4", "A5", "B6") or where and tuple(at) in IDENTITY or where == 1 and operation == "-" and shape.startswith("D20.FA"):  # the last: what the platform does not count
                    wanted = []
                assert found == wanted, (shape, where, operation, found, wanted)
                silent |= {shape} if not wanted else set()
    assert tried > 500 and {shape.rsplit(".", 1)[-1] for shape in silent if not shape.startswith("D20.FA")} == {"A3", "A4", "A5", "B6", "UId", "B7", "B8", "D8"}, silent


def test_a_key_nobody_knows_and_one_that_comes():
    for at in (["Z9"], ["D2", (COLUMN,), "Z9"], ["D6", (INDEX,), "Z9"], ["D6", (INDEX,), "F4", (INSIDE,), "Z9"], ["D20", "Z9"], ["D2", (COLUMN,), "E12", "Z9"]):
        for where in (1, 2):
            lines = [own(), [], []]
            lines[where] = [("+", at, 7)]
            [found] = differences(state(own(), [], []), state(*lines))
            assert found.path == ("object", *at) and found.after == "7" and not found.is_more, at


def test_a_thing_more_is_more_and_its_place_in_the_order_is_no_second_difference():
    new = ("+", ["D2"], {"UId": OTHER, "A2": "UsrY"})
    [found] = differences(state(own(), []), state(own(), [new]))
    assert found.path == ("object", "D2", (OTHER,)) and found.is_more and found.before is Mark.NOTHING
    [less] = differences(state(own(), [new]), state(own(), []))
    assert not less.is_more and less.after is Mark.NOTHING
    assert paths(state(own(), [new]), state(own(), [new, ("-", ["D2", (OTHER,)])])) == [("object", "D2", (OTHER,))] and not differences(state(own(), []), state(own(), [new, ("-", ["D2", (OTHER,)])]))  # never there
    turned = paths(state(own(), [new]), state(own(), [new, ("~", ["D2"], [OTHER, COLUMN])]))
    assert turned == [("object", "D2", Key.ORDER)]
    for words in ("D6", "D2"):
        both = [("+", [words], {"UId": FAR}), ("+", [words], {"UId": OTHER})]
        assert paths(state([*both]), state([*reversed(both)])) == [("object", words, Key.ORDER)]


def test_what_is_off_and_what_is_not_there():
    """The change log and the events. And a required flag that is off is not one that is not there: nobody here says what a parent has."""
    for key in ("E16",):
        assert not differences(state([("+", ["D2"], {"UId": COLUMN})]), state([("+", ["D2"], {"UId": COLUMN, key: False})]))
    assert not differences(state([("-", ["D20", "FA4"])]), state([("=", ["D20", "FA4"], False)])) and paths(state([("+", ["D2"], {"UId": COLUMN})]), state([("+", ["D2"], {"UId": COLUMN, "E2": 0})])) == [("object", "D2", (COLUMN,), "E2")]
    assert differences(state([("=", ["D15"], True)]), state([("=", ["D15"], 1)]))  # for Python they are one


def test_a_copy_above_raises_the_events_again():
    """MG-34, MG-35: what is taken away counts in the last copy alone; what is said to be off counts anywhere."""
    away, off = [("-", ["D20", "FA12"])], [("=", ["D20", "FA12"], False)]
    [found] = differences(state(away), state(away, []))
    assert found == (("object", "D20", "FA12"), Mark.GONE, Mark.BASE) and not found.is_sure
    assert not differences(state(away), state(off, [])) and not differences(state(away), state([], away))


def test_what_the_platform_never_counts():
    """`EntitySchemaManager.ActualizeSchemaDifferencePackage`, 8.3.2: in no copy. And what sets an override counts in the last one."""
    assert not differences(state([], []), state([("-", ["EG1", "JC1"])], [("-", ["EG1", "JC1"])]))
    override = [("+", ["EG1", "B1", (OTHER,), "C2"], True)]
    assert not differences(state([], []), state(override, [])) and differences(state([], []), state([], override))


def script(number, owner, body="DoIt();"):
    return ("+", ["EG1", "BK4"], {"UId": OTHER, "A2": "Sub", "A3": owner, "CK2": [{"UId": FAR, "A3": owner, "CH1": body}]})


def process(number):
    return ("=", ["EG1", "UId"], PROCESS.format(number))


def test_a_script_runs_from_the_copy_it_belongs_to():
    """MG-37. Lost: it keeps the name of the process that went, or names none. And the other way round: a silent one that names the process of another copy wakes up when the two become one. The process can be said in a line of
    its own or with all that is in it."""
    before = state([], [process(1), script(1, PROCESS.format(1))], [process(2)])
    assert not differences(before, state([], [process(2), script(2, PROCESS.format(2))]))
    lost = paths(before, state([], [process(2), script(2, PROCESS.format(1))]))
    assert lost == [("object", "EG1", "BK4", (OTHER,), "CK2", (FAR,), Key.OWNED), ("object", "EG1", "BK4", (OTHER,), Key.OWNED)]
    silent = state([], [process(1)], [process(2), script(2, PROCESS.format(1))])
    assert paths(silent, state([], [process(1), script(1, PROCESS.format(1))])) == lost
    nobody = paths(before, state([], [process(1), script(1, PROCESS.format(1)), ("-", ["EG1", "BK4", (OTHER,), "A3"])]))
    assert nobody == [lost[1]] and paths(state([], [process(1)]), state([], [process(1), ("-", ["EG1", "BK4", (OTHER,), "A3"])])) == [lost[1]]
    at_once = [[("=", ["EG1"], {"UId": PROCESS.format(1), "BK4": [{"UId": OTHER, "A3": owner, "CH1": "UsrRun();"}]})] for owner in (PROCESS.format(1), PROCESS.format(2))]
    assert paths(state([], at_once[0]), state([], at_once[1])) == [lost[1]]
    far = [state([], [script(1, PROCESS.format(number))]) for number in (1, 2)]  # no copy says which process this is
    assert paths(*far) == lost and not differences(far[0], far[0])


def test_lines_of_several_copies_say_the_same_as_one():
    """Any lines of three copies, and the same lines in two: what the platform does not count below the last copy is left out by who puts them together, and nothing else."""
    chance, places = Random(5), [["D15"], ["D2", (COLUMN,), "E2"], ["D2", (COLUMN,), "E12", "FB1"], ["D2", (OTHER,), "E2"], ["D2", (OTHER,)], ["D6"], ["D20", "FA4"], ["D20", "FA6"], ["Z9", "k"], ["D2", (COLUMN,), "E16"]]
    seen = set()
    for _ in range(3000):
        made = []
        for _ in range(3):
            lines = []
            for _ in range(chance.randint(0, 4)):
                at, kind = chance.choice(places), chance.choice("=+-~")
                lines.append(("~", ["D2"], chance.sample([COLUMN, OTHER, FAR], 2)) if kind == "~" else ("+", ["D2"], {"UId": FAR, "E2": 1}) if at == ["D6"] and kind == "+" else (kind, at, {"UId": at[-1][0]} if isinstance(at[-1], tuple) else chance.randint(0, 2)))
            made.append(lines)
        first, second, third = made
        counted = [one for one in second if not (one[0] == "-" and one[1][0] == "D20")]
        one, other = state(first, second, third), state(first, [*counted, *third])
        assert not differences(one, other) or one.why != other.why, (made, differences(one, other))
        if third:
            seen.add(bool(differences(one, state(first, second, third[:-1]))))
    assert seen == {True, False}


def test_copies_that_touch_nothing_of_each_other_have_no_order():
    parts = [("+", ["D2", (COLUMN,), "E2"], 1)], [("+", ["D15"], True)], [("=", ["D2", (OTHER,), "E2"], 2)]
    assert all(not differences(state([], *parts), state([], *some)) for some in permutations(parts))
    assert differences(state([], [("=", ["D15"], True)], [("=", ["D15"], False)]), state([], [("=", ["D15"], False)], [("=", ["D15"], True)]))


def test_what_is_empty_then():
    """A list the platform knows is the same empty as not there. Of a key nobody knows, who sets something in it and takes it away again leaves it there with nothing in it."""
    for key, places in (("D2", []), ("UsrList", [("object", "UsrList", Key.MADE)])):
        brought = state([("+", [key], {"UId": OTHER}), ("-", [key, (OTHER,)])])
        assert paths(brought, state([])) == places and judge([((), brought, state([]))]).word == (NOT_KNOWN if places else EQUAL), key


def test_whose_an_element_is_when_its_copy_names_no_process():
    """M1 of the architect-reviewer. `own`: of which copies, for with a child there are two. A schema stands above its parent in any order."""
    one, two, three, none = *([("=", ["EG1", "UId"], f"p{n}")] for n in (1, 2, 3)), []
    brings = [("+", ["EG1", "BK4"], {"UId": OTHER, "A3": "p1"})]
    for rows, own, is_open in (([one, two, brings], (), True), ([one, two, none, brings], (), True), ([three, one, two, brings], (0,), True), ([three, one, two, brings], (0, 3), True), ([one, one, brings], (), False), ([three, one, brings], (0,), False),
                               ([one, two, [*three, *brings]], (), False), ([three, one, two, three, brings], (0, 3), False), ([three, one, two, none, three, brings], (0, 3), False), ([one, two, [("-", ["EG1", "BK4", (OTHER,)])]], (), False)):
        copies = [copy(number, *lines)._replace(is_replacing=number not in own) for number, lines in enumerate(rows)]
        assert [why.text for why in state_of(copies, ["base"]).why if "no event process of its own" in why.text] == [f"EG1.BK4.{OTHER}: its copy has no event process of its own, and those below name several: whose it is hangs on their order"] * is_open, (rows, own)


def test_two_halves_of_one_thing_are_both_there():
    halves = [("+", ["D2", (COLUMN,), "E12", "FB1"], 1)], [("+", ["D2", (COLUMN,), "E12", "FB2"], "x")]
    assert not differences(state([], *halves), state([], [*halves[0], *halves[1]]))
    assert paths(state([], *halves), state([], [("+", ["D2", (COLUMN,), "E12"], {"FB2": "x"})])) == [("object", "D2", (COLUMN,), "E12", last) for last in ("FB1", Key.REST)]  # and what else its base has there goes


def test_what_cannot_be_read_is_not_known():
    for text in ("garbage", "{", '{"MetaData": null}', '{"MetaData": {"Schema": []}}', '{"MetaData": {"Schema": {"EG1": 7}}}', line("=", ["EG1"], 7), line("=", ["D15"], True) + "\n= MetaData.Schema.D16 {", '= MetaData.Schema.D2 {"UId": "x", "UId": "y"}', "before\n" + line("=", ["D15"], True), "~ MetaData.Schema.D2 7", "= MetaData.Schema 7"):
        one = copy(1, text)
        assert one.why and "metadata.json" in one.files and "cannot be read" in one.why[0], text
    assert copy(1, properties=[1]).why and not copy(1, properties={"IsVirtual": True}).why
    added = ("+", ["D2"], {"UId": OTHER})
    assert not state([added], [added]).why and [found.is_more for found in differences(state([added], []), state([added], [added]))] == [True]  # it is there twice, as the lines say
    twice = state([added], [added, ("=", ["D2", (OTHER,), "E2"], 1)])
    assert "it is there twice, and a line names one of them" in twice.why[0].text and judge([((), twice, twice)]).word == NOT_KNOWN  # who asks says what it hangs on
    for lines, words in (([("~", ["D2"], [COLUMN, OTHER, COLUMN])], "an order names one thing twice"), ([("=", ["D2", (COLUMN,)], {"UId": OTHER})], "another thing in its place"), ([("=", ["D2"], [{"UId": OTHER}, {"UId": OTHER}])], "two things of one list"),
                         ([("=", ["D2"], [{"UId": OTHER}, 7]), ("=", ["D2", (OTHER,), "E2"], 1)], "not everything has a UId"), ([("=", ["Z9", "k"], 1), ("~", ["Z9"], [OTHER]), ("-", ["Z9", (OTHER,)])], "takes it for a list"), ([("~", ["D2"], []), ("+", ["D2"], {"A2": "x"})], "a UId that is no text, or none")):
        assert any(words in one.text for one in state(lines).why), (words, state(lines).why)


def test_a_thing_that_is_named_before_it_is_brought():
    """R1. The lines themselves say that it was there, and `+` says that it is new: a reason, and what was said before is still there. An order that names it says nothing of the kind."""
    at, new = ["D2", (OTHER,)], ("+", ["D2"], {"UId": OTHER, "E2": 0})
    for before in (("=", [*at, "E2"], 1), ("-", [*at, "E2"]), ("=", at, {"UId": OTHER, "E2": 1})):
        named = state([before, new])
        assert ["a line names it before another one brings it" in one.text for one in named.why] == [True] and len(paths(named, state([new]))) > 1, before
    assert not state([("~", ["D2"], [OTHER]), new]).why and not state([("-", at), new]).why


def test_a_uid_that_is_no_text_and_a_list_without_one():
    """R4 and R8."""
    for lines in ([("=", ["UsrSettings"], [{"UId": 1}])], [("+", ["D2"], {"UId": 1})], [("=", ["D2", (OTHER,)], {"UId": None})]):
        assert any("no text" in one.text for one in state(lines).why), lines
    for first in (("=", ["UsrSettings"], [{"UsrCode": 1}]), ("=", ["UsrSettings"], ["a"])):
        assert any("a list whose things have no UId" in one.text for one in state([first, ("+", ["UsrSettings"], {"UsrCode": 2})]).why), first
    tree = json.dumps({"MetaData": {"Schema": {"UsrSettings": [{"UsrCode": 1}]}}})
    assert state_of([copy(0, tree), copy(1, ("+", ["UsrSettings"], {"UsrCode": 2}))], ["base"]).why


def test_the_places_of_an_owner_are_those_on_the_disk():
    """Every one that stands there is left out, and nothing that only looks like one (R4)."""
    assert set(OWNERS) == {shape for shape in SHAPES if shape.rsplit(".", 1)[-1] in ("A3", "A4", "A5", "B6")}
    for at in (["EG1", "ZZ9", (OTHER,), "A5"], ["EG1", "UsrList", (OTHER,), "A4"], ["EG1", "BK4", (OTHER,), "B6"], ["A3"], ["D20", "A4"]):
        assert paths(state([("=", at, "x")]), state([("=", at, "y")])) == [("object", *at)], at
        if len(at) == 4:
            brought = [state([("+", at[:2], {"UId": OTHER, "A5": owner})]) for owner in "xy"]
            assert bool(differences(*brought)) is (at[1] != "BK4"), at


def test_the_four_words():
    """Each one, and the mixtures: what is allowed hides nothing, and an unknown beside it stops."""
    base, log = [("+", ["D2"], {"UId": COLUMN, "A2": "UsrX"}), ("+", ["D2"], {"UId": OTHER})], ("object", "D2", (COLUMN,), "E2")
    one, two = state([*base, ("+", ["D2", (COLUMN,), "E2"], 1)]), state([*base, ("+", ["D2", (COLUMN,), "E2"], 2)])
    turned = state([*reversed(base), ("+", ["D2", (COLUMN,), "E2"], 2)])
    yes = Allowed("", log, "1", "2", "the owner")
    assert judge([((), one, one)]) == (EQUAL, (), (), ()) and judge([((), one, two)]).word == DIFFERENT and judge([((), one, two)], [yes]).word == BY_DECISION
    hidden = judge([((), one, turned)], [yes])
    assert hidden.word == DIFFERENT and [found.path for _, found in hidden.left] == [("object", "D2", Key.ORDER)] and len(hidden.differences) == 2
    for wrong in (yes._replace(view="UsrA"), yes._replace(after="3"), yes._replace(before=Mark.BASE), yes._replace(path=log[:-1])):
        assert judge([((), one, two)], [wrong]).word == DIFFERENT, wrong
    said, unsaid = state([], [("=", ["D2", (COLUMN,), "E2"], 1)]), state([], [])
    assert judge([((), said, unsaid)]).word == NOT_KNOWN  # its base can have the same
    assert judge([((), one, two), ((), said, unsaid)], [yes]).word == NOT_KNOWN and judge([((), one, two), ((), said, unsaid)]).word == DIFFERENT
    why, other, unread = (State(one.says, (Reason("an order nobody gives", on),)) for on in ("these bytes", "others", None))
    assert judge([((), one, why)]) == (NOT_KNOWN, (), (), ("an order nobody gives",)) and judge([((), one, State(two.says, why.why))], [yes]).word == NOT_KNOWN
    assert judge([((), why, why)]).word == EQUAL and judge([((), why, other)]).word == judge([((), unread, unread)]).word == NOT_KNOWN  # the same words alone say nothing


def test_what_a_single_package_sees():
    """The whole has to be equal whatever the map says. One package may see more by one line of it, and anything by another."""
    one, more = state([("+", ["D15"], True)]), state([("+", ["D15"], True), ("+", ["D2"], {"UId": OTHER})])
    changed = state([("+", ["D15"], 7), ("+", ["D2"], {"UId": OTHER})])
    for view in (("UsrA", "UsrB"), ()):
        assert judge([(view, one, more)]).word == DIFFERENT and judge([(view, one, more)], may_gain=True).word == (BY_DECISION if view else DIFFERENT), view
        assert judge([(view, one, changed)], may_gain=True).word == DIFFERENT and judge([(view, one, changed)], is_together=True).word == (BY_DECISION if view else DIFFERENT), view
    found = judge([(("UsrA", "UsrB"), one, more)])
    assert [view for view, _ in found.left] == ["UsrA", "UsrB"] and judge([(("UsrA", "UsrB"), one, more)], [Allowed("UsrA", found.left[0][1].path, *found.left[0][1][1:], "x")]).word == DIFFERENT
    for before, after, word in ((None, one, BY_DECISION), (one, None, DIFFERENT), (None, None, EQUAL)):
        assert judge([(("UsrA",), before, after)], may_gain=True).word == word


def test_a_base_that_is_another_one():
    """Also for who allowed the whole schema, or that it goes."""
    one, other = state([]), state([], parent="other")
    assert paths(one, other) == [("parents",)]
    for before, after, otherwise in ((None, one, (None, other)), (one, None, (other, None))):
        [found] = differences(before, after)
        assert judge([((), before, after)], [Allowed("", *found, "x")]).word == BY_DECISION and judge([((), *otherwise)], [Allowed("", *found, "x")]).word == DIFFERENT


def test_who_allows_a_thing_allows_it_in_its_place():
    new = [("+", ["D2"], {"UId": OTHER})]
    at_the_end, before_it = (state([("+", ["D2"], {"UId": COLUMN})], [*new, *more]) for more in ([], [("~", ["D2"], [OTHER])]))
    [found] = differences(state([("+", ["D2"], {"UId": COLUMN})], []), at_the_end)
    assert judge([((), state([("+", ["D2"], {"UId": COLUMN})], []), before_it)], [Allowed("", *found, "x")]).word == DIFFERENT and found.is_more
    assert judge([((), state([("+", ["D2"], {"UId": COLUMN})], []), at_the_end)], [Allowed("", *found, "x")]).word == BY_DECISION


def test_what_is_left_out_is_left_out_in_its_place_alone():
    """M3, and a key of an owner or of the routine below one that nobody knows."""
    for at in (["UsrSettings", "A3"], ["UsrSettings", "A5"], ["UsrSettings", "B6"], ["UsrSettings", "FA4"], ["UsrSettings", "D1"], ["D2", (COLUMN,), "UsrMore", "A5"], ["D2", (COLUMN,), "D1"], ["D2", (COLUMN,), "FA4"], ["D2", (COLUMN,), "E12", "A4"],
               ["EG1", "UsrMore", "A5"], ["EG1", "BK4", (OTHER,), "UsrMore", "A5"], ["EG1", "UsrMore", (OTHER,), "A5"], ["Z9", (OTHER,), "A3"], ["D15", "B6"], ["D20", "E16"], ["E16"]):
        assert paths(state([("=", at, "x")]), state([("=", at, "y")])) == [("object", *at)], at
        assert differences(state([("=", at, False)]), state([("-", at)])), at
        way, last = at[:-1], at[-1]
        if way and not isinstance(way[-1], tuple):  # as a part of what is set at once
            assert paths(state([("=", way, {last: "x"})]), state([("=", way, {last: "y"})])) == [("object", *at)], at


def test_a_first_thing_in_a_list_that_was_empty_is_more():
    tree = json.dumps({"MetaData": {"Schema": {"D2": []}}})
    one, more = (state_of([copy(0, tree), copy(1, *lines)], ["base"]) for lines in ([], [("+", ["D2"], {"UId": OTHER})]))
    assert [found.is_more for found in differences(one, more)] == [True] and judge([(("UsrA",), one, more)], may_gain=True).word == BY_DECISION
    assert paths(*(state_of([copy(0, tree), copy(1, *(("=", ["D2", (uid,)], {"UId": uid}) for uid in order))], ["base"]) for order in ((COLUMN, OTHER), (OTHER, COLUMN)))) == [("object", "D2", Key.ORDER)]


def test_code_that_a_base_can_have_is_not_silence():
    """M2: nobody here has the method, and the base can. And what has no code of its own counts as well."""
    for lines in ([("-", ["EG1"])], [("-", ["EG1", "B1", (OTHER,)])], [("+", ["EG1", "B1", (OTHER,), "C2"], True)], [("+", ["EG1", "BK4"], {"UId": OTHER, "CH1": "// nothing"})]):
        assert differences(state([]), state([*lines])), lines


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
