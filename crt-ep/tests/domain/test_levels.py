"""The map: where a thing goes, and what of the file is refused. And what a file of a package is."""

from crt_ep.domain.package.architecture import levels_of
from crt_ep.domain.package.files import APPLICATION, BUILT, OWN, TOOL, Builds, builds_of, sort_of, unusual
from crt_ep.domain.package.levels import LAYER, PAGE_BINDING, PAGE_OBJECTS, Said, Thing, parts_of, place
from crt_ep.domain.schema.identity import NodeId, node_at, node_of_file, path_of

LEVELS = [{"level": 1, "package": "UsrModel", "dependsOn": ["CrtBase"]}, {"level": 2, "package": "UsrData"}, {"level": 3, "packages": ["UsrCode"]},
          {"level": 4, "packages": {"UsrService": ["UsrCase*", "UsrQ?"], "*": "UsrPages"}}, {"level": 5, "package": "UsrOnce"}]
HERE = {"UsrOld": "UsrOld", "UsrOther": "UsrOther", "UsrModel": "UsrModel"}
ORDER = NodeId("UsrOld", "Schemas", "UsrOrder")


def thing(kind, name="UsrOrder", *traits, node=ORDER):
    return Thing(node, kind, name, frozenset(traits))


def levels(things=(ORDER,), **said):
    return levels_of({"levels": LEVELS, "map": said}, set(things), HERE)


def test_every_kind_has_its_level():
    known = levels()
    for target, kinds in {"UsrModel": ["object"], "UsrData": ["data", "sql"], "UsrCode": ["source", "csharp", "client", "user-task", "file"],
                          "UsrPages": ["page", "classic", "mobile", "related-page", "rules", "process", "dcm", "service", "addon", "addon:Timeline", "connections", "resources"]}.items():
        assert [kind for kind in kinds if place(known, thing(kind)) != target] == [], target
    assert place(known, thing("object", "UsrOrder", LAYER)) == place(known, thing("data", "UsrOrder", PAGE_BINDING)) == "UsrPages"
    assert place(known, thing("process", "UsrOrder", "script")) == "UsrCode" and place(known, thing("process", "UsrOrder", "opens-page")) == "UsrPages"
    assert place(known, thing("?")) is place(known, thing("schema")) is place(known, thing("")) is None
    assert [place(known, thing("page", name)) for name in ("UsrCaseList", "UsrQ1", "UsrQ12", "usrcase")] == ["UsrService", "UsrService", "UsrPages", "UsrPages"]
    several = levels_of({"levels": [{"level": 1, "package": "UsrModel"}, {"level": 4, "packages": ["UsrA", "UsrB"]}]}, set(), HERE)
    assert place(several, thing("page")) is None is place(several, thing("sql")) and several.number == {"UsrModel": 1, "UsrA": 4, "UsrB": 4}


def test_a_line_goes_before_a_rule_and_the_nearer_one_first():
    rows, file = NodeId("UsrOld", "Data", "UsrRows"), NodeId("UsrOld", "Files", "notes.dat")
    known = levels([ORDER, rows, file], packages=[{"package": "UsrOld", "to": "UsrOnce", "why": "x"}, {"package": "UsrOther", "to": "UsrOther"}],
                   items=[{"item": "UsrOld/Data/UsrRows", "to": "UsrPages"}, {"item": "UsrOld/notes.dat", "to": "UsrOld"}])
    assert (place(known, thing("object")), place(known, thing("data", node=rows)), place(known, thing("", node=file))) == ("UsrOnce", "UsrPages", "UsrOld")
    assert place(known, thing("?", node=NodeId("UsrOther", "Schemas", "UsrX"))) == "UsrOther"
    for path in ("UsrOld/Schemas/UsrOrder", "UsrOld/Files/cs/UsrMade.cs", "UsrOld/notes.dat", "UsrOld/Data/placeholder.txt/x", "UsrOld/Resources/UsrOrder.Entity"):
        assert path_of(node_at(path)) == path
    assert [node_of_file("UsrOld", path) for path in ("Resources/UsrX.Entity/resource.xml", "resources/UsrX.Entity/a/b", "Resources/x.txt", "Files/a")] == [
        NodeId("UsrOld", "Resources", "UsrX.Entity")] * 2 + [NodeId("UsrOld", "Files", "Resources/x.txt"), NodeId("UsrOld", "Files", "Files/a")]
    assert node_at("UsrOld/Schemas/UsrOrder") == ORDER and node_at("UsrOld") is node_at("UsrOld/") is None


def test_what_is_refused_is_said_all_at_once():
    def wrong(data, things=(ORDER,)):
        try:
            levels_of(data, set(things), HERE | {"UsrFolder": "UsrData"})
        except ValueError as error:
            return str(error).splitlines()
        return []

    first = {"level": 1, "package": "UsrModel"}
    for data in ({}, [], None, {"levels": 7}, {"levels": [{"level": 2, "package": "UsrX"}]}, {"levels": [first, first]}, {"levels": [{"level": "1", "package": "UsrModel"}]}, {"levels": [{"level": 1, "packages": ["UsrA", "UsrB"]}]},
                 {"levels": [first, {"level": 2}]}, {"levels": [first, {"level": 2, "package": ""}]}, {"levels": [first, {"level": 2, "package": "UsrModel"}]}, {"levels": [first, {"level": 4, "packages": {"UsrA": "Usr*"}}]},
                 {"levels": [{**first, "dependsOn": ["CrtBase", "UsrModel"]}]}, {"levels": [first, {"level": 2, "package": "UsrData", "packages": ["UsrX"]}]}, {"levels": [{"level": 1, "package": "UsrFolder"}]},
                 *({"levels": [first, {"level": 2, "package": name}]} for name in ("..", ".", "Usr/X", "Usr\\X", "C:", "Usr.", "Usr ", "a\nb", "Usr*")),
                 {"levels": [first, {"level": 4, "packages": {"UsrA": ["Usr[ab]"]}}]}, {"levels": [first, {"level": 4, "packages": {"*": 7}}]}, {"levels": [{**first, "dependsOn": "CrtBase"}]}):
        assert wrong(data), data
    lines = {"packages": [{"package": "UsrOld", "to": "UsrFar"}, {"package": "UsrOther", "to": "UsrModel"}, {"package": "UsrOther", "to": "UsrModel"}, {"package": "UsrGone", "to": "UsrModel"}, {"package": "UsrOld"}, 7],
             "items": [{"item": "UsrOld/Schemas/UsrNone", "to": "UsrModel"}, {"item": "UsrOld/Schemas/UsrOrder", "to": "UsrOther"}, {"item": "", "to": "UsrModel"}],
             "said": [{"line": "gains-allowed", "by": "me"}, {"line": "maybe", "by": "me", "on": "today"}, {"line": "gains-allowed", "by": "me", "on": "today"}, {"line": "gains-allowed", "by": "me", "on": "today"},
                      {"line": "outside-needs-none-of-ours", "by": "me", "on": "today"}, {"line": "without-a-site", "by": "me", "on": "today", "packages": ["CrtBase"]}]}
    said = wrong({"levels": [first, {"level": 2, "package": "UsrData"}], "map": lines})
    assert len(said) == 14 and all(any(part in line for line in said) for part in ("UsrFolder", "two lines", "UsrGone", "UsrFar", "UsrNone", "said twice")), said
    assert wrong({"levels": [first], "map": {"package": []}}) == ["map: takes packages, items and said, and nothing else"] and wrong({"levels": [first], "map": []})
    assert wrong({"levels": [first], "exceptions": [{"schema": "UsrOrder", "package": "UsrOld"}], "rules": [7]}) == []  # the check of the layers reads them, and this does not


def test_what_an_object_is_parted_into():
    """Level 1 has no exception, and a line of the map places a copy and not its parts. What goes elsewhere stays whole, but for a copy over another one: what it adds to the table goes down."""
    def parts(known, *words, node=ORDER):
        return [(part.package, part.role, part.words) for part in parts_of(known, thing("object", "UsrOrder", *words, node=node))]

    lower, upper = ("UsrModel", "lower"), ("UsrPages", "upper")
    at = {to: levels(items=[{"item": "UsrOld/Schemas/UsrOrder", "to": to}]) for to in ("UsrModel", "UsrCode", "UsrOld")}
    for known in (levels(), at["UsrModel"]):
        assert parts(known, "columns", "raised") == [("UsrModel", "", ("columns", "raised"))] and parts(known, "columns", "rights", "key D99") == [(*lower, ("columns",)), (*upper, ("key D99", "rights"))]
    assert parts(at["UsrModel"], LAYER, "columns", "required") == [(*lower, ("columns",)), (*upper, ("required",))] and parts(at["UsrModel"], LAYER) == [("UsrModel", "", ())]
    assert parts(levels(), LAYER, "columns", "index", "required", "raised") == [(*upper, ("raised", "required")), (*lower, ("columns", "index"))]
    assert parts(levels(), LAYER, "required", "raised") == [("UsrPages", "", ("raised", "required"))] and parts(levels(), LAYER, "index") == [(*upper, ()), (*lower, ("index",))]
    assert parts(at["UsrCode"], "columns", "required") == [("UsrCode", "", ("columns", "required"))] and parts(at["UsrCode"], LAYER, "columns") == [("UsrCode", "upper", ()), (*lower, ("columns",))]
    assert parts(at["UsrOld"], LAYER, "columns", "required") == [("UsrOld", "", ("columns", "required"))]  # kept, in no level: with everything in it
    there = NodeId("UsrModel", "Schemas", "UsrOrder")
    kept = levels([there], packages=[{"package": "UsrModel", "to": "UsrModel"}])
    assert parts(kept, "rights", node=there) == [(*lower, ()), (*upper, ("rights",))]
    alone = levels_of({"levels": LEVELS[:1]}, set(), HERE)
    assert parts(alone, "rights") == [(*lower, ()), ("", "upper", ("rights",))] and parts(alone, LAYER) == []
    assert [(part.role, part.words) for part in parts_of(levels(), thing("process", "UsrOrder", "script"))] == [("", ())]


def test_the_bindings_that_go_with_a_page_or_a_process():
    assert {"SysModule", "SysDetail", "VwProcessLibInFolder", "ProcessInModules", "SysSchemaAdminUnitRight", "SysProcessSchemaOperationRight", "Desktop"} < PAGE_OBJECTS and len(PAGE_OBJECTS) == 13


def test_what_the_owner_said():
    known = levels(said=[{"line": "gains-allowed", "by": "the owner", "on": "2027-01-02"}, {"line": "outside-needs-none-of-ours", "by": "the owner", "on": "2027-01-02", "packages": ["CrtB", "CrtA"]}])
    assert known.said == {"gains-allowed": Said("the owner", "2027-01-02", ()), "outside-needs-none-of-ours": Said("the owner", "2027-01-02", ("CrtA", "CrtB"))} and known.needs == {"UsrModel": ("CrtBase",)}


def test_what_a_file_is():
    for sort, paths in {TOOL: ["descriptor.json", "Files/UsrOld.csproj", "UsrOld.slnx", "Files/Directory.Build.targets", "Files/.editorconfig", "packages.config", "Properties/AssemblyInfo.cs", "Files/NuGet/Migrations/1",
                               "Data/placeholder.txt", "Schemas/placeholder.txt"],
                        BUILT: ["Files/obj/project.assets.json", "Files/Bin/netstandard/UsrOld.dll", "Autogenerated/Src/UsrX.cs", "Files/x.pdb", "Files/src/obj/x", "Files/obj/a/bin/b.js"],
                        APPLICATION: ["Files/app-descriptor.json"], OWN: ["Files/src/main.js", "Files/cs/UsrX.cs", "Files/Libs/x.dll", "Assemblies/Some.Lib/Some.Lib.dll", "Files/src/UsrOld.csproj", "Files/objects.json", "Files/cs/obj/x", "Files/cs/x.pdb", "Assemblies/bin/x.dll"],
                        None: ["notes.dat", "Properties/UsrHelper.cs", "Data/UsrRows.txt", "src/main.js", "Resources/x.xml"]}.items():
        assert [path for path in paths if sort_of(path, Builds(frozenset({"files", "files/src"}))) != sort] == [], sort
    for path in ("Files/bin/UsrScript.js", "Files/UsrBundle.cache", "Files/obj/x"):  # without a project nobody builds anything there
        assert sort_of(path, Builds()) == sort_of(path, Builds(frozenset({"files/src"}))) == OWN and sort_of(path, Builds(frozenset({""}))) == OWN
    assert sort_of("bin/x.dll", Builds(frozenset({""}))) == BUILT and sort_of("Autogenerated/Src/UsrX.cs", Builds()) == BUILT
    assert builds_of(["Files/Usr.csproj", "Usr.SLNX", "Files/src/a.js"]).folders == {"files", ""} and builds_of(["Files/Usr.csproj"], {"Files/Usr.csproj": None}) == Builds()
    both = ["Files/Usr.csproj", "Files/UsrOther.csproj"]  # one of two cannot be read, and it can name what the other one does not
    assert builds_of(both, {both[0]: None, both[1]: []}) == Builds() and builds_of([*both, "src/Usr.csproj"], {both[0]: None}).folders == {"src"}
    assert sort_of("Files/bin/x/a.js", builds_of(["Files/Usr.csproj"], {"Files/Usr.csproj": ["bin/*.js"]})) == BUILT
    for name, others in {"bin/a.js": "b", "bin\\*.js": "b.txt", "**/a.js": "b.js", "..\\Files\\bin\\?.js": "aa.js", "bin/**": None, "$(X)\\bin\\a.js": "b.js", "$(X)a.js": "b.js", "bin/$(X)/a.js": "b.js"}.items():  # what a project names is no output of it
        made = builds_of(["Files/Usr.csproj"], {"Files/Usr.csproj": [name]})
        assert sort_of("Files/bin/a.js", made) == OWN and (others is None or sort_of(f"Files/bin/{others}", made) == BUILT), name


def test_what_a_project_names_beyond_the_usual():
    named = [("Terrasoft.Core", ""), ("System", ""), ("CrtLead, Version=1.0", "x"), ("$(Folder)Lib/*.dll", ""), ("CreatioSDK", ""), ("Some.Library", ""), ("Terrasoftly", ""), ("..\\..\\UsrOther\\Files\\UsrOther.csproj", ""),
             ("../UsrFar.csproj", ""), ("CrtFar", "$(RelativePkgFolderPath)/CrtFar/$(StandalonePackageAssemblyPath)/CrtFar.dll"), ("Mine", "Libs/Mine.dll"), ("Newtonsoft.Json", "$(CoreLibPath)/Newtonsoft.Json.dll")]
    for path in ("$(UsrRoot)/UsrLib.csproj", "../UsrLib/UsrLib.csproj", "$(A)\\$(B)\\UsrLib.csproj", "*/UsrLib.csproj"):  # a variable on the way hides nothing
        assert unusual([(path, "")], set()) == ("UsrLib",) and unusual([(path, "")], {"UsrLib"}) == () == unusual([(path.replace("UsrLib.csproj", "$(Name).csproj"), "")], set()), path
    assert unusual(named, {"CrtLead", "UsrOther"}) == ("Mine", "Some.Library", "Terrasoftly", "UsrFar") and unusual([], set()) == ()


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
