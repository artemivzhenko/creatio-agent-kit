"""One refresh of a workspace, with everything around it made of values: no disk, no SQLite, no reader of a kind."""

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

    def __init__(self, disk, packages=None, *, on_text=None, on_names=None, cultures=None, refused=()):
        self.disk, self.packages = disk, tuple(packages or disk)
        self.read, self.looks, self.names_asked = [], [], 0
        self.on_text, self.on_names, self.cultures, self.refused = on_text, on_names, cultures or {}, refused

    def all_packages(self):
        return set(self.disk)

    def look(self, only=None):
        """Every package has a string in two cultures. The size of a file is that of its value."""
        self.looks.append(only)

        def size(value):
            return len(value.text if isinstance(value, Text) else str(value)) + (isinstance(value, (Text, Exception)) * 1000)

        paths = {f"packages/{package}": None for package in self.disk}
        for package, items in self.disk.items():
            if only and package not in only:
                continue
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
        return look_of(paths, [f"packages/{package}/Schemas" for package in self.refused if not only or package in only])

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
        return {f"{package}/Schemas/{node.name}": Identity(f"u-{node.name}", node.name, "EntitySchemaManager") for package in look.folders for node in look.snapshot(package) if node.collection == "Schemas"}


class Kinds:
    def __init__(self):
        self.built, self.known, self.over_schemas = [], ("object", "csharp"), []

    def names(self):
        return self.known

    def over(self, schemas):
        self.over_schemas.append(sorted(schemas))
        return self

    def build_item(self, node, files, culture, platform):
        self.built.append((node.package, node.name))
        kind = "sql" if node.collection == "SqlScripts" else "object" if node.collection == "Schemas" else "csharp"
        return Item(kind, summary=f"{culture} {platform}", manager="m"), NOTHING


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
    assert parts.files.looks == [None] and parts.files.names_asked == 1 and world.kinds.over_schemas == [["A/Schemas/UsrOrder"]]  # once a call, not once a package
    assert world.store.log == [("save", "A"), ("save", "B"), ("save", "C")] and done.store is world.store and done.stale == ""
    head, entries = world.store.rows["B"]
    assert entries[code("B", "UsrReader")]["refs"] == ["UsrOrder"]
    assert head == {"format": 9, "registry": "object|csharp", "package": "B", "version": "1.0", "platform": "", "depends_on": ["CrtBase"], "culture": "en-US",
                    "cultures": {"en-US": 1, "uk-UA": 1}, "built": "2026-01-01T00:00:04", "seconds": 1.0}
    assert [state.changes for state in done.first] == [Changes(added=tuple(items)) for items in world.disk.values()]
    assert all("made_from" in entry for _, entries in world.store.rows.values() for entry in entries.values())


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


def test_a_package_alone_looks_at_the_others_when_it_has_work():
    world = World()
    world.refresh()
    for change, looks in (("", [("B",)]), (" ", [("B",), None])):
        world.disk["B"][code("B", "UsrReader")] += change
        parts = world.parts("B")
        refresh(parts)
        assert parts.files.looks == looks and parts.files.names_asked == bool(change), change
    assert world.store.rows["B"][1][code("B", "UsrReader")]["refs"] == ["UsrOrder"]  # it lies in A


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
    assert done.first[1].changes == Changes(added=(code("B", "UsrNew"),)) and done.first[1].touched == {"files/usrnew.cs", "usrnew"}
    assert code("B", "UsrNew") in spare.rows["B"][1] and code("B", "UsrNew") not in world.store.rows["B"][1]
    assert spare.rows["C"][1][code("C", "UsrOther")]["refs"] == ["Files/UsrNew.cs"] == world.store.rows["C"][1][code("C", "UsrOther")]["refs"]
    assert world.store.rows["A"][0]["touched"] == ["usrorder"] and not any(line[0] == "told" for line in world.store.log)  # still owed: B has to hear it again
    world.store.refuses = ()
    world.refresh()
    assert code("B", "UsrNew") in world.store.rows["B"][1] and not any("touched" in head for head, _ in world.store.rows.values())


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
    assert schema("A", "UsrOrder") in done.store.rows["A"][1] and code("C", "UsrOther") in done.store.rows["C"][1]
    assert NodeId("B", "Data", "UsrRows") in done.store.rows["B"][1] and world.store.log[-1] == ("close",)


def test_a_csharp_type_arrival_updates_same_and_other_package():
    """Arrival in an existing file updates both the same package and another (also folded spelling), with one snapshot per package and one name scan."""
    world = World()
    helper, script, reader = code("A", "UsrHelper"), NodeId("A", "SqlScripts", "UsrView"), code("B", "UsrReader")
    world.disk = {"A": {helper: "class UsrHelper {}", script: "select UsrLateType;"}, "B": {reader: "class UsrReader { USRLATETYPE x; }"}}
    world.refresh()
    assert world.store.rows["A"][1][script]["refs"] == [] == world.store.rows["B"][1][reader]["refs"]

    world.disk["A"][helper] = "class UsrHelper {} class UsrLateType {}"
    files = Files(world.disk)
    refresh(Parts(files, world.kinds, world.store, world.now))
    assert world.store.rows["A"][1][script]["refs"] == ["Files/UsrHelper.cs"] == world.store.rows["B"][1][reader]["refs"]
    assert files.looks == [None] and files.names_asked == 1  # Pass 2 looks neither at the disk nor for names again


def test_a_csharp_edit_keeping_its_types_does_no_extra_work():
    """Text changes without changing declared types: no kept item is matched again and no other package is touched."""
    world = World()
    helper, script, reader = code("A", "UsrHelper"), NodeId("A", "SqlScripts", "UsrView"), code("B", "UsrReader")
    world.disk = {"A": {helper: "class UsrHelper {}", script: "select UsrHelper;"}, "B": {reader: "class UsrReader { UsrHelper h; }"}}
    world.refresh()

    world.disk["A"][helper] = "class UsrHelper { /* body edit */ }"
    files = Files(world.disk)
    world.store.log.clear()
    world.kinds.built.clear()
    refresh(Parts(files, world.kinds, world.store, world.now))
    assert world.store.log == [("load", "A"), ("save", "A")] and world.kinds.built == [("A", "Files/UsrHelper.cs")]
    assert not any(path == "SqlScripts/UsrView/x.sql" for _, path in files.read) and files.names_asked == 1


def test_an_unreadable_csharp_file_loses_its_types_and_refresh_continues():
    """Both OSError and a refused encoding clear `types` and drop references without stopping the refresh."""
    for unreadable in (PermissionError("closed"), Text(refused="UTF-16; the platform reads UTF-8", where="Files/UsrHelper.cs")):
        world = World()
        helper, reader = code("A", "UsrHelper"), code("B", "UsrReader")
        world.disk = {"A": {helper: "class UsrHelper {}"}, "B": {reader: "class UsrReader { UsrHelper h; }"}}
        world.refresh()
        assert world.store.rows["B"][1][reader]["refs"] == ["Files/UsrHelper.cs"]
        world.disk["A"][helper] = unreadable
        world.refresh()
        assert world.store.rows["A"][1][helper]["types"] == [] and world.store.rows["B"][1][reader]["refs"] == []


def test_a_file_that_opens_the_second_time_is_not_forgotten():
    """The table of names was made without its types, or the culture was counted without its strings; the item is built from it a moment later, and is well."""
    world = World()
    helper = code("A", "UsrHelper")
    world.disk = {"A": {helper: "class UsrHelper {}", schema("A", "UsrStrings"): "x"}}
    for closed, item in ((helper.name, helper), ("Resources/UsrStrings.Entity/resource.en-US.xml", schema("A", "UsrStrings"))):
        asked = []

        def once(package, path):
            if path == closed and not asked:
                asked.append(path)
                raise PermissionError("closed")

        world.store = Memory()
        refresh(Parts(Files(world.disk, on_text=once), world.kinds, world.store, world.now))
        entry = world.store.rows["A"][1][item]
        assert asked and entry["made_from"]["files"] == {f"packages/A/{closed}": "?"} and "error" not in entry, (closed, entry)


def test_a_csharp_type_move_reaches_other_packages_after_single_refresh_or_rebuild():
    """A single-package refresh (incremental or forced rebuild) and a culture-triggered rebuild all carry moved types through `touched`."""
    for mode in ("alone", "rebuild_alone", "culture"):
        world = World()
        helper, reader = code("A", "UsrHelper"), code("B", "UsrReader")
        world.disk = {"A": {helper: "class UsrOld {}"}, "B": {reader: "class UsrReader { UsrNewType n; }"}}
        world.refresh()
        assert world.store.rows["B"][1][reader]["refs"] == []

        world.disk["A"][helper] = "class UsrNewType {}"
        if mode == "culture":
            files = Files(world.disk, cultures={"A": {"uk-UA": 5, "en-US": 1}})
            refresh(Parts(files, world.kinds, world.store, world.now))
            assert world.store.rows["B"][1][reader]["refs"] == ["Files/UsrHelper.cs"] and "touched" not in world.store.rows["A"][0]
        else:
            world.refresh("A", rebuild=(mode == "rebuild_alone"))
            assert {"usrold", "usrnewtype"} <= set(world.store.rows["A"][0]["touched"]) and world.store.rows["B"][1][reader]["refs"] == []
            world.refresh()
            assert world.store.rows["B"][1][reader]["refs"] == ["Files/UsrHelper.cs"] and "touched" not in world.store.rows["A"][0]


def test_a_csharp_file_saved_at_any_moment_during_refresh_converges():
    """Saving a provider with a new type between snapshots and `symbols`, or before any reading of it, always converges after one more refresh."""
    provider, other_item = code("A", "UsrProvider"), schema("A", "UsrOther")
    new_source = "class UsrNew { public int x; }"

    for layout in ("one_package", "two_packages"):
        reader = code("A", "UsrReader") if layout == "one_package" else code("B", "UsrReader")

        def setup(with_other=False):
            world = World()
            world.disk = {"A": {provider: "class UsrOld {}"}}
            if with_other:
                world.disk["A"][other_item] = "x"
            if layout == "one_package":
                world.disk["A"][reader] = "class UsrReader { UsrNew n; }"
            else:
                world.disk["B"] = {reader: "class UsrReader { UsrNew n; }"}
            world.refresh()
            assert world.store.rows[reader.package][1][reader]["refs"] == []
            return world

        # Count how many times `provider` is read during a whitespace-only refresh, and assert all snapshots precede `symbols`.
        probe_world = setup()
        probe_world.disk["A"][provider] = "class UsrOld { }"
        order = []
        probe_files = Files(probe_world.disk, on_names=lambda: order.append(list(probe_files.looks)))
        refresh(Parts(probe_files, probe_world.kinds, probe_world.store, probe_world.now))
        assert order == [[None]]
        reads_of_provider = sum(1 for _, path in probe_files.read if path == provider.name)
        assert reads_of_provider >= 2

        # 1. Saved between snapshots and `symbols` (both with a whitespace edit on provider and with provider untouched while another item changed).
        for untouched in (False, True):
            world = setup(with_other=untouched)
            if untouched:
                world.disk["A"][other_item] = "xy"
            else:
                world.disk["A"][provider] = "class UsrOld { }"
            saved = []

            def save_before_the_names():
                if not saved:
                    assert files.looks == [None]  # the look is older
                    world.disk["A"][provider] = new_source
                    saved.append(True)

            files = Files(world.disk, on_names=save_before_the_names)
            refresh(Parts(files, world.kinds, world.store, world.now))
            assert saved == [True]
            world.refresh()
            assert world.store.rows[reader.package][1][reader]["refs"] == [provider.name], (layout, untouched)
            assert world.store.rows["A"][1][provider]["types"] == ["usrnew"]

        # 2. Saved before each reading 1..N of `provider`, and after the last reading.
        for target_read in range(1, reads_of_provider + 1):
            world = setup()
            world.disk["A"][provider] = "class UsrOld { }"
            seen = [0]

            def save_before_read(package, path):
                if path == provider.name:
                    seen[0] += 1
                    if seen[0] == target_read:
                        world.disk["A"][provider] = new_source

            files = Files(world.disk, on_text=save_before_read)
            refresh(Parts(files, world.kinds, world.store, world.now))
            assert seen[0] >= target_read
            world.refresh()
            assert world.store.rows[reader.package][1][reader]["refs"] == [provider.name], (layout, target_read)
            assert world.store.rows["A"][1][provider]["types"] == ["usrnew"]


def test_indirect_read_again_keeps_old_types_until_provider_is_seen_changed():
    """Mathematician 1 (round 2): a C# file rebuilt only via `read_again` keeps its previous `types` so the next refresh sees its new stamp and propagates the move."""
    for layout in ("two_packages", "one_package"):
        world = World()
        order, reader = schema("A", "UsrOrder"), code("A", "UsrReader")
        provider = code("B", "UsrProvider") if layout == "two_packages" else code("A", "UsrProvider")
        world.disk = {"A": {order: "x", reader: "class UsrReader { UsrNew n; }"}}
        if layout == "two_packages":
            world.disk["B"] = {provider: "class UsrOld { UsrOrder o; }"}
        else:
            world.disk["A"][provider] = "class UsrOld { UsrOrder o; }"
        world.refresh()
        assert world.store.rows["A"][1][reader]["refs"] == []

        world.disk["A"][order] = "xy"  # triggers read_again on provider (which mentions UsrOrder)
        saved = []

        def save_provider_before_the_names():
            if not saved:
                world.disk[provider.package][provider] = "class UsrNew { UsrOrder o; int v; }"
                saved.append(True)

        files = Files(world.disk, on_names=save_provider_before_the_names)
        refresh(Parts(files, world.kinds, world.store, world.now))
        assert saved == [True] and world.store.rows[provider.package][1][provider]["types"] == ["usrold"]
        world.refresh()
        assert world.store.rows["A"][1][reader]["refs"] == [provider.name], layout
        assert world.store.rows[provider.package][1][provider]["types"] == ["usrnew"]


def test_a_temporary_csharp_file_after_snapshot_is_ignored_for_that_refresh():
    """Mathematician 2 (round 2): a C# file created in a called package after snapshots does not enter `symbols` for that call, while packages outside the call are read."""
    world = World()
    reader, late = code("A", "UsrReader"), code("B", "UsrProvider")
    world.disk = {"A": {reader: "class UsrReader { UsrNew n; }"}, "B": {}}
    world.refresh()
    assert world.store.rows["A"][1][reader]["refs"] == []

    world.disk["A"][reader] = "class UsrReader { UsrNew n;  }"
    added = []

    def add_before_the_names():
        if not added:
            world.disk["B"][late] = "class UsrNew {}"
            added.append(True)

    files = Files(world.disk, on_names=add_before_the_names)
    refresh(Parts(files, world.kinds, world.store, world.now))
    del world.disk["B"][late]
    assert added == [True] and world.store.rows["A"][1][reader]["refs"] == []

    # Outside the call: refreshing only A still sees a C# file in B.
    world.disk["B"][late] = "class UsrNew {}"
    world.disk["A"][reader] = "class UsrReader { UsrNew n;   }"
    world.refresh("A")
    assert world.store.rows["A"][1][reader]["refs"] == [late.name]


def test_a_refused_snapshot_uses_the_spare_store_and_recovers():
    """Mathematician 5 (round 2): a refused snapshot propagates without `spare`, and with `spare` marks `stale`, keeps the package as stored, and lets other packages proceed."""
    world = World()
    provider, reader = code("A", "UsrProvider"), code("B", "UsrReader")
    user = code("A", "UsrUser")  # it names a type of B: what is known of B stays
    world.disk = {"A": {provider: "class UsrOld {}", user: "class UsrUser { UsrReader r; }"}, "B": {reader: "class UsrReader { UsrNewType n; }"}}
    world.refresh()

    world.disk["A"][provider] = "class UsrNewType {}"
    try:
        refresh(Parts(Files(world.disk, refused=("B",)), world.kinds, world.store, world.now))
        raise AssertionError("without spare, refused snapshot must raise")
    except PermissionError as error:
        assert str(error) == "packages/B/Schemas is closed to us"

    spare = Memory()
    done = refresh(Parts(Files(world.disk, refused=("B",)), world.kinds, world.store, world.now), spare=lambda: spare)
    assert done.stale == "packages/B/Schemas is closed to us" and done.store is spare
    assert spare.rows["A"][1][provider]["types"] == ["usrnewtype"] and spare.rows["B"][1][reader]["refs"] == []
    assert {"usrold", "usrnewtype"} <= set(world.store.rows["A"][0]["touched"])  # not acknowledged while stale
    assert spare.rows["A"][1][user]["refs"] == [reader.name] == world.store.rows["A"][1][user]["refs"]

    world.refresh()
    assert world.store.rows["B"][1][reader]["refs"] == [provider.name] and "touched" not in world.store.rows["A"][0]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
