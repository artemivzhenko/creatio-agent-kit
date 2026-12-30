"""What a refresh has to do in one package, from values alone."""

from by_hand import look_of

from crt_ep.application.index.inputs import Now
from crt_ep.application.index.plan import INDEX_FORMAT, Changes, Known, Plan, complete, detect, must_rebuild, primary_culture
from crt_ep.domain.schema.identity import Identity, NodeId

ORDER, STATUS, SCRIPT, CODE, BINDING = (NodeId("UsrPkg", collection, name) for collection, name in (
    ("Schemas", "UsrOrder"), ("Schemas", "UsrStatus"), ("SqlScripts", "UsrView"), ("Files", "Files/cs/UsrCode.cs"), ("Data", "UsrOrder")))
DISK = {node: {f"{node.name}": [1, 1]} for node in (ORDER, STATUS, SCRIPT, CODE, BINDING)}
HEAD = {"format": INDEX_FORMAT, "registry": "object|sql", "platform": "8.3.2", "culture": "en-US", "names": "the names"}
FAR = "packages/UsrFar/x.js"
NOW = Now(look_of({FAR: [2, 2]}), {"UsrFar/Schemas/UsrBase": Identity("U1", "UsrBase", "EntitySchemaManager")})
GOOD, BEHIND = {"files": {FAR: [2, 2]}}, {"files": {FAR: [1, 1]}}  # what an item was made from


def planned(changes=Changes(), made_from=(), names="the names", culture="en-US", head=HEAD):
    """`made_from`: of the items it says otherwise than `GOOD` of."""
    return complete(changes, Known(head, DISK, dict.fromkeys(DISK, GOOD) | dict(made_from)), NOW, names, culture)


# ---------- why everything is read again ----------

def test_the_reasons_for_a_rebuild():
    assert not must_rebuild(HEAD, "object|sql", None) and not must_rebuild(HEAD, "object|sql", "8.3.2")
    for changed, registry, platform in (({}, "object", None), ({}, "object|sql", "8.2.3"), ({"format": INDEX_FORMAT - 1}, "object|sql", None), ({"registry": ""}, "object|sql", None)):
        assert must_rebuild(HEAD | changed, registry, platform), (changed, registry, platform)
    assert must_rebuild({}, "", None)  # a package nobody knows
    without = {key: value for key, value in HEAD.items() if key != "platform"}
    assert not must_rebuild(without, "object|sql", "") and must_rebuild(without, "object|sql", "8.3.2")


def test_the_primary_culture():
    tie = {"en-US": 5, "uk-UA": 5}
    for counts, of_project, expected in ((tie, None, "en-US"), ({"de-DE": 5, "uk-UA": 5}, None, "de-DE"), ({}, None, "en-US"), ({"uk-UA": 0, "en-US": 0}, None, "en-US"), (tie, "uk-UA", "uk-UA"),
                                         ({"en-US": 9, "uk-UA": 5}, "uk-UA", "en-US"), ({}, "uk-UA", "uk-UA"), (tie, "fr-FR", "en-US")):
        assert primary_culture(counts, of_project) == expected, (counts, of_project)


# ---------- what changed ----------

def test_what_changed():
    stored = {ORDER: DISK[ORDER], STATUS: {"UsrStatus": [1, 2]}, BINDING: DISK[BINDING], NodeId("UsrPkg", "Data", "UsrGone"): {}, NodeId("UsrPkg", "Schemas", "UsrOld"): {}}
    found = detect(DISK, stored, False)
    assert found == Changes((SCRIPT, CODE), (STATUS,), (NodeId("UsrPkg", "Schemas", "UsrOld"), NodeId("UsrPkg", "Data", "UsrGone")))  # bindings last
    assert detect(DISK, stored, True) == Changes((SCRIPT, CODE), (ORDER, STATUS, BINDING), found.removed) and found and not Changes()
    assert not detect(DISK, DISK, False) and detect({}, {}, True) == Changes()


# ---------- what follows ----------

def test_nothing_to_do():
    todo = planned()
    assert todo == Plan(Changes(), frozenset(), frozenset()) and not todo
    assert not complete(Changes(), Known(HEAD), NOW, "other names", "en-US")  # an empty package has no text to match


def test_a_changed_item_is_built_and_nobody_else():
    todo = planned(Changes(changed=(ORDER,)))
    assert todo.build == {ORDER} and todo.match == frozenset() and todo


def test_an_item_is_built_when_what_it_was_made_from_is_another():
    """It is no change of the package: the answer of `index` counts files."""
    todo = planned(made_from={CODE: BEHIND, BINDING: {"schemas": {"": {"usrbase": []}}}})
    assert todo == Plan(Changes(), frozenset({CODE, BINDING}), frozenset()) and todo


def test_other_names_match_all_that_is_kept():
    new, gone = NodeId("UsrPkg", "Schemas", "UsrNew"), STATUS
    todo = planned(Changes((new,), (ORDER,), (gone,)), {CODE: BEHIND, gone: BEHIND}, names="other names")
    assert todo.build == {new, ORDER, CODE} and todo.match == {SCRIPT, BINDING}
    assert planned(names="other names").match == set(DISK) and planned(Changes((new,), (), (gone,))).match == frozenset()  # a binding came or went: the names stand


def test_another_culture_builds_everything():
    """Every caption was read in the other one."""
    todo = planned(Changes((), (ORDER,), (STATUS,)), culture="uk-UA", names="other names")
    assert todo.changes == Changes((), (ORDER, SCRIPT, CODE, BINDING), (STATUS,)) and todo.build == set(DISK) - {STATUS} and todo.match == frozenset()


def test_a_package_nobody_knows():
    todo = complete(Changes(added=tuple(DISK)), Known(), NOW, "the names", "en-US")
    assert todo.changes == Changes(added=tuple(DISK)) and todo.build == set(DISK) and todo.match == frozenset()


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
