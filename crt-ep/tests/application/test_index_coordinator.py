"""One refresh of a workspace, with everything around it made of values: no disk, no SQLite, no reader of a kind."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

from by_hand import look_of

from crt_ep.application.index.coordinator import Parts, refresh
from crt_ep.application.index.plan import Changes
from crt_ep.application.ports.files import Text
from crt_ep.application.ports.kinds import Inputs, Item
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import Identity, NodeId

NOTHING = Inputs(frozenset(), frozenset(), frozenset(), frozenset(), {}, {}, True)


def schema(package, name):
    return NodeId(package, "Schemas", name)


def code(package, name):
    return NodeId(package, "Files", f"Files/{name}.cs")


class Files:
    """`disk`: {package: {item: text, a `Text`, or an error to raise}}; the size of a value is its version."""

    def __init__(self, disk, packages=None, *, on_text=None, on_names=None, cultures=None, refused=(), unread=()):
        self.disk, self.packages, self.is_one, self.unread = disk, tuple(packages or disk), len(packages or ()) == 1, frozenset(unread)
        self.read, self.looks, self.names_asked = [], 0, 0
        self.on_text, self.on_names, self.cultures, self.refused = on_text, on_names, cultures or {}, refused

    def look(self):
        """Every package has a string in two cultures. The size of a file is that of its value."""
        self.looks += 1

        def size(value):
            return len(value.text if isinstance(value, Text) else str(value)) + (isinstance(value, (Text, Exception)) * 1000)

        paths = {f"packages/{package}": None for package in self.disk}
        for package, items in self.disk.items():
            paths[f"packages/{package}/descriptor.json"] = [1, 1]
            if package in self.refused:
                continue
            for culture in self.cultures.get(package, {"uk-UA": 1, "en-US": 1}):
                paths[f"packages/{package}/Resources/UsrStrings.Entity/resource.{culture}.xml"] = [1, 1]
            for node, value in items.items():
                if node.collection == "SqlScripts":
                    paths[f"packages/{package}/SqlScripts/{node.name}/descriptor.json"] = [1, 1]
                name = {"Files": node.name, "SqlScripts": f"SqlScripts/{node.name}/x.sql"}.get(node.collection, f"{node.collection}/{node.name}/x.js")
                paths[f"packages/{package}/{name}"] = [size(value), 1]
        return look_of(paths, [f"packages/{package}/Schemas" for package in self.refused])

    def stamp(self, path):
        looks, found = self.looks, self.look().stamp(path)
        self.looks = looks
        return found

    def text(self, package, path):
        if self.on_text:
            self.on_text(package, path)
        if path.startswith("Resources/"):
            return Text('<Item Name="' * self.cultures.get(package, {"uk-UA": 1, "en-US": 1})[path.split(".")[-2]])
        if path.endswith("/descriptor.json"):
            return Text()
        self.read.append((package, path))
        value = next(value for node, value in self.disk[package].items() if node.name in path.split("/") or node.name == path)
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, Text) else Text(value)

    def package(self, package):
        return Package({"Name": package.upper(), "PackageVersion": "1.0", "DependsOn": [{"Name": "CrtBase"}]})

    def schemas(self, look):
        self.names_asked += 1
        if self.on_names:
            self.on_names()
        nodes = [node for package in look.folders for node in look.snapshot(package) if node.collection == "Schemas"]
        return {f"{node.package}/Schemas/{node.name}": Identity(f"u-{node.name}", node.name, "EntitySchemaManager") for node in nodes}, self.unread, frozenset()


class Kinds:
    """`inputs`: {item: what it asks for}, when that is anything."""

    def __init__(self):
        self.built, self.known, self.over_schemas, self.inputs = [], ("object", "csharp"), [], {}

    def names(self):
        return self.known

    def over(self, schemas):
        self.over_schemas.append(sorted(schemas))
        return self

    def build_item(self, node, files, culture, platform):
        self.built.append((node.package, node.name))
        kind = "sql" if node.collection == "SqlScripts" else "object" if node.collection == "Schemas" else "csharp"
        return Item(kind, summary=f"{culture} {platform}", manager="m"), self.inputs.get(node, NOTHING)


class Memory:
    refusals = (sqlite3.OperationalError, PermissionError)

    def __init__(self):
        self.rows, self.log, self.refuses, self.saves, self.is_reading = {}, [], (), 0, False

    @contextmanager
    def reading(self):
        self.is_reading = True
        try:
            yield
        finally:
            self.is_reading = False

    def head(self, package):
        return dict(self.rows.get(package, ({}, {}))[0])

    def files(self, package):
        return {node: entry["files"] for node, entry in self.rows[package][1].items()}

    def made_from(self, package):
        return {node: entry["made_from"] for node, entry in self.rows[package][1].items()}

    def entries(self, package):
        assert ("close",) not in self.log, "a closed store answered"
        self.log.append(("load", package))
        return dict(self.rows[package][1])

    def save(self, package, head, entries):
        assert not self.is_reading, "a reading holds the store meanwhile"
        if package in self.refuses:
            raise PermissionError(f"{package} is closed")
        self.log.append(("save", package))
        self.saves += 1
        self.rows[package] = head | {"save": self.saves}, entries

    def confirm(self, heads):
        self.log.append(("confirm", *heads))
        for package, head in heads.items():
            assert self.rows[package][0]["save"] == head["save"]
            self.rows[package] = head, self.rows[package][1]

    def packages(self):
        return set(self.rows)

    def forget(self, packages):
        self.log.append(("forget", *sorted(packages)))
        for package in packages:
            del self.rows[package]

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

    def seen(self):
        """Whether each package is in line with one and the same look."""
        return [head["seen"] == Files(self.disk).look().digest for head, _ in self.store.rows.values()]


def entry(world, node):
    return world.store.rows[node.package][1][node]


ORDER, READS, OTHER = schema("A", "UsrOrder"), code("B", "UsrReader"), code("C", "UsrOther")
EVERYTHING = [("A", "UsrOrder"), ("B", "Files/UsrReader.cs"), ("C", "Files/UsrOther.cs")]


# ---------- what is done ----------

def test_the_first_time_everything_is_built_and_saved_once():
    world = World()
    parts = world.parts()
    done = refresh(parts)
    assert parts.files.looks == 1 and parts.files.names_asked == 1 and world.kinds.over_schemas == [["A/Schemas/UsrOrder"]]  # once a call, not once a package
    assert world.store.log == [("save", "A"), ("save", "B"), ("save", "C")] and done.store is world.store and done.stale == "" and done.unseen == {}
    assert entry(world, READS)["refs"] == ["UsrOrder"] and world.seen() == [True] * 3
    head = world.store.head("B")
    assert all(isinstance(head.pop(digest), str) for digest in ("names", "strings", "seen")) and len({head["names"] for head, _ in world.store.rows.values()}) == 1
    assert head == {"registry": "object|csharp", "package": "B", "version": "1.0", "platform": "", "depends_on": ["CrtBase"], "uid": "", "depends_on_uids": [""], "descriptor": [1, 1], "culture": "en-US",
                    "cultures": {"en-US": 1, "uk-UA": 1}, "built": "2026-01-01T00:00:04", "seconds": 1.0, "save": 2}
    assert [state.changes for state in done.states] == [Changes(added=tuple(items)) for items in world.disk.values()]
    assert all("made_from" in entry for _, entries in world.store.rows.values() for entry in entries.values())


def test_the_entries_stand_in_the_order_of_the_store():
    world = World()
    world.disk["C"] = {NodeId("C", "Data", "UsrA"): "x", schema("C", "UsrZ"): "x", schema("C", "UsrB"): "x"}
    world.refresh()
    assert list(world.store.rows["C"][1]) == [schema("C", "UsrB"), schema("C", "UsrZ"), NodeId("C", "Data", "UsrA")]


def test_nothing_changed():
    """One look, and nothing is asked of it or of the store but the heads."""
    world = World()
    world.refresh()
    parts = world.parts()
    world.store.log.clear(), world.kinds.built.clear()
    done = refresh(parts)
    assert world.store.log == world.kinds.built == parts.files.read == [] and parts.files.names_asked == 0 and parts.files.looks == 1
    assert all(not state.changes and state.entries is None for state in done.states)
    done = world.refresh(whole=True)  # the report of the command counts them all
    assert world.store.log == [("load", "A"), ("load", "B"), ("load", "C")] and all(len(state.entries) == 1 for state in done.states)


def test_the_rows_of_the_others_stand():
    """They are held against the new look, and that is written down; nothing of them is loaded."""
    world = World()
    world.refresh()
    world.disk["A"][ORDER] = "xy"
    done = world.refresh()
    assert world.kinds.built == [("A", "UsrOrder")] and world.store.log == [("load", "A"), ("save", "A"), ("confirm", "B", "C")] and world.seen() == [True] * 3
    assert [bool(state.changes) for state in done.states] == [True, False, False] and world.refresh() and world.store.log == world.kinds.built == []


def test_an_item_follows_what_it_was_made_from():
    """Its package did not change, and says so."""
    world, far = World(), "packages/A/Schemas/UsrOrder/x.js"
    world.kinds.inputs[OTHER] = Inputs(frozenset({far}), frozenset(), frozenset(), frozenset(), {}, {}, True)
    world.refresh()
    world.disk["A"][ORDER] = "xy"
    done = world.refresh()
    assert world.kinds.built == [("A", "UsrOrder"), ("C", "Files/UsrOther.cs")] and not done.states[2].changes and entry(world, OTHER)["made_from"]["files"] == {far: [2, 1]}
    assert world.seen() == [True] * 3


def test_a_package_alone_is_held_against_all_with_one_look():
    """Its own change and that of another package are work for it, and no row of the other is touched."""
    world = World()
    world.refresh()
    for package, node, change in (("B", READS, ""), ("B", READS, " "), ("A", ORDER, " ")):
        world.disk[package][node] += change
        kept = {name: rows for name, rows in world.store.rows.items() if name != "B"}
        parts = world.parts("B")
        refresh(parts)
        assert parts.files.looks == 1 and parts.files.names_asked == bool(change) and {name: rows for name, rows in world.store.rows.items() if name != "B"} == kept, (package, change)
        refresh(parts := world.parts("B"))
        assert parts.files.looks == 1 and not parts.files.names_asked, (package, change)
    assert entry(world, READS)["refs"] == ["UsrOrder"]  # it lies in A


def test_a_neighbour_that_is_closed_is_said_and_stops_nothing():
    """Without a spare store as well; the package itself, closed, ends the call then."""
    world = World()
    world.refresh()
    world.disk["B"][READS] += " "
    parts = world.parts("B")
    parts.files.refused = ("A",)
    done = refresh(parts)
    assert list(done.unseen) == ["A"] and done.store is world.store and [state.package for state in done.states] == ["B"] and done.states[0].changes
    parts = world.parts("A")
    parts.files.refused = ("A",)
    try:
        refresh(parts)
        raise AssertionError("A was asked for")
    except OSError:
        pass


def test_a_name_that_went_or_came_is_looked_for_in_the_texts():
    """Of all packages, and no item is made again for it."""
    world = World()
    world.refresh()
    del world.disk["A"][ORDER]
    done = world.refresh()
    assert done.states[0].changes == Changes(removed=(ORDER,)) and world.store.rows["A"][1] == {} and entry(world, READS)["refs"] == [] and world.kinds.built == []
    world.disk["C"][OTHER] = "class UsrOther { }\nclass UsrOrder { }\n"
    world.refresh()
    assert entry(world, READS)["refs"] == [OTHER.name] and world.kinds.built == [("C", "Files/UsrOther.cs")] and world.seen() == [True] * 3


def test_a_csharp_edit_keeping_its_types_does_no_extra_work():
    world = World()
    helper = code("A", "UsrHelper")
    world.disk = {"A": {helper: "class UsrHelper {}", NodeId("A", "SqlScripts", "UsrView"): "select UsrHelper;"}, "B": {READS: "class UsrReader { UsrHelper h; }"}}
    world.refresh()
    world.disk["A"][helper] = "class UsrHelper { /* body edit */ }"
    parts = world.parts()
    world.store.log.clear(), world.kinds.built.clear()
    refresh(parts)
    assert world.store.log == [("load", "A"), ("save", "A"), ("confirm", "B")] and world.kinds.built == [("A", "Files/UsrHelper.cs")]
    assert not any(path == "SqlScripts/UsrView/x.sql" for _, path in parts.files.read) and parts.files.names_asked == 1


def test_an_object_and_a_script_of_one_name_are_two_items():
    world = World()
    world.refresh()
    script = NodeId("A", "SqlScripts", "UsrOrder")
    world.disk["A"] = {script: "x", ORDER: "x"}
    assert world.refresh().states[0].changes == Changes(added=(script,)) and list(world.store.rows["A"][1]) == [ORDER, script]
    assert world.kinds.built == [("A", "UsrOrder")]
    world.disk["A"][ORDER] = "xy"
    assert world.refresh().states[0].changes == Changes(changed=(ORDER,))
    world.disk["A"] = {script: "x"}
    assert world.refresh().states[0].changes == Changes(removed=(ORDER,)) and list(world.store.rows["A"][1]) == [script]


def test_a_version_a_registry_and_a_culture_make_everything_anew():
    world = World()
    world.disk["D"] = {}
    world.refresh()
    world.refresh(platform="8.3.2")
    assert world.kinds.built == EVERYTHING and entry(world, OTHER)["summary"] == "en-US 8.3.2" and [head["platform"] for head, _ in world.store.rows.values()] == ["8.3.2"] * 4  # an empty package too
    assert world.refresh() and world.refresh(platform="8.3.2") and world.kinds.built == world.store.log == []  # None keeps the version
    world.kinds.known = ("csharp", "object")
    assert world.refresh() and world.kinds.built == EVERYTHING
    world.refresh(culture="uk-UA")
    assert world.kinds.built == EVERYTHING and {head["culture"] for head, _ in world.store.rows.values()} == {"uk-UA"}
    assert world.refresh(rebuild=True) and world.kinds.built == EVERYTHING


def test_a_package_that_went_is_forgotten_by_a_call_for_all():
    world = World()
    world.refresh()
    del world.disk["B"]
    world.refresh("A")
    assert set(world.store.rows) == {"A", "B", "C"}
    world.refresh()
    assert world.store.log[-1] == ("forget", "B") and set(world.store.rows) == {"A", "C"}
    world.refresh()
    assert world.store.log == []


def test_the_cultures_are_counted_when_a_file_of_them_changed():
    world = World()
    world.refresh()
    asked = []
    files = Files(world.disk, on_text=lambda package, path: asked.append(path) if path.startswith("Resources/") else None)
    world.disk["A"][ORDER] = "xy"
    refresh(Parts(files, world.kinds, world.store, world.now))
    assert asked == []
    files.cultures = {"C": {"uk-UA": 5, "en-US": 1, "de-DE": 1}}
    refresh(Parts(files, world.kinds, world.store, world.now))
    assert len(asked) == 3 and world.store.head("C")["culture"] == "uk-UA" and entry(world, OTHER)["summary"] == "uk-UA "


# ---------- what is not in line ----------

def test_a_file_that_did_not_open_leaves_every_package_open():
    """Its types, its schema or its strings are missing somewhere, though it may open a moment later. The package it lies in says it, and the next call looks again."""
    world = World()
    helper, reader = code("A", "UsrHelper"), code("B", "UsrReader")
    world.disk = {"A": {helper: "class UsrHelper {}", ORDER: "x"}, "B": {reader: "class UsrReader { UsrHelper h; }"}}
    strings = "Resources/UsrStrings.Entity/resource.en-US.xml"
    for closed, who in ((helper.name, ["A", "B"]), (strings, ["A"]), ("Schemas/UsrOrder/descriptor.json", ["A", "B"])):
        asked = []

        def once(package, path):
            if (package, path) == ("A", closed) and not asked:
                asked.append(path)
                raise PermissionError("closed")

        world.store = Memory()
        files = Files(world.disk, on_text=once, unread={f"packages/A/{closed}"} if "Schemas" in closed else ())
        done = refresh(Parts(files, world.kinds, world.store, world.now))
        assert [package for package, (head, _) in world.store.rows.items() if not head["seen"]] == who and "error" not in entry(world, helper), closed
        said = f"packages/A/{closed}"
        behind = {helper.name: (), strings: (f"{said} could not be read",)}.get(closed, (f"{said} did not open or is another one now (UsrOrder)",))  # whose schema it is, the item itself cannot say
        assert (done.unread, [state.unsettled for state in done.states]) == (() if closed == strings else (said,), [behind, ()]) and not done.stale and not done.unseen, (closed, done.states)
        world.refresh()
        assert entry(world, reader)["refs"] == [helper.name] and world.store.head("A")["cultures"] == {"en-US": 1, "uk-UA": 1} and world.seen() == [True] * 2, closed


def test_an_item_that_is_behind_right_after_it_was_made_is_said():
    """The disk moved meanwhile, or the look does not answer as the disk does. The item is made again in the next call, and nobody else."""
    world = World()
    world.kinds.inputs[OTHER] = Inputs(frozenset(), frozenset(), frozenset(), frozenset(), {("packages", "*"): frozenset({"UsrLate"})}, {}, True)
    for built in (EVERYTHING, EVERYTHING[2:], EVERYTHING[2:]):
        done = world.refresh()
        assert built is EVERYTHING or world.store.log == [("load", "C"), ("save", "C")]  # the others are in line, and that is written down
        assert world.kinds.built == built and [state.unsettled for state in done.states] == [(), (), ("* in packages (Files/UsrOther.cs)",)] and world.seen() == [True, True, False]
    world.kinds.inputs.clear()
    world.refresh()
    assert world.seen() == [True] * 3


def test_a_kept_item_whose_text_does_not_open_is_tried_again():
    """The names changed, and nobody knows whether it has the new one."""
    world = World()
    world.disk["B"][READS] = "class UsrReader { UsrLate l; }"
    world.refresh()
    world.disk["C"][code("C", "UsrLate")] = "class UsrLate { }"
    asked = []

    def closed(package, path):
        asked.append(path)
        if path == READS.name and asked.count(path) > 1:  # it opened for its types
            raise PermissionError("closed")

    done = refresh(Parts(Files(world.disk, on_text=closed), world.kinds, world.store, world.now))
    assert done.states[1].unsettled == (f"packages/B/{READS.name} did not open or is another one now ({READS.name})",) and world.seen() == [True, False, True]
    world.refresh()
    assert entry(world, READS)["refs"] == ["Files/UsrLate.cs"] and world.seen() == [True] * 3


def test_an_unreadable_csharp_file_has_no_types_and_the_refresh_goes_on():
    for unreadable, is_seen in ((PermissionError("closed"), False), (Text(refused="UTF-16; the platform reads UTF-8", where="Files/UsrHelper.cs"), True)):
        world = World()
        helper = code("A", "UsrHelper")
        world.disk = {"A": {helper: "class UsrHelper {}"}, "B": {READS: "class UsrReader { UsrHelper h; }"}}
        world.refresh()
        assert entry(world, READS)["refs"] == [helper.name]
        world.disk["A"][helper] = unreadable
        world.refresh()
        assert entry(world, READS)["refs"] == [] and world.seen() == [is_seen] * 2


def test_a_file_saved_before_any_reading_of_it():
    """Whichever reading it was, the call after it has the new types: the look is older than all of them."""
    provider, reads = code("A", "UsrProvider"), []
    for saved_before in range(9):
        world = World()
        world.disk = {"A": {provider: "class UsrOld {}"}, "B": {READS: "class UsrReader { UsrNew n; }"}}
        world.refresh()
        world.disk["A"][provider] = "class UsrOld { }"
        asked = []

        def save(package, path):
            if path == provider.name:
                asked.append(path)
                if len(asked) == saved_before:
                    world.disk["A"][provider] = "class UsrNew { public int x; }"

        refresh(Parts(Files(world.disk, on_text=save), world.kinds, world.store, world.now))
        reads.append(len(asked))
        if saved_before and len(asked) >= saved_before:
            world.refresh()
            assert entry(world, READS)["refs"] == [provider.name] and world.seen() == [True] * 2, saved_before
    assert max(reads) >= 2, reads


# ---------- what is refused ----------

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
    assert world.kinds.built == EVERYTHING[1:] and list(world.store.rows) == ["A", "B", "C"] and world.seen() == [True] * 3


def test_a_store_that_refuses_with_a_spare_one():
    """The way of a question. A refusal in the middle: the packages after it are refreshed and saved all the same, and the spare store gets every package as it is
    now. What was not saved is behind in the next call, and nobody has to remember that."""
    world = World()
    world.refresh()
    new = code("B", "UsrNew")
    world.disk["A"][ORDER], world.disk["B"][new], world.disk["C"][OTHER] = "xy", "class UsrNew { }", "class UsrOther { UsrNew n; }"
    world.store.refuses, spare = ("B",), Memory()
    done = world.refresh(spare=lambda: spare)
    assert done.stale == "B is closed" and done.unseen == {} and done.store is spare and list(spare.rows) == ["A", "B", "C"]
    assert done.states[1].changes == Changes(added=(new,)) and new in spare.rows["B"][1] and new not in world.store.rows["B"][1]
    assert spare.rows["C"][1][OTHER]["refs"] == [new.name] == entry(world, OTHER)["refs"] and world.seen() == [True, False, True]
    world.store.refuses = ()
    world.refresh()
    assert new in world.store.rows["B"][1] and world.kinds.built == [("B", new.name)] and world.seen() == [True] * 3


def test_a_refusal_without_a_message_is_still_a_refusal():
    """Also after one that said something: the call was not whole, and says so."""
    for errors in ((PermissionError(),), (PermissionError("closed"), PermissionError())):
        world, spare = World(), Memory()
        world.disk["A"][schema("A", "UsrNew")] = "x"
        left = list(errors)

        def save(package, head, entries):
            raise left.pop(0) if len(left) > 1 else left[0]

        world.store.save = save
        done = world.refresh(spare=lambda: spare)
        assert done.stale == "PermissionError" and done.store is spare, errors


def test_the_fallback_copies_unchanged_packages_before_closing_the_store():
    """Repairs M13: unchanged packages are loaded from the main store into the spare store before the main reader is closed."""
    world = World()
    world.refresh()
    world.disk["B"][NodeId("B", "Data", "UsrRows")] = "x"
    world.store.refuses = ("B",)
    done = world.refresh(spare=Memory)
    assert done.stale == "B is closed" and list(done.store.rows) == ["A", "B", "C"]
    assert ORDER in done.store.rows["A"][1] and OTHER in done.store.rows["C"][1]
    assert NodeId("B", "Data", "UsrRows") in done.store.rows["B"][1] and world.store.log[-1] == ("close",)


def test_a_store_that_does_not_answer_is_a_refusal():
    """In the middle of a package, or without a spare store. What is not known of the package is not taken for an empty one."""
    world = World()
    world.refresh(platform="8.3.2")
    world.disk["A"][ORDER] = "xy"
    real, asked, spare = world.store.head, [], Memory()

    def head(package):
        asked.append(package)
        if package == "A" and asked.count("A") == 2:
            raise sqlite3.OperationalError("database is locked")
        return real(package)

    world.store.head = head
    try:
        world.refresh()
        raise AssertionError("it must be said")
    except sqlite3.OperationalError:
        pass
    asked.clear()
    done = world.refresh(spare=lambda: spare)
    assert done.stale == "database is locked" and done.unseen == {} and done.store is spare and ("save", "A") not in world.store.log
    assert spare.rows["A"][1][ORDER]["summary"] == "en-US 8.3.2" and world.store.rows["A"][1][ORDER]["files"] != spare.rows["A"][1][ORDER]["files"] and world.seen() == [False, True, True]
    world.refresh()
    assert world.seen() == [True] * 3 and world.store.head("A")["platform"] == "8.3.2"


def test_a_store_that_is_closed_to_us_is_not_a_closed_package():
    """The answer is made from the disk. When the descriptor of the package does not open either, both are said and it stays as it was last seen. The store refuses once:
    one that refuses for good has no rows for the second case."""
    for question in ("head", "files", "made_from", "entries"):
        for is_package_closed in (False, True):
            world, spare = World(), Memory()
            world.refresh()
            world.disk["A"][ORDER] = "xy"
            parts, real, described = world.parts(), getattr(world.store, question), Files.package

            refused = []

            def closed(package):
                if world.store.is_reading and package == "A" and not refused:
                    refused.append(package)
                    raise PermissionError("the store is closed")
                return real(package)

            def package(name):
                if is_package_closed and name == "A":
                    raise PermissionError("descriptor.json is closed")
                return described(parts.files, name)

            setattr(world.store, question, closed)
            parts.files.package = package
            done = refresh(parts, spare=lambda: spare)
            assert done.stale == "the store is closed" and done.unseen == ({"A": "descriptor.json is closed"} if is_package_closed else {}), (question, done.stale, done.unseen)
            assert spare.rows["A"][1][ORDER]["files"] == {"Schemas/UsrOrder/x.js": [1 if is_package_closed else 2, 1]}, (question, is_package_closed)


def test_a_package_that_cannot_be_looked_at_stays_as_it_was_last_seen():
    """It is named, and the store is not to blame. Its names are those that were known, no package is in line with such a look, and the first look that sees it is
    enough. Without a spare store the error goes to the caller."""
    world = World()
    provider, user = code("A", "UsrProvider"), code("A", "UsrUser")
    world.disk = {"A": {provider: "class UsrOld {}", user: "class UsrUser { UsrReader r; }"}, "B": {READS: "class UsrReader { UsrNewType n; }"}}
    world.refresh()
    world.disk["A"][provider] = "class UsrNewType {}"

    def closed():
        return Parts(Files(world.disk, refused=("B",)), world.kinds, world.store, world.now)

    try:
        refresh(closed())
        raise AssertionError("without spare, it must be raised")
    except PermissionError as error:
        assert str(error) == "packages/B/Schemas is closed to us"
    spare = Memory()
    done = refresh(closed(), spare=lambda: spare)
    assert done.unseen == {"B": "packages/B/Schemas is closed to us"} and done.stale == "" and done.unread == () and done.store is spare
    assert provider in spare.rows["A"][1] and spare.rows["B"][1][READS]["refs"] == [] and spare.rows["A"][1][user]["refs"] == [READS.name] == entry(world, user)["refs"]
    assert world.store.head("A")["seen"] == ""
    world.refresh()
    assert entry(world, READS)["refs"] == [provider.name] and world.seen() == [True] * 2


def test_a_package_whose_descriptor_does_not_open_is_named():
    """The others are refreshed, and the store is well. None of its items is built for nothing."""
    world = World()
    world.refresh()
    world.disk["B"][READS] += " "
    world.disk["C"][OTHER] += " "
    parts, spare = world.parts(), Memory()
    parts.files.package = lambda package, real=parts.files.package: real(package) if package != "B" else (_ for _ in ()).throw(PermissionError("descriptor.json is closed"))
    done = refresh(parts, spare=lambda: spare)
    assert done.unseen == {"B": "descriptor.json is closed"} and world.kinds.built[3:] == [("C", "Files/UsrOther.cs")] and done.stale == "" and world.seen() == [True, False, True]
    world.refresh()
    assert world.seen() == [True] * 3


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
