"""One refresh of a workspace, with everything around it made of values: no disk, no SQLite, no reader of a kind."""

from datetime import datetime, timedelta

from crt_ep.application.index.coordinator import Parts, refresh
from crt_ep.application.index.plan import Changes
from crt_ep.application.ports.files import Text
from crt_ep.application.ports.kinds import Item
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity, NodeId


def schema(package, name):
    return NodeId(package, "Schemas", name)


def code(package, name):
    return NodeId(package, "Files", f"Files/{name}.cs")


class Files:
    """`disk`: {package: {item: text}}; the size of a text is its version."""

    def __init__(self, disk, packages=None):
        self.disk, self.packages, self.forgotten = disk, tuple(packages or disk), 0

    def all_packages(self):
        return set(self.disk)

    def snapshot(self, package):
        return {node: {node.name if node.collection == "Files" else f"{node.collection}/{node.name}/x.js": [len(text), 1]} for node, text in self.disk[package].items()}

    def text(self, package, path):
        return Text(next(text for node, text in self.disk[package].items() if node.name in path.split("/") or node.name == path))

    def package(self, package):
        return Package({"Name": package.upper(), "PackageVersion": "1.0", "DependsOn": [{"Name": "CrtBase"}]})

    def cultures(self, package):
        return {"uk-UA": 1, "en-US": 1}

    def resources(self, node):
        return None

    def identities(self):
        return [Identity(f"u-{node.name}", node.name, "EntitySchemaManager") for items in self.disk.values() for node in items if node.collection == "Schemas"]

    def scripts(self):
        return []

    def code(self):
        return [(package, node.name) for package, items in self.disk.items() for node in items if node.collection == "Files"]

    def forget(self):
        self.forgotten += 1


class Kinds:
    def __init__(self):
        self.built, self.known, self.forgotten = [], ("object", "csharp"), 0

    def names(self):
        return self.known

    def build_item(self, node, files, culture, platform):
        self.built.append((node.package, node.name))
        return Item("object" if node.collection == "Schemas" else "csharp", summary=f"{culture} {platform}", manager="m"), None

    def forget(self):
        self.forgotten += 1


class Memory:
    refusals = (PermissionError,)

    def __init__(self):
        self.rows, self.log, self.refuses = {}, [], ()

    def head(self, package):
        return self.rows.get(package, ({}, {}))[0]

    def files(self, package):
        return {node: entry["files"] for node, entry in self.rows[package][1].items()}

    def entries(self, package):
        assert ("close",) not in self.log, "a closed store answered"
        self.log.append(("load", package))
        return dict(self.rows[package][1])

    def save(self, package, head, entries):
        if package in self.refuses:
            raise PermissionError(f"{package} is closed")
        self.log.append(("save", package))
        self.rows[package] = head, entries

    def acknowledge(self, package, names):
        head, entries = self.rows[package]
        left = sorted(set(head["touched"]) - names)
        self.rows[package] = {key: value for key, value in head.items() if key != "touched"} | ({"touched": left} if left else {}), entries
        self.log.append(("told", package))

    def close(self):
        self.log.append(("close",))


class World:
    """Package A has an object, B a class that names it, C nothing to do with either."""

    def __init__(self):
        self.disk = {"A": {schema("A", "UsrOrder"): "x"}, "B": {code("B", "UsrReader"): "class UsrReader { UsrOrder o; }"}, "C": {code("C", "UsrOther"): "class UsrOther { }"}}
        self.kinds, self.store, self.clock = Kinds(), Memory(), datetime(2026, 1, 1)

    def now(self):
        self.clock += timedelta(seconds=1)
        return self.clock

    def parts(self, *packages, **given):
        return Parts(Files(self.disk, packages), self.kinds, self.store, self.now, **given)

    def refresh(self, *packages, culture=None, **given):
        self.store.log.clear()
        self.kinds.built.clear()
        return refresh(self.parts(*packages, culture=culture), **given)


def test_the_first_time_everything_is_built_and_saved_once():
    world = World()
    parts = world.parts()
    done = refresh(parts)
    assert parts.files.forgotten == world.kinds.forgotten == 1  # once a call, not once a package
    assert world.store.log == [("save", "A"), ("save", "B"), ("save", "C")] and done.store is world.store and done.stale == ""
    head, entries = world.store.rows["B"]
    assert entries[code("B", "UsrReader")]["refs"] == ["UsrOrder"]
    assert head == {"format": 9, "registry": "object|csharp", "package": "B", "version": "1.0", "platform": "", "depends_on": ["CrtBase"], "culture": "en-US",
                    "cultures": {"en-US": 1, "uk-UA": 1}, "built": "2026-01-01T00:00:04", "seconds": 1.0}
    assert [state.changes for state in done.first] == [Changes(added=tuple(items)) for items in world.disk.values()]


def test_the_entries_stand_in_the_order_of_the_store():
    world = World()
    world.disk["C"] = {NodeId("C", "Data", "UsrA"): "x", schema("C", "UsrZ"): "x", schema("C", "UsrB"): "x"}
    world.refresh()
    assert list(world.store.rows["C"][1]) == [schema("C", "UsrB"), schema("C", "UsrZ"), NodeId("C", "Data", "UsrA")]


def test_nothing_changed():
    world = World()
    world.refresh()
    done = world.refresh()
    assert world.store.log == world.kinds.built == [] and all(not state.changes and state.entries is None for state in done.states)
    done = world.refresh(whole=True)  # the report of the command counts them all
    assert world.store.log == [("load", "A"), ("load", "B"), ("load", "C")] and all(len(state.entries) == 1 for state in done.first)


def test_what_one_package_changed_is_told_to_the_others_and_then_forgotten():
    world = World()
    world.refresh()
    world.disk["A"][schema("A", "UsrOrder")] = "xy"
    done = world.refresh()
    assert world.kinds.built == [("A", "UsrOrder"), ("B", "Files/UsrReader.cs")]  # C is told as well and has nothing to read again
    assert world.store.log == [("load", "A"), ("save", "A"), ("load", "B"), ("save", "B"), ("load", "C"), ("save", "C"), ("told", "A")]
    assert "touched" not in world.store.rows["A"][0] and [bool(state.changes) for state in done.first] == [True, False, False]
    assert world.refresh() and world.store.log == world.kinds.built == []


def test_a_package_refreshed_alone_still_owes_its_change():
    world = World()
    world.refresh()
    world.disk["A"][schema("A", "UsrOrder")] = "xy"
    world.refresh("A")
    assert world.store.rows["A"][0]["touched"] == ["usrorder"] and world.kinds.built == [("A", "UsrOrder")]
    world.refresh()
    assert world.kinds.built == [("B", "Files/UsrReader.cs")] and "touched" not in world.store.rows["A"][0]


def test_an_item_that_went_takes_the_references_to_it_along():
    world = World()
    world.refresh()
    del world.disk["A"][schema("A", "UsrOrder")]
    done = world.refresh()
    assert done.first[0].changes == Changes(removed=(schema("A", "UsrOrder"),)) and world.store.rows["A"][1] == {}
    assert world.store.rows["B"][1][code("B", "UsrReader")]["refs"] == [] and world.kinds.built == [("B", "Files/UsrReader.cs")]


def test_an_object_and_a_script_of_one_name_are_two_items():
    world = World()
    world.refresh()
    order, script = schema("A", "UsrOrder"), NodeId("A", "SqlScripts", "UsrOrder")
    world.disk["A"] = {script: "x", order: "x"}
    assert world.refresh().first[0].changes == Changes(added=(script,)) and list(world.store.rows["A"][1]) == [order, script]
    assert world.kinds.built == [("A", "UsrOrder"), ("B", "Files/UsrReader.cs")]  # the name means something else now: who says it is read again
    world.disk["A"][order] = "xy"
    assert world.refresh().first[0].changes == Changes(changed=(order,))
    world.disk["A"] = {script: "x"}
    assert world.refresh().first[0].changes == Changes(removed=(order,)) and list(world.store.rows["A"][1]) == [script]


def test_a_version_a_registry_and_a_culture_make_everything_anew():
    world = World()
    world.refresh()
    everything = [("A", "UsrOrder"), ("B", "Files/UsrReader.cs"), ("C", "Files/UsrOther.cs")]
    world.refresh(platform="8.3.2")
    assert world.kinds.built == everything and world.store.rows["C"][1][code("C", "UsrOther")]["summary"] == "en-US 8.3.2" and world.store.rows["C"][0]["platform"] == "8.3.2"
    assert world.refresh() and world.refresh(platform="8.3.2") and world.kinds.built == []  # None keeps the version
    world.kinds.known = ("csharp", "object")
    assert world.refresh() and world.kinds.built == everything
    world.refresh(culture="uk-UA")
    assert world.kinds.built == []  # the culture is looked at only when something changed (M3)
    world.disk["C"][code("C", "UsrOther")] += " "
    world.refresh(culture="uk-UA")
    assert world.kinds.built == [("C", "Files/UsrOther.cs")] and world.store.rows["C"][0]["culture"] == "uk-UA"
    assert world.refresh(rebuild=True) and world.kinds.built == everything


def test_a_store_that_refuses_without_a_spare_one():
    """The way of the command `index`: the error reaches the caller. What was saved before stays, and the next refresh completes the rest. So there is
    no report with a refusal in its middle."""
    world = World()
    world.store.refuses = ("B",)
    try:
        world.refresh()
        raise AssertionError("it must be said")
    except PermissionError as error:
        assert str(error) == "B is closed"
    assert list(world.store.rows) == ["A"] and world.store.log == [("save", "A")]
    world.store.refuses = ()
    world.refresh()
    assert world.kinds.built == [("B", "Files/UsrReader.cs"), ("C", "Files/UsrOther.cs")] and list(world.store.rows) == ["A", "B", "C"]


def test_a_store_that_refuses_with_a_spare_one():
    """The way of a question. A refusal in the middle: the packages after it are refreshed and saved all the same, nobody is told that all is well, and the
    spare store gets every package as it is now. `first` holds the refused one as it is as well: the others were told what changed in it."""
    world = World()
    world.refresh()
    world.disk["A"][schema("A", "UsrOrder")], world.disk["B"][code("B", "UsrNew")], world.disk["C"][code("C", "UsrOther")] = "xy", "class UsrNew { }", "class UsrOther { UsrNew n; }"
    world.store.refuses, spare = ("B",), Memory()
    done = world.refresh(spare=lambda: spare)
    assert done.stale == "B is closed" and done.store is spare and list(spare.rows) == ["A", "B", "C"]
    assert done.first[1].changes == Changes(added=(code("B", "UsrNew"),)) and done.first[1].touched == {"files/usrnew.cs"}
    assert code("B", "UsrNew") in spare.rows["B"][1] and code("B", "UsrNew") not in world.store.rows["B"][1]
    assert spare.rows["C"][1][code("C", "UsrOther")]["refs"] == ["Files/UsrNew.cs"] == world.store.rows["C"][1][code("C", "UsrOther")]["refs"]
    assert world.store.rows["A"][0]["touched"] == ["usrorder"] and not any(line[0] == "told" for line in world.store.log)  # still owed: B has to hear it again
    world.store.refuses = ()
    world.refresh()
    assert code("B", "UsrNew") in world.store.rows["B"][1] and not any("touched" in head for head, _ in world.store.rows.values())


def test_the_fallback_loads_an_unchanged_package_from_a_closed_store():
    """A known defect that this run keeps (M13, S72-T05): the reader is closed before the packages nobody loaded are taken over."""
    world = World()
    world.refresh()
    world.disk["B"][NodeId("B", "Data", "UsrRows")] = "x"
    world.store.refuses = ("B",)
    try:
        world.refresh(spare=Memory)
        raise AssertionError("repaired? then M13 leaves the list")
    except AssertionError as error:
        assert str(error) == "a closed store answered"


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
