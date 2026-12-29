"""What a refresh has to do in one package, from values alone."""

from crt_ep.application.index.plan import INDEX_FORMAT, Changes, FirstLook, complete, detect, first_look, must_rebuild, primary_culture, read_again
from crt_ep.domain.schema.identity import Identity, NodeId, Reference

ORDER, STATUS, SCRIPT, CODE, BINDING = (NodeId("UsrPkg", collection, name) for collection, name in (
    ("Schemas", "UsrOrder"), ("Schemas", "UsrStatus"), ("SqlScripts", "UsrView"), ("Files", "Files/cs/UsrCode.cs"), ("Data", "UsrOrder")))
DISK = {node: {f"{node.name}": [1, 1]} for node in (ORDER, STATUS, SCRIPT, CODE, BINDING)}
HEAD = {"format": INDEX_FORMAT, "registry": "object|sql", "platform": "8.3.2", "culture": "en-US"}
SCHEMAS = [Identity("u1", "UsrOrder", "EntitySchemaManager"), Identity("u2", "UsrChild", "EntitySchemaManager", Reference("u1", "UsrOrder"))]


def entry(kind="object", *refs):
    return {"kind": kind, "refs": list(refs)}


ENTRIES = {ORDER: entry(), STATUS: entry(), SCRIPT: entry("sql", "UsrOrder"), CODE: entry("csharp", "UsrChild"), BINDING: {"refs": []}}


def planned(changes, told=frozenset(), rebuild=False, head=HEAD, culture="en-US", disk=DISK, entries=ENTRIES, types=()):
    look = FirstLook(changes, told, rebuild, has_new_format=False)
    assert not look.is_empty
    return complete(look, disk, entries, head, culture, SCHEMAS, dict(types))


# ---------- why everything is read again ----------

def test_the_reasons_for_a_rebuild():
    assert not must_rebuild(HEAD, "object|sql", None) and not must_rebuild(HEAD, "object|sql", "8.3.2")
    for changed, registry, platform in (({}, "object", None), ({}, "object|sql", "8.2.3"), ({"format": INDEX_FORMAT - 1}, "object|sql", None), ({"registry": ""}, "object|sql", None)):
        assert must_rebuild(HEAD | changed, registry, platform), (changed, registry, platform)
    assert must_rebuild({}, "", None)  # a package nobody knows
    without = {key: value for key, value in HEAD.items() if key != "platform"}
    assert not must_rebuild(without, "object|sql", "") and must_rebuild(without, "object|sql", "8.3.2")


def test_another_culture_is_a_reason_as_well():
    todo = planned(Changes(changed=(ORDER,)), culture="uk-UA")
    assert todo.changes == Changes(changed=(ORDER, STATUS, SCRIPT, CODE, BINDING)) and todo.match == () and todo.touched == frozenset()  # a rebuild tells nobody (M8)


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


def test_when_there_is_nothing_to_do():
    def look(disk=DISK, stored=DISK, head=HEAD, told=frozenset(), registry="object|sql", platform=None, rebuild=False):
        return first_look(disk, stored, head, told, registry, platform, rebuild)

    assert look() == FirstLook(Changes(), frozenset(), False, False) and look().is_empty
    assert look({}, {}, rebuild=True).is_empty and look({}, {}, platform="8.2.3").is_empty  # an empty package skips even a forced rebuild (M3)
    told, renewed = look(told=frozenset({"usrorder"})), look({}, {}, head={})
    assert not told.is_empty and told.told == {"usrorder"} and not told.rebuild and not renewed.is_empty and renewed.has_new_format
    assert look(stored={}).changes == Changes(added=tuple(DISK)) and not look(stored={}).rebuild
    for reason in ({"rebuild": True}, {"platform": "8.2.3"}, {"registry": "object"}, {"head": {}}):  # the caller's, and those of the head
        assert look(**reason).rebuild and look(**reason).changes == Changes(changed=tuple(DISK)), reason


# ---------- what follows ----------

def test_a_changed_object_stands_for_its_descendants_and_is_told():
    todo = planned(Changes(changed=(ORDER,)))
    assert todo.names == {"usrorder", "usrchild"} and todo.touched == {"usrorder"} and todo.match == ()  # no name came or went
    assert read_again(todo, ENTRIES, ENTRIES) == {SCRIPT, CODE}


def test_another_kind_that_changed_is_nobody_elses_matter():
    todo = planned(Changes(changed=(SCRIPT, BINDING)))
    assert todo.names == todo.touched == frozenset() and read_again(todo, ENTRIES, ENTRIES) == set()


def test_a_name_that_came_or_went():
    entries = {node: value for node, value in ENTRIES.items() if node != SCRIPT} | {NodeId("UsrPkg", "Schemas", "UsrOld"): entry()}
    todo = planned(Changes((SCRIPT,), (STATUS,), (NodeId("UsrPkg", "Schemas", "UsrOld"),)), entries=entries)
    assert todo.match == (ORDER, CODE, BINDING) and todo.touched == {"usrview", "usrold", "usrstatus"}  # all that stay are matched again
    assert planned(Changes(added=(BINDING,)), entries={ORDER: entry()}).touched == frozenset()  # no text names a binding


def test_an_item_that_stops_or_starts_to_name_it_is_read_again():
    todo = planned(Changes(added=(STATUS,)), entries={ORDER: entry(), CODE: entry("csharp", "UsrStatus"), SCRIPT: entry("sql")})
    before = {ORDER: entry(), CODE: entry("csharp", "UsrStatus"), SCRIPT: entry("sql"), BINDING: {"error": "x"}}
    after = {ORDER: entry(), CODE: entry("csharp"), SCRIPT: entry("sql", "USRSTATUS"), BINDING: {"error": "x"}}
    assert read_again(todo, before, after) == {CODE, SCRIPT}


def test_what_another_package_told():
    todo = planned(Changes(), told=frozenset({"usrorder"}), head=HEAD | {"touched": ["usrold"]})
    assert todo.match == tuple(ENTRIES) and todo.names == {"usrorder", "usrchild"} and todo.touched == {"usrold"}  # it is not passed on; what is owed stays owed


def test_a_csharp_type_that_moved_matches_again_and_tells_others():
    entries = ENTRIES | {CODE: entry("csharp", "UsrChild") | {"types": ["usrold", "usrkept"]}}
    same = planned(Changes(changed=(CODE,)), entries=entries, types={CODE: ["usrkept", "usrold"]})
    assert same.match == () and same.names == same.touched == frozenset()  # text changed, types did not
    arrived = planned(Changes(changed=(CODE,)), entries=entries, types={CODE: ["usrkept", "usrnew", "usrold"]})
    assert arrived.match == (ORDER, STATUS, SCRIPT, BINDING) and arrived.names == frozenset() and arrived.touched == {"usrnew"}
    left = planned(Changes(changed=(CODE,)), entries=entries, types={CODE: ["usrkept"]})
    assert left.match == (ORDER, STATUS, SCRIPT, BINDING) and left.names == frozenset() and left.touched == {"usrold"}
    swapped = planned(Changes(changed=(CODE,)), entries=entries, types={CODE: ["usrkept", "usrnew"]})
    assert swapped.match == (ORDER, STATUS, SCRIPT, BINDING) and swapped.names == frozenset() and swapped.touched == {"usrold", "usrnew"}
    collides = planned(Changes(changed=(CODE,)), entries=entries, types={CODE: ["usrkept", "usrold", "usrorder"]})
    assert collides.match == (ORDER, STATUS, SCRIPT, BINDING) and collides.names == frozenset() and collides.touched == {"usrorder"}  # moved types do not enter `names` or descendants
    removed = planned(Changes(removed=(CODE,)), entries=entries, disk={node: stats for node, stats in DISK.items() if node != CODE})
    assert removed.names == {"files/cs/usrcode.cs"} and removed.touched == {"files/cs/usrcode.cs", "usrkept", "usrold"}
    added = planned(Changes(added=(CODE,)), entries={node: value for node, value in ENTRIES.items() if node != CODE}, types={CODE: ["usrfresh"]})
    assert added.names == {"files/cs/usrcode.cs"} and added.touched == {"files/cs/usrcode.cs", "usrfresh"}
    rebuilt = planned(Changes(changed=(CODE,)), entries=entries, rebuild=True, types={CODE: ["usrkept", "usrnew"]})
    assert rebuilt.match == () and rebuilt.names == frozenset() and rebuilt.touched == {"usrold", "usrnew"}
    other_culture = planned(Changes(changed=(CODE,)), entries=entries, culture="uk-UA", types={CODE: ["usrkept", "usrnew"]})
    assert other_culture.match == () and other_culture.touched == {"usrold", "usrnew"}
    rebuilt_same = planned(Changes(changed=(CODE,)), entries=entries, rebuild=True, types={CODE: ["usrkept", "usrold"]})
    assert rebuilt_same.touched == frozenset()
    cold = planned(Changes(added=tuple(DISK)), entries={}, head={}, rebuild=True, types={CODE: ["usrfresh"]})
    assert cold.match == () and cold.touched == frozenset()  # a package without old entries tells nothing


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
