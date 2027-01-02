"""A made-up workspace to plan a merge of, and the answers, written down while it is made.

It imports nothing of `crt_ep`: who writes an item has decided before to which package it belongs, and writes that down; only then an old package is picked for it. So the
answers are not made by what they judge. Five levels; 33 old packages in 15 steps, one that all others look down on and that stays, one on a shelf that cannot be emptied.
"""

from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass, field
from pathlib import Path

MODEL, DATA, CODE, PAGES, ONCE = "UsrModel", "UsrData", "UsrCode", "UsrPages", "UsrOnce"
OBJECT, CLIENT, PROCESS, ADDON = "EntitySchemaManager", "ClientUnitSchemaManager", "ProcessSchemaManager", "AddonSchemaManager"
STEPS, SIDES, SHELF, LONE, CODERS = 15, 16, "UsrShelf", "UsrLone", "UsrOldCode"
OPENS_ITS_PAGE, SCRIPT_TASK = "ac2ef13c-30dd-4023-9c04-58f580743b48", "Terrasoft.Core.Process.ProcessSchemaScriptTask"
BIG = {"model": 560, "objects": 40, "single layers": 92, "pages": 420, "classic": 200, "rules": 260, "processes": 1525, "scripts": 130, "bindings": 620, "page bindings": 540, "sql": 16,
       "sources": 180, "resources": 120, "folded objects": 36, "folded pages": 20, "folded classic": 11, "folded rules": 22, "folded related": 3, "one and its own": 12}
SMALL = {**dict.fromkeys(BIG, 1), "model": 3, "single layers": 2, "bindings": 2}
PLANTED = ("upward", "doubled", "apart", "crossing", "no order", "unclear", "maybe", "shown", "shelf", "second coder", "library", "application", "two processes", "blind", "pure", "parted", "record", "knot")
_FREEDOM = ('define("X", /**SCHEMA_DEPS*/[]/**SCHEMA_DEPS*/, function/**SCHEMA_ARGS*/()/**SCHEMA_ARGS*/ { return { viewConfigDiff: /**SCHEMA_VIEW_CONFIG_DIFF*/[]/**SCHEMA_VIEW_CONFIG_DIFF*/, '
            "viewModelConfigDiff: /**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/[]/**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/, modelConfigDiff: /**SCHEMA_MODEL_CONFIG_DIFF*/[]/**SCHEMA_MODEL_CONFIG_DIFF*/, "
            "handlers: /**SCHEMA_HANDLERS*/[]/**SCHEMA_HANDLERS*/, converters: /**SCHEMA_CONVERTERS*/{}/**SCHEMA_CONVERTERS*/, validators: /**SCHEMA_VALIDATORS*/{}/**SCHEMA_VALIDATORS*/ }; });")
_CLASSIC = 'define("X", [], function() { return { methods: {}, diff: [] }; });'


def uid(*parts: object) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, "/".join(map(str, parts))))


@dataclass
class Answers:
    """As sets of plain values: what stands there is what has to be there, and nothing else."""
    config: dict = field(default_factory=dict)
    to: dict[str, str] = field(default_factory=dict)  # path -> package, of every item that has one then
    steps: set[tuple] = field(default_factory=set)
    findings: set[tuple] = field(default_factory=set)
    projects: dict[tuple[str, str], str] = field(default_factory=dict)
    needs: set[tuple[str, str]] = field(default_factory=set)  # every sure reference between two items with a place
    numbers: dict[str, object] = field(default_factory=dict)  # how much of each sort
    rows: set[tuple] = field(default_factory=set)  # (package, items today, what comes, what there is then, what goes, whether it is new)


class _World:
    def __init__(self, root: Path, size: dict[str, int], planted: tuple[str, ...], seed: int):
        self.root, self.size, self.planted, self.chance = root / "packages", size, planted, random.Random(seed)
        self.said, self.lines, self.uids, self.kinds = Answers(), [], {}, {}
        self.spine = [f"UsrOld{step:02}" for step in range(STEPS)]
        self.sides = [f"UsrSide{number:02}" for number in range(SIDES)]
        self.old = [*self.spine, *self.sides, LONE, CODERS]
        self.ours = {name: {self.spine[step - 1]} if step else {MODEL} for step, name in enumerate(self.spine)}
        self.ours |= {name: {self.spine[number % (STEPS - 1)]} for number, name in enumerate(self.sides)} | {LONE: {MODEL}, CODERS: {MODEL}, MODEL: set(), SHELF: set()}
        self.outside = {name: {"CrtBase"} if name in (MODEL, SHELF) else set() for name in self.ours}
        for number in range(13):
            self.outside[self.chance.choice(self.old)].add(f"CrtStock{number:02}")
        self.alone: dict[str, list[str]] = {name: [] for name in self.ours}  # files of no item
        self.copies: dict[tuple, list[str]] = {}
        self.names_not_here: dict[str, set[str]] = {}  # and who uses it
        self.above: set[tuple[str, str]] = set()  # needed by the upper part of an object
        self.second: dict[str, str] = {}

    # ---------- to write ----------

    def put(self, path: str, content: object) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8", newline="\n")

    def item(self, path: str, to: str | None, kind: str) -> str:
        self.kinds[path] = kind
        if to:
            self.said.to[path] = to
        return path

    def refer(self, source: str, target: str) -> None:
        self.said.needs.add((source, target))

    def schema(self, package: str, name: str, manager: str, to: str, kind: str, metadata: object, *, over: tuple[str, str] | None = None, js: str | None = None, names: tuple[str, ...] = ()) -> str:
        """`over`: (the UId, the path or "") of the own copy it replaces. `names`: the paths its metadata has the UIds of."""
        path = self.item(f"{package}/Schemas/{name}", to, kind)
        self.uids[path] = own = uid("layer" if over else "schema", package, name)
        says = {"UId": own, "Name": name, "ManagerName": manager}
        if over:
            says |= {"ExtendParent": True, "Parent": {"UId": over[0], "Name": name}}
            if over[1]:
                self.refer(path, over[1])
            elif manager in (OBJECT, CLIENT):  # the index says of these what they stand on
                self.names_not_here.setdefault(name, set()).add(path)
        self.put(f"{path}/descriptor.json", {"Descriptor": says})
        if isinstance(metadata, dict):
            metadata = {"MetaData": {"Schema": {"UId": own, "A2": name, "ManagerName": manager, **metadata, "Names": [self.uids[other] for other in names]}}}
        self.put(f"{path}/metadata.json", metadata)
        if js is not None:
            self.put(f"{path}/{name}.js", js)
        for other in names:
            self.refer(path, other)
        return path

    def an_object(self, package: str, name: str, *, column: dict | None = None, **more: object) -> str:
        """`column`, `more`: what else the column and the object say."""
        return self.schema(package, name, OBJECT, MODEL, "object", {"D2": [{"UId": uid("column", name), "A2": "UsrCode", "S2": "8b3f29bb-ea14-4ce5-a5c5-293a929b6ba2", **(column or {})}], **more})

    def a_layer(self, package: str, name: str, own: tuple[str, str], *, columns: bool = False) -> str:
        """Of an object: above it, and its columns beside it."""
        lines = f'= MetaData.Schema.A5 "{uid(package)}"\n'
        if columns:
            lines += f'+ MetaData.Schema.D2 {{"UId": "{uid("more", package, name)}", "A2": "UsrMore", "S2": "8b3f29bb-ea14-4ce5-a5c5-293a929b6ba2"}}\n'
        path = self.schema(package, name, OBJECT, PAGES, "object", lines, over=own)
        if columns:
            self.said.steps.add(("split", path, "lower", MODEL, ("columns",), not own[1]))
            self.in_both(path, MODEL)
            if own[1]:  # they become a part of the object that is there
                self.fold("object", [own[1], f"{path}: lower"], to=MODEL)
        return path

    def a_page(self, package: str, name: str, *, classic: bool = False, over: tuple[str, str] | None = None, to: str = PAGES, names: tuple[str, ...] = ()) -> str:
        return self.schema(package, name, CLIENT, to, "classic" if classic else "page", {}, over=over, js=_CLASSIC if classic else _FREEDOM, names=names)

    def rules(self, package: str, name: str, *, over: tuple[str, str] | None = None, related: bool = False, names: tuple[str, ...] = ()) -> str:
        path = self.schema(package, name + ("RelatedPage" if related else "BusinessRule"), ADDON, PAGES, "related-page" if related else "rules",
                           {"AD2": OBJECT, "AD3": "RelatedPage" if related else "BusinessRule", "AD4": {} if related else {"BRS1": []}}, over=over, names=names)
        self.put(f"{path}/properties.json", {"Properties": {"AddonName": "RelatedPage" if related else "BusinessRule", "TargetSchemaManagerName": OBJECT, "TargetSchemaUId": self.uids[names[0]] if names else uid("nothing")}})
        if not names and not related:
            self.names_not_here.setdefault(name, set()).add(path)
        return path

    def a_process(self, package: str, name: str, *, script: bool = False, opens: bool = False, to: str = "", over: tuple[str, str] | None = None, names: tuple[str, ...] = ()) -> str:
        elements = [{"BL1": SCRIPT_TASK, "UId": uid("script", name), "A2": "Script1", "CH1": ""}] * script
        elements += [{"BL1": "Terrasoft.Core.Process.ProcessSchemaUserTask", "UId": uid("opens", name), "A2": "Open1", "J6": OPENS_ITS_PAGE}] * opens
        return self.schema(package, name, PROCESS, to or (CODE if script else PAGES), "process", {"BK3": [], "BK4": elements, "BK5": []}, over=over, names=names)

    def parted(self, path: str, *words: str, is_new: bool = True) -> None:
        """An own copy says more than what the database holds: that goes up."""
        self.said.steps.add(("split", path, "upper", PAGES, tuple(sorted(words)), is_new))
        self.in_both(path, PAGES)

    def in_both(self, path: str, other: str) -> None:
        """Of an object in two parts the upper one needs the lower one. `other`: where the second part goes."""
        self.second[path] = other
        self.above.add((path, path))

    def a_binding(self, package: str, name: str, of: str, *, page: bool = False, to: str = "") -> str:
        """`of`: the path of an object, or the name of one of the platform."""
        path = self.item(f"{package}/Data/{name}", to or (PAGES if page else DATA), "data")
        target = of.rpartition("/")[2]
        self.put(f"{path}/descriptor.json", {"Descriptor": {"UId": uid("rows", package, name), "Name": name, "Schema": {"UId": self.uids.get(of) or uid(of), "Name": target},
                                                            "Columns": [{"ColumnUId": uid("id"), "IsKey": True, "ColumnName": "Id"}]}})
        self.put(f"{path}/data.json", {"PackageData": [{"Row": [{"SchemaColumnUId": uid("id"), "Value": uid("row", package, name)}]}]})
        if "/" in of:
            self.refer(path, of)
        else:
            self.names_not_here.setdefault(target, set()).add(path)
        return path

    def a_script(self, package: str, name: str, *, after: str = "", to: str = DATA) -> str:
        path = self.item(f"{package}/SqlScripts/{name}", to, "sql")
        self.uids[path] = uid("sql", package, name)
        needed = [{"UId": self.uids[after], "Name": after.rpartition("/")[2]}] if after else []
        self.put(f"{path}/descriptor.json", {"SqlScript": {"UId": self.uids[path], "Name": name, "DBEngineType": 2, "InstallType": 1, "DependsOn": needed}})
        self.put(f"{path}/{name}.sql", "select 1")
        if after:
            self.refer(path, after)
        return path

    def a_source(self, package: str, name: str) -> str:
        path = self.schema(package, name, "SourceCodeSchemaManager", CODE, "source", {})
        self.put(f"{path}/{name}.cs", f"namespace Usr {{ public class {name} {{ }} }}")
        return path

    def a_file(self, package: str, inside: str, content: object, to: str | None = None) -> str:
        """`to` None: it makes the package a package, and goes with it."""
        self.put(f"{package}/{inside}", content)
        if to:
            return self.item(f"{package}/{inside}", to, "file")
        self.alone[package].append(inside)
        return f"{package}/{inside}"

    def strings(self, package: str, folder: str, to: str = PAGES) -> str:
        """Of a schema that is not in this package."""
        self.put(f"{package}/Resources/{folder}/resource.ru-RU.xml", "<Resources/>")
        return self.item(f"{package}/Resources/{folder}", to, "resources")

    def line(self, path: str, to: str) -> None:
        self.lines.append({"item": path, "to": to, "why": "made up"})
        self.said.to[path] = to

    def find(self, what: str, *about: str, needs: tuple[tuple[str, str], ...] = ()) -> None:
        self.said.findings.add((what, frozenset(about), frozenset(needs)))

    def any_old(self) -> str:
        return self.chance.choice(self.old)

    # ---------- what there is ----------

    def bulk(self) -> None:
        size, chance = self.size, self.chance
        objects = [self.an_object(MODEL, f"UsrThing{n:04}") for n in range(size["model"])] + [self.an_object(self.any_old(), f"UsrLate{n:03}") for n in range(size["objects"])]
        for n in range(size["single layers"]):
            own = chance.choice(objects[: size["model"]]) if n % 2 else ""
            name = own.rpartition("/")[2] or f"Contact{n}"
            package = self.old[n % len(self.old)]
            if not (self.root / package / "Schemas" / name).exists():
                over = (self.uids[own], own) if own else (uid("stock", name), "")
                # a second copy of one object would be a fold: each of these has its own
                if own in self.copies:
                    over, own, name = (uid("stock", f"Account{n}"), ""), "", f"Account{n}"
                self.copies[own or name] = []
                self.a_layer(package, name, over, columns=n < max(1, size["single layers"] * 12 // 92))
        scripts = [self.a_process(self.any_old(), f"UsrCount{n:04}", script=True, names=(chance.choice(objects),)) for n in range(size["scripts"])]
        for n in range(size["processes"]):
            self.a_process(self.any_old(), f"UsrFlow{n:04}", names=(chance.choice(objects), *([chance.choice(scripts)] if n % 5 == 0 else [])))
        self.pages = [self.a_page(self.any_old(), f"UsrThing{n:04}_FormPage", names=(chance.choice(objects),)) for n in range(size["pages"])]
        for n in range(size["classic"]):
            self.a_page(self.any_old(), f"UsrThing{n:04}Page", classic=True, names=(chance.choice(objects),))
        for n in range(size["rules"]):
            self.rules(self.any_old(), f"UsrRuled{n:04}", names=(chance.choice(objects),))
        for n in range(size["bindings"]):
            self.a_binding(self.any_old(), f"UsrRows{n:04}", chance.choice(objects))
        for n in range(size["page bindings"]):
            self.a_binding(self.any_old(), f"UsrSection{n:04}", chance.choice(("SysModule", "SysDetail", "SysModuleEdit")), page=True)
        for n in range(size["sql"]):
            self.a_script(self.any_old(), f"UsrView{n:03}")
        for n in range(size["sources"]):
            self.a_source(self.any_old(), f"UsrService{n:03}")
        for n in range(size["resources"]):
            self.strings(self.any_old(), f"UsrFar{n:03}.Entity")
        self.a_file(CODERS, "Files/cs/UsrFirst.cs", "public class UsrFirst { UsrService000 s; }", CODE)
        self.refer(f"{CODERS}/Files/cs/UsrFirst.cs", next(path for path in self.uids if path.endswith("/UsrService000")))
        self.a_file(CODERS, "Files/src/main.js", "x", CODE)
        for package in self.old:
            if chance.random() < 0.7:
                for inside in (f"Files/{package}.csproj", "Files/Directory.Build.props", "Files/obj/project.assets.json", "Autogenerated/Src/UsrMade.cs", "Data/placeholder.txt"):
                    self.a_file(package, inside, "<Project/>")
        self.objects = objects

    def folds(self) -> None:
        for what, number in self.size.items():
            kind = what.removeprefix("folded ")
            for n in range(number if what.startswith("folded ") else 0):
                packages = sorted(self.chance.sample(self.spine, self.chance.choice((2, 2, 2, 3))))
                if kind == "objects":
                    name = f"UsrFolded{n:02}"
                    own = self.an_object(MODEL, name)
                    self.fold("object", [self.a_layer(package, name, (self.uids[own], own)) for package in packages])
                    continue
                make = {"pages": self.a_page, "classic": lambda *given, **more: self.a_page(*given, classic=True, **more), "rules": self.rules,
                        "related": lambda *given, **more: self.rules(*given, related=True, **more)}[kind]
                name = f"UsrFolded{kind.title()}{n:02}"
                owns = [make(LONE, name)] if n % 2 else []
                over = (self.uids[owns[0]], owns[0]) if owns else (uid("stock", name), "")
                self.fold({"pages": "page", "related": "related-page"}.get(kind, kind), owns + [make(package, name, over=over) for package in packages])
        for n in range(self.size["one and its own"]):
            classic = n % 2 == 0
            own = self.a_page(self.spine[n % 3], f"UsrPair{n:02}_Page", classic=classic)
            self.fold("classic" if classic else "page", [own, self.a_page(self.spine[5 + n % 7], f"UsrPair{n:02}_Page", classic=classic, over=(self.uids[own], own))])

    def fold(self, kind: str, paths: list[str], *pairs: tuple[str, str], to: str = PAGES) -> None:
        """`paths`: in their order, the own copy first. `pairs`: when nobody gives one for all, those that have one."""
        self.said.steps.add(("fold", kind, to, tuple(paths), frozenset(pairs) or None))

    # ---------- what has to be found ----------

    def upward(self) -> None:
        """32 places in scripts that call 18 processes of a higher level, or open a page of it. One of the called needs another one."""
        called = [self.a_process(self.any_old(), f"UsrCalled{n:02}") for n in range(16)]
        called.append(self.a_process(self.any_old(), "UsrCalled16", names=(called[0],)))
        page = self.a_page(self.any_old(), "UsrOpened_FormPage")
        pairs = []
        for n in range(31):
            pairs.append((self.a_process(self.any_old(), f"UsrCaller{n:02}", script=True, names=(called[n % 17],)), called[n % 17]))
        pairs.append((self.a_process(self.any_old(), "UsrOpener", script=True, opens=True, names=(page,)), page))
        self.find("upward", CODE, PAGES, needs=tuple(pairs))
        self.find("circle", CODE, PAGES)
        self.goes_down = {*called, page}

    def doubled(self) -> None:
        for n in range(57 if self.size is BIG else 2):
            one, two = self.chance.sample(self.old, 2)
            self.find("one-path", *(self.a_binding(package, f"UsrTwice{n:02}", self.objects[0]) for package in (one, two)))
        one, two = self.chance.sample(self.old, 2)
        self.find("one-path", *(self.strings(package, "UsrSaidTwice.Entity") for package in (one, two)))

    def apart(self) -> None:
        """Two of one name, and a line that sends one of them elsewhere."""
        one, two = (self.a_binding(package, "UsrApart", self.objects[0]) for package in (self.old[3], self.old[4]))
        self.line(two, ONCE)

    def crossing(self) -> None:
        """A page over a stock one, changed below and above; a line takes the upper change under the lower one. The same once more with a Classic page."""
        for classic in (False, True):
            name = f"UsrCrossed{'Classic' if classic else ''}Page"
            low, high = (self.a_page(self.spine[step], name, classic=classic, over=(uid("stock", name), "")) for step in (3, 6))
            self.line(high, CODE)
            # with the case `upward` the two packages need each other, and then there is no order between them at all; without it the lower one is only below
            self.find("order", low, high, "no order any more" if "upward" in self.planted else "turned round")

    def no_order(self) -> None:
        """Three copies; only for two of them somebody says which is first."""
        own = self.a_page(self.spine[0], "UsrUnordered_Page")
        low, high, alone = copies = [self.a_page(package, "UsrUnordered_Page", over=(self.uids[own], own)) for package in (self.spine[2], self.spine[5], LONE)]
        self.fold("page", [own, alone, low, high], *((own, copy) for copy in copies), (low, high))
        self.find("no order as a whole", *copies)

    def unclear(self) -> None:
        """Two scripts of one name that part; a third one needs one of them, by its name and its UId. The name alone is said of both."""
        one, two = self.a_script(self.old[1], "UsrDo"), self.a_script(self.old[2], "UsrDo")
        self.line(two, ONCE)
        after = self.a_script(self.old[3], "UsrAfter", after=one)
        self.find("unclear", after, one, two)

    def maybe(self) -> None:
        source = self.a_file(CODERS, "Files/cs/UsrTalks.cs", f"// {self.pages[0].rpartition('/')[2]}\npublic class UsrTalks {{ }}", CODE)
        self.find("maybe-upward", needs=((source, self.pages[0]),))

    def shown(self) -> None:
        """Strings of a schema in another package than the schema, and both come into one."""
        page = self.a_page(self.old[7], "UsrShown_Page")
        self.find("one-path", self.strings(self.old[9], "UsrShown_Page.ClientUnit"), page)

    def shelf(self) -> None:
        """What nobody can place keeps its package."""
        broken = self.item(f"{SHELF}/Schemas/UsrBroken", None, "?")
        self.put(f"{broken}/descriptor.json", "{")
        self.put(self.item(f"{SHELF}/notes.dat", None, "?"), "x")
        self.find("unreadable", broken)
        self.find("no-place", f"{SHELF}/notes.dat")
        self.find("not-emptied", SHELF, broken, f"{SHELF}/notes.dat")

    def second_coder(self) -> None:
        self.a_file(self.old[2], "Assemblies/Some.Lib/Some.Lib.dll", "x", CODE)
        self.find("several-projects", CODE, CODERS, self.old[2])

    def library(self) -> None:
        package = self.old[6]
        path = f"Files/Other{package}.csproj"
        self.said.projects[package, path] = text = '<Project><Reference Include="Terrasoft.Core" /><Reference Include="CrtBase" /><PackageReference Include="Some.Library" Version="1" /></Project>'
        self.find("project-names", self.a_file(package, path, text), "Some.Library")

    def application(self) -> None:
        self.find("application", self.a_file(self.old[8], "Files/app-descriptor.json", {"Code": "UsrApp"}))

    def two_processes(self) -> None:
        own = self.a_process(self.spine[1], "UsrReplaced")
        copies = [own, self.a_process(self.spine[4], "UsrReplaced", over=(self.uids[own], own))]
        self.fold("process", copies)
        self.find("cannot-fold", *copies)

    def blind(self) -> None:
        self.find("unknown-page", self.a_process(self.any_old(), "UsrBlind", opens=True))

    def pure(self) -> None:
        """Two objects that look each other up, from two packages: inside level 1 that is no matter. And one that says nothing of the application, though a script of the designer's is in it."""
        one, two = self.old[13], self.old[14]
        for package, name, other, home in ((one, "UsrMutualA", "UsrMutualB", two), (two, "UsrMutualB", "UsrMutualA", one)):
            path = self.an_object(package, name, column={"S4": uid("schema", home, other), "E6": True, "E9": True})
            self.refer(path, f"{home}/Schemas/{other}")
        self.an_object(self.any_old(), "UsrQuiet", D1=True, EG1={"BK4": [{"BL1": SCRIPT_TASK, "CH1": "// moved\n/* DoIt(); */ return true;"}]})

    def parted_ones(self) -> None:
        """One with a copy above that is there, one without; one with a key nobody knows."""
        with_one = self.an_object(self.any_old(), "UsrKnown", column={"E2": 1, "E12": {"FB1": 1, "FB2": "x"}})
        self.fold("object", [f"{with_one}: upper", self.a_layer(self.old[5], "UsrKnown", (self.uids[with_one], with_one))])
        self.parted(with_one, "required", "default", is_new=False)
        self.parted(self.an_object(MODEL, "UsrAlone", column={"E5": False, "E20": True, "E22": True}, D17=True, D24=True, EG1={"BK4": [{"BL1": SCRIPT_TASK, "CH1": "DoIt(); // now"}]}),
                    "copy", "list", "mask", "rights", "change-log", "events")
        self.parted(self.an_object(self.any_old(), "UsrStrange", column={"E99": 1}, D99=True), "key E99", "key D99")

    def record(self) -> None:
        """A column has a record of level 2 as its default: the upper part of the object needs the binding, and the object itself needs nothing."""
        rows = self.a_binding(self.old[16], "UsrStates", self.objects[0])
        path = self.an_object(self.any_old(), "UsrDefaulted", column={"S4": self.uids[self.objects[0]], "E12": {"FB1": 1, "FB2": uid("row", self.old[16], "UsrStates").upper()}})
        self.refer(path, self.objects[0])
        self.parted(path, "default")
        self.above.add((path, rows))

    def knot(self) -> None:
        """A second circle, between the levels 2 and 5, and the line that makes it."""
        first = self.a_script(self.old[10], "UsrKnotA")
        second = self.a_script(self.old[11], "UsrKnotB", after=first)
        third = self.a_script(self.old[12], "UsrKnotC", after=second)
        self.line(second, ONCE)
        self.find("upward", DATA, ONCE, needs=((third, second),))
        self.find("circle", DATA, ONCE)

    # ---------- what follows ----------

    def finish(self) -> Answers:
        said = self.said
        for name, needed in self.ours.items():
            self.put(f"{name}/descriptor.json", {"Descriptor": {"UId": uid(name), "Name": name, "PackageVersion": "1.0",
                                                                "DependsOn": [{"UId": uid(other), "Name": other, "PackageVersion": "1.0"} for other in sorted(needed | self.outside[name])]}})
        said.config = {"levels": [{"level": 1, "package": MODEL}, {"level": 2, "package": DATA}, {"level": 3, "package": CODE}, {"level": 4, "packages": {PAGES: ["Usr*"], "*": PAGES}},
                                  {"level": 5, "package": ONCE}], "map": {"items": self.lines}}
        in_folds = {path for step in said.steps if step[0] == "fold" for path in step[3]}
        said.steps |= {("move", path, to) for path, to in said.to.items() if to != path.partition("/")[0] and path not in in_folds}
        stays = {MODEL, SHELF} if "shelf" in self.planted else {MODEL}
        said.steps |= {("remove", name, frozenset({"descriptor.json", *self.alone[name]})) for name in self.ours if name not in stays}
        why: dict[tuple[str, str], set[tuple[str, str]]] = {}
        for source, target in said.needs:
            if said.to[source] != said.to[target]:
                why.setdefault((said.to[source], said.to[target]), set()).add((source, target))
        for source, target in self.above:  # the lower part of an object is in level 1
            why.setdefault((PAGES, MODEL if source == target else said.to[target]), set()).add((source, target))
        said.steps |= {("gain", *edge, True, "", frozenset(pairs)) for edge, pairs in why.items()}
        self.supplied({edge for edge in why})
        new = {f"{path}: lower" if path in self.second else path for path, to in said.to.items() if to == MODEL and not path.startswith(f"{MODEL}/") and "/Schemas/" in path}
        new |= {f"{path}: lower" for path, other in self.second.items() if other == MODEL}
        self.find("sees-more", MODEL, *new)
        if away := {f"{path}: upper" for path, other in self.second.items() if other == PAGES and path.startswith(f"{MODEL}/")}:
            self.find("sees-less", MODEL, *away)
        there = {MODEL, *said.to.values()} | (stays - {MODEL})
        self.find("installed-together", *there)
        self.find("outside-needs-none-of-ours", *{f"{name} {uid(name)}" for names in self.outside.values() for name in names})
        self.find("without-a-site")
        for name, users in self.names_not_here.items():
            self.find("not-here", name, *users)
        self.counted(stays)
        return said

    def counted(self, stays: set[str]) -> None:
        """What a page says in numbers. Every item is one thing of the one sort that says most of it."""
        said, old = self.said, lambda path: path.partition("/")[0]
        folds, splits = ([step for step in said.steps if step[0] == what] for what in ("fold", "split"))
        meet = {part.partition(": ")[0] for step in folds for part in step[3]}
        parted = {*self.second} - meet
        move = {path for path, to in said.to.items() if to != old(path)} - meet - parted
        files = [inside for name in self.ours if name not in stays for inside in self.alone[name]]
        built = [inside for inside in files if inside.startswith(("Files/obj/", "Autogenerated/"))]
        twice = [about for what, about, _ in said.findings if what == "one-path"]
        rows = sum(any("/Data/" in path for path in about) for about in twice)
        said.numbers = {"bindings": rows, "texts": len(twice) - rows, "items": len(self.kinds), "homeless": len(self.kinds) - len(said.to), "meet": len(meet), "become": len(folds), "parted": len(parted), "move": len(move),
                        "stay": len(said.to) - len(meet) - len(parted) - len(move), "up": sum(step[2] == "upper" for step in splits), "down": sum(step[2] == "lower" for step in splits),
                        "new_above": sum(step[2] == "upper" and step[5] for step in splits), "gone": len(self.ours) - len(stays), "built": len(built),
                        "tools": len(self.ours) - len(stays) + len(files) - len(built) - files.count("Files/app-descriptor.json"), "folds": {kind: sum(step[1] == kind for step in folds) for kind in {step[1] for step in folds}}}
        joined = {(step[2], part.partition(": ")[0]): step for step in folds for part in step[3]}
        things: dict[str, dict[object, set[str]]] = {}  # package then -> what lies in it -> the packages its copies are from
        for path in self.kinds:
            for to in {said.to.get(path, old(path)), self.second.get(path)} - {None}:
                things.setdefault(to, {}).setdefault(joined.get((to, path), path), set()).add(old(path))
        for name, here in things.items():
            today = {path for path in self.kinds if old(path) == name}
            known = sum(name in homes for homes in here.values())
            said.rows.add((name, len(today), len(here) - known, len(here), sum(name not in (said.to.get(path, name), self.second.get(path)) for path in today), name not in self.ours))

    def supplied(self, edges: set[tuple[str, str]]) -> None:
        """What each new package takes over of the stock packages: all that its items could reach, less what one below it has already."""
        def below(start: str, further) -> set[str]:
            found: set[str] = set()
            todo = [start]
            while todo:
                for name in further(todo.pop()):
                    if name not in found:
                        found.add(name)
                        todo.append(name)
            return found

        def stock_of(package: str) -> set[str]:
            return {name for one in {package} | below(package, self.ours.get) for name in self.outside[one]}

        homes: dict[str, set[str]] = {MODEL: {MODEL}}
        for path, to in self.said.to.items():
            homes.setdefault(to, set()).add(path.partition("/")[0])
        for path, other in self.second.items():
            homes[other].add(path.partition("/")[0])
        all_of = {to: {name for home in packages for name in stock_of(home)} for to, packages in homes.items()}
        reach = {to: below(to, lambda one: [target for source, target in edges if source == one]) for to in homes}
        for to, names in all_of.items():
            has = {name for other in reach[to] if to not in reach[other] for name in all_of[other]} | (self.outside[MODEL] if to == MODEL else set())
            self.said.steps |= {("gain", to, name, False, uid(name), frozenset()) for name in names - has}


def write(root: Path, size: dict[str, int] = SMALL, planted: tuple[str, ...] = PLANTED, seed: int = 7) -> Answers:
    world = _World(root, size, planted, seed)
    world.bulk()
    world.folds()
    for what in planted:
        world.chance = random.Random(f"{seed} {what}")  # so that one case taken out leaves the others as they are
        getattr(world, {"parted": "parted_ones"}.get(what, what.replace(" ", "_")))()
    return world.finish()
