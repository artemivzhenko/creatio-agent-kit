"""The law behind `equal`: when `differences` has nothing to say of two rows of lines, both make the same object of every base.

The bases are made up, and who replays the lines over them is the reader of the frozen tree (`creatio_schemas/diff.py`), not the code that is tested. The lines come from small alphabets, one for each
sort of place, so that they meet. What a state leaves out on purpose is taken out of both results by `kept`, and the reason stands there. A row is one copy or several (`NEXT` stands between two): what the platform
drops from every copy but the last is dropped here by `counted`.
"""

import copy
import json
import sys
from itertools import combinations, product
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "creatio-knowledge-base/no-code/tools"))

from creatio_schemas.diff import apply_op  # noqa: E402

from crt_ep.domain.object.state import read, state_of  # noqa: E402
from crt_ep.domain.schema.state import differences  # noqa: E402

U, V, W = (f"{letter}0000000-0000-4000-8000-000000000000" for letter in "abc")
OWN, PROCESS, FAR = "uid-0", "uid-process", "uid-far"
NEXT = ("next", "", None)


def at(*path):
    return ".".join(["MetaData.Schema", *(f'["{step[0]}"]' if isinstance(step, tuple) else step for step in path)])


def things(where, key, routine=(), owner=OWN):
    """A list of things with a UId."""
    one, other = {"UId": U, key: 1}, {"UId": V, key: 2, "A3": owner}
    lines = [("+", at(*where), one), ("+", at(*where), other), ("-", at(*where, (U,)), None), ("=", at(*where, (U,)), {"UId": U, key: 3}), ("=", at(*where, (V,)), {"UId": V}), ("=", at(*where, (U,)), {"UId": W, key: 1}),
             ("=", at(*where, (U,), key), 1), ("-", at(*where, (U,), key), None), ("=", at(*where, (V,), key), 2), ("=", at(*where, (U,), "A3"), owner), ("=", at(*where, (U,), "A3"), FAR), ("-", at(*where, (U,), "A3"), None),
             ("=", at(*where, (U,), "A4"), FAR), ("~", at(*where), [U, V]), ("~", at(*where), [V, U]), ("~", at(*where), [V]), ("~", at(*where), [U, V, U]), ("-", at(*where), None), ("=", at(*where), []), ("=", at(*where), [other, one])]
    return lines + [("+", at(*where, (U,), name), False) for name in routine]


def group(where, *keys):
    """One thing with keys."""
    lines = [("-", at(*where), None), ("=", at(*where), {keys[0]: True}), ("=", at(*where), {}), ("+", at(*where), {keys[1]: 1})]
    return lines + [(operation, at(*where, key), value) for key in keys for operation, value in (("=", True), ("+", 1), ("-", None), ("=", False))]


def inside(where, within, key, owner=OWN):
    """A list of things in a thing of a list."""
    here, one, other = (*where, (U,), within), {"UId": U, key: 1}, {"UId": V, key: 2, "A3": owner}
    return [("+", at(*where), {"UId": U, within: [one]}), ("-", at(*where, (U,)), None), ("=", at(*where, (U,)), {"UId": U, within: [other, one]}), ("=", at(*where, (U,)), {"UId": U}), ("=", at(*where), []),
            *((operation, at(*here, *inner), value) for operation, inner, value in (("+", (), one), ("+", (), other), ("-", ((U,),), None), ("=", ((U,),), {"UId": U, key: 3}), ("=", ((U,), key), 1), ("-", ((V,), key), None),
                                                                                  ("=", ((V,), "A3"), owner), ("=", ((U,), "A5"), FAR), ("~", (), [U, V]), ("~", (), [V, U]), ("-", (), None), ("=", (), [one])))]


CODE_IS_OFF, EVENT = at("EG1", "BK4", (U,), "C2"), at("D20", "FA4")
TWO = [NEXT, NEXT, NEXT, *(("=", at("EG1", "UId"), process) for process in (PROCESS, FAR)), *(("+", at("EG1", "BK4"), {"UId": uid, "A3": maker}) for uid, maker in ((U, PROCESS), (U, FAR), (V, FAR))), ("=", at("EG1", "BK4", (U,), "A3"), FAR), ("-", at("EG1", "BK4", (U,)), None)]
ALPHABETS = {"two event processes": TWO, "columns": things(["D2"], "E2", ["E16"]), "methods": things(["EG1", "B1"], "C4", owner=PROCESS), "events": group(["D20"], "FA4", "Z"), "a key nobody knows": group(["Z9"], "A5", "FA4", "D1", "k"),
             "the schema": [(operation, at(key), value) for key in ("D15", "D1", "Z8") for operation, value in (("=", True), ("+", 1), ("-", None), ("=", False))], "the process": group(["EG1"], "BK9", "B1")[:3] + group(["EG1", "BK37"], "k", "A3"),
             "fields of an index": inside(["D6"], "F4", "k"), "elements of a lane": inside(["EG1", "BK4"], "CK2", "k", PROCESS), "nothing, below a key nobody knows": [(operation, at("Z9", *key), value) for key in ((), ("k",)) for operation, value in (("=", None), ("=", []), ("=", {}), ("-", None), ("=", 1))],
             "a list nobody knows": things(["Z7"], "k"), "several copies": [NEXT, NEXT, NEXT, *((operation, EVENT, value) for operation, value in (("=", True), ("=", False), ("-", None))), *((operation, CODE_IS_OFF, value) for operation, value in (("+", True), ("=", True), ("-", None))), ("-", at("D20"), None), ("=", at("EG1", "BK4", (U,)), {"UId": U})]}
# Whose a thing is, in the places of these alphabets. Written down here once more, and not taken from the code.
CHANGED = {"A4": {"D2.[]", "D6.[]", "D6.[].F4.[]", "EG1.BK4.[]", "EG1.BK4.[].CK2.[]", "EG1.BK37"}, "A5": {"", "EG1", "D20", "D2.[]", "D6.[]", "D6.[].F4.[]", "EG1.BK4.[]", "EG1.BK4.[].CK2.[]", "EG1.B1.[]"}, "A3": {"EG1.BK37"}, "B6": {"", "EG1"}}
MADE = {"D2.[]": OWN, "D6.[]": OWN, "D6.[].F4.[]": OWN, "EG1.BK4.[]": PROCESS, "EG1.BK4.[].CK2.[]": PROCESS}
OFF = {("D2.[]", "E16"), ("", "D1"), ("D20", "FA4"), ("D20", "FA5")}


def bases(chance, number, lines=()):
    """With nothing but what the lines are about, if they are given. Objects of the right make: a list is a list or not there, and where the lines see one thing there is no list. Things the lines name and things they do not, in any order; code and none."""
    def some(key, owner):
        found = [{"UId": uid, **({key: chance.randint(0, 3)} if chance.random() < 0.7 else {}), **({"A3": chance.choice([owner, FAR])} if chance.random() < 0.5 else {}), **({"E16": True} if chance.random() < 0.3 else {})} for uid in (U, V, W) if chance.random() < 0.6]
        return chance.sample(found, len(found))

    def one(*keys):
        return {key: chance.choice([True, False, 1, 7]) for key in keys if chance.random() < 0.6}

    for _ in range(number):
        made = {"D2": some("E2", OWN), "EG1": {"B1": some("C4", PROCESS), **one("BK9"), "BK37": one("k", "A3")}, "D20": one("FA4", "FA5", "Z"), "Z9": {**one("A5", "FA4", "D1", "k", "x"), **{"k": nothing for nothing in chance.sample([None, [], {}], 1) if chance.random() < 0.3}}, **one("D15", "D1", "Z8"),
                "Z7": some("k", OWN), "D6": [{**thing, "F4": some("k", OWN)} if chance.random() < 0.7 else thing for thing in some("E2", OWN)]}
        made["EG1"]["BK4"] = [{**thing, **one("C2"), **({"CK2": some("k", PROCESS)} if chance.random() < 0.7 else {})} for thing in some("k", PROCESS)]
        made |= {"Z9": nothing for nothing in chance.sample([None, {}], 1) if chance.random() < 0.2}
        about = {path.split(".")[2] for operation, path, _ in lines if path}
        yield {key: value for key, value in made.items() if chance.random() < 0.8 and (not lines or key in about)}


def owned(row):
    """A thing of the event process belongs to it when its `A3` is the process its copy names, or else the last one named below (MG-37). Here each copy has its own: what is its own gets the one `kept` looks for."""
    copies, process, found = [[]], PROCESS, []
    for line in row:
        copies[-1].append(line)
        if line == NEXT:
            copies.append([])
    for lines in copies:
        process = next((value for _, path, value in reversed(lines) if path == at("EG1", "UId")), process)
        mine = {process: PROCESS}
        for operation, path, value in lines:
            if path == at("EG1", "BK4") and "A3" in value:
                value = value | {"A3": mine.get(value["A3"], "uid-other")}
            elif path.endswith(".A3"):
                value = mine.get(value, "uid-other")
            found.append((operation, path, value))
    return found


def counted(row):
    """MG-13, MG-34, MG-38: in every copy but the last of the whole row the platform drops a `+` of this key and a `-` of an event."""
    last = max((number for number, line in enumerate(row) if line == NEXT), default=-1)
    return [line for number, line in enumerate(row) if line != NEXT and not (number < last and (line[0], line[1]) in (("-", EVENT), ("+", CODE_IS_OFF)))]


def replayed(base, row):
    """None: a `+` brings a thing the base has. It says that it is new, so nobody wrote these lines over this base. What two lines bring is there twice."""
    made, brought = copy.deepcopy(base), set()
    for operation, path, value in counted(owned(row) if any(line[1] == at("EG1", "UId") for line in row) else row):
        if operation == "+" and isinstance(value, dict) and "UId" in value:
            there = made
            for step in path.split(".")[2:]:
                there = next((one for one in there if one["UId"] == step[2:-2]), {}) if step[0] == "[" else there.get(step) or ([] if step == path.rpartition(".")[2] else {})
            if (path, value["UId"]) not in brought and any(one["UId"] == value["UId"] for one in there):
                return None
            brought.add((path, value["UId"]))
        try:
            apply_op(made, operation, path, copy.deepcopy(value))
        except KeyError:
            pass
        except (AttributeError, TypeError):  # a key of something that is no thing: the reader cannot do that, and there is nothing to hold a state against
            return None
    return json.dumps({key: value for key, value in [("all", kept(made))] if value is not NONE}, sort_keys=True)


NONE = object()


def kept(said, where=()):
    """Without what a state leaves out, each by its place: who changed a thing and in which package, for that is whose it is; who made it, but for whether that is the copy, or the event process, it stands in; the change
    log, a virtual object and a raised event that are off, for the designer writes them or not. And a list or a thing with nothing in it, where the platform knows the key: it is the same as none."""
    nothing = said if where[:1] in (("Z7",), ("Z9",)) else NONE
    if isinstance(said, list):
        return [kept(one, (*where, "[]")) for one in said] or nothing
    if not isinstance(said, dict):
        return said
    found, place = {}, ".".join(where)
    for key, one in said.items():
        if (place, key) == ("EG1", "UId") or place in CHANGED.get(key, ()) or one is False and (place, key) in OFF:
            continue
        value = one == MADE[place] if key == "A3" and place in MADE else kept(one, (*where, key))
        if value is not NONE:
            found[key] = value
    return found or nothing


def state(row):
    copies = [[f'= MetaData.Schema.EG1.UId "{PROCESS}"']]
    for operation, path, value in row:
        if operation == "next":
            copies.append([])
        else:
            copies[-1].append(f"{operation} {path}" + ("" if operation == "-" else f" {json.dumps(value)}"))
    return state_of([read("x", {"metadata.json": "\n".join(lines).encode()}, {}, {}, OWN, True) for lines in copies], ["base"])


def judged(rows, pairs, over):
    """(how many of the pairs are said to be equal, the first ones that are not)"""
    states, made, equal, wrong = {row: state([line for line in row]) for row in rows}, {}, 0, []
    for one, other in pairs:
        if states[one].why or states[other].why or differences(states[one], states[other]):
            continue
        equal += 1
        for row in (one, other):
            if row not in made:
                made[row] = [replayed(base, [line for line in row]) for base in over]
        wrong += [(one, other, *case) for case in zip(over, made[one], made[other]) if None not in case[1:] and case[1] != case[2]][:1]
    return equal, wrong


class Line(tuple):
    """A line that can stand in a set: its values cannot."""
    def __hash__(self):
        return hash((self[0], self[1], json.dumps(self[2])))


def test_what_the_review_found():
    """M2, M5, M6, M7, M8 of the mathematician, and what two lines bring. Each pair makes two objects of some base."""
    columns, one, other = at("D2"), at("D2", (U,)), at("D2", (V,))
    brings, sets, again = ("+", columns, {"UId": U, "E2": 1}), ("=", one, {"UId": U, "E2": 3}), ("+", columns, {"UId": U, "E2": 2})
    over = list(bases(Random(2), 300))
    for first, second in (([], [("-", at("EG1", "B1", (U,)), None)]), ([], [("-", at("EG1"), None)]), ([], [("-", one, None), brings, ("-", one, None)]), ([("-", one, None), sets], [sets]), ([("=", one, {"UId": V})], [("=", one, {"UId": U})]),
                          ([("-", columns, None), sets, ("=", other, {"UId": V})], [("-", columns, None), ("=", other, {"UId": V}), sets]), ([("=", at("D20"), {"FA4": True})], [("=", at("D20", "FA4"), True)]),
                          ([("-", at("D20"), None), ("=", at("D20", "FA4"), True)], [("=", at("D20", "FA4"), True)]), ([("~", columns, [U, V])], [("~", columns, [U, V, U])]),
                          ([brings, again, ("~", columns, [V, U])], [brings, ("~", columns, [V, U]), again]), ([brings, again], [again, brings]), ([brings, again], [brings])):
        rows = [tuple(map(Line, row)) for row in (first, second)]
        assert judged(rows, [rows], over) == (0, []) and any(None not in pair and pair[0] != pair[1] for pair in zip(*([replayed(base, row) for base in over] for row in rows))), rows


def test_every_two_short_rows():
    for name, lines in ALPHABETS.items():
        lines, over = [Line(line) for line in lines], list(bases(Random(name), 30, lines))
        rows = [(), *((line,) for line in lines), *product(lines, repeat=2)]
        equal, wrong = judged(rows, combinations(rows, 2), over)
        assert not wrong, (name, len(wrong), *wrong[:3])
        assert equal > len(lines), (name, equal)


def test_longer_rows_and_what_is_almost_the_same():
    """A row, and the same with a line less, a line more, two turned round or one twice."""
    chance = Random(11)
    for name, lines in ALPHABETS.items():
        lines, over, pairs = [Line(line) for line in lines], list(bases(chance, 30, lines)), []
        for _ in range(1000):
            row = [chance.choice(lines) for _ in range(chance.randint(2, 6))]
            other, where = list(row), chance.randrange(len(row))
            match chance.randrange(4):
                case 0:
                    del other[where]
                case 1:
                    other.insert(where, chance.choice(lines))
                case 2:
                    other.insert(chance.randrange(len(row)), other.pop(where))
                case 3:
                    other.insert(chance.randrange(len(row)), row[where])
            pairs.append((tuple(row), tuple(other)))
        equal, wrong = judged({row for pair in pairs for row in pair}, pairs, over)
        assert not wrong, (name, len(wrong), *wrong[:3])
        assert equal > 60, (name, equal)


def test_two_copies_whose_order_is_no_matter_are_none_below_a_third():
    """What `comparing` takes an order by: two copies as the last ones, and below one that says nothing. Then no third one may make a difference of it, or it is a reason."""
    for name, lines in ALPHABETS.items():
        lines = [(Line(line),) for line in lines if line != NEXT]
        made = {row: state([line for number, one in enumerate(row) for line in ((NEXT,) * (number > 0) + one)]) for number in (2, 3) for row in product([(), *lines], repeat=number)}
        for one, other in combinations(lines, 2):
            tries = [(made[one, other], made[other, one]), (made[one, other, ()], made[other, one, ()])]
            if not any(differences(*pair) or pair[0].why != pair[1].why for pair in tries):
                for third in lines:
                    pair = made[one, other, third], made[other, one, third]
                    assert not differences(*pair) or all(each.why for each in pair), (name, one, other, third)


def test_equal_and_equal_is_equal():
    for name, lines in ALPHABETS.items():
        chance = Random(name)
        rows = [(), *((Line(line),) for line in lines), *(tuple(map(Line, chance.choices(lines, k=chance.randint(2, 3)))) for _ in range(120))]
        states = [made for made in map(state, rows) if not made.why]
        same = [{number for number, other in enumerate(states) if not differences(one, other)} for one in states]
        assert all(same[one] == same[other] for one, others in enumerate(same) for other in others), name
        assert all(one in others for one, others in enumerate(same))


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
