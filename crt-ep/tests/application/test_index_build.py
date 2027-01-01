"""The names of a workspace and the entry of one item, with files and readers that are values."""

import json
import os
import re

from by_hand import look_of

from crt_ep.application.index.build import MOST_KEYS, Around, build, cultures, digest_of_strings, matched_again
from crt_ep.application.index.inputs import Now, Reading, behind, made_from
from crt_ep.application.index.symbols import Symbols, mentioned, symbols
from crt_ep.application.ports.files import Text
from crt_ep.application.ports.kinds import Hit, Inputs, Item
from crt_ep.domain.csharp.type_places import declared_type_names
from crt_ep.domain.schema.identity import Identity, NodeId, Reference
from crt_ep.domain.schema.references import SchemaEdge

BASE, OWN = "5d2a1c3e-0000-4000-8000-000000000001", "5D2A1C3E-0000-4000-8000-00000000000A"
ORDER, ROWS, CODE = NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrRows"), NodeId("UsrPkg", "Files", "Files/x.cs")
WIDE = "UTF-16; the platform reads UTF-8"


NOTHING = Inputs(frozenset(), frozenset(), frozenset(), frozenset(), {}, {}, True)


class Files:
    """`texts`: {path in the package: text, a `Text`, or an error to raise}; `folders`: those without a file. The look has them all."""

    def __init__(self, texts, folders=()):
        self.texts, self.folders = texts, folders

    def text(self, package, path):
        found = self.texts[path]
        if isinstance(found, Exception):
            raise found
        return found if isinstance(found, Text) else Text(found)

    now = None  # the look of a disk that stands still, when there is more than these files

    def stamp(self, path):
        return (self.now or self.look()).stamp(path)

    def look(self):
        return look_of({"packages/UsrPkg": None} | {f"packages/UsrPkg/{path}": [1, 1] for path in self.texts} | {f"packages/UsrPkg/{folder}": None for folder in self.folders})


class Readers:
    def __init__(self, item=Item("object", "Order", "2 columns", "BaseEntity", "EntitySchemaManager", "u1", (), name="UsrOrder"), inputs=NOTHING):
        self.item, self.inputs, self.asked = item, inputs, []

    def build_item(self, node, files, culture, platform):
        self.asked.append((node, tuple(files), culture, platform))
        return self.item, self.inputs

    def object_named(self, name, platform):
        self.asked.append((name, platform))
        return (name.title(), "u9"), self.inputs


def built(node, files, readers=None, names=(), culture="en-US", look=None):
    """Without what it was made from: that is asked for by name."""
    entry = made(node, files, readers, names, culture, look)
    entry.pop("made_from")
    return entry


def made(node, files, readers=None, names=(), culture="en-US", look=None, spellings=None, types=None):
    found = Symbols(dict(names), {} if spellings is None else dict(spellings), {} if types is None else dict(types))
    files.now = look
    return build(files, Around(Now(look or files.look(), {}), readers or Readers(), found, "", frozenset()), node, culture, "8.3.2")


# ---------- the names ----------

def test_which_name_means_which_item():
    layer = Identity(OWN, "UsrOrder", "EntitySchemaManager", Reference(BASE.upper(), "UsrOrder"), replacing=True)
    files = Files({"Files/a.cs": "class UsrView { }\ninterface IUsrOne { }\nstruct UsrB { }\nrecord UsrA { }\nclass USRB { }\n",
                   "Files/b.cs": "enum IUsrOne { }\nrecord UsrOrder\n", "Files/gone.cs": PermissionError("closed"),
                   "Files/wide.cs": Text("class UsrRefused { }\n", refused=WIDE, where="Files/wide.cs"), "SqlScripts/UsrView/descriptor.json": "{}", "SqlScripts/UsrScript/descriptor.json": "{}"})

    def names():
        return symbols(Reading(files, files.look()), {"UsrPkg/Schemas/UsrOrder": layer})

    assert declared_type_names("class UsrB {}\ninterface IUsrA {}\nstruct UsrB {}") == ["IUsrA", "UsrB"]
    found = names()
    assert found.names == {"usrorder": "UsrOrder", OWN.lower(): "UsrOrder", BASE: "UsrOrder",  # a lookup points at the UId of the base
                           "usrview": "UsrView", "usrscript": "UsrScript", "iusrone": "Files/a.cs", "usra": "Files/a.cs", "usrb": "Files/a.cs"}  # a type takes no name that is there
    assert found.spellings == {"usra": ("UsrA",), "usrb": ("USRB", "UsrB")}  # C# file types declared in one file only; iusrone is ambiguous, schemas/scripts need no entry
    assert mentioned([("Files/use.cs", "var x = IUsrOne.Max;")], found, "Files/use.cs") == {"Files/a.cs": "text"}
    files.texts["Files/a.cs"] = "class UsrView { }"  # first file loses duplicate type -> second wins and becomes unambiguous
    after = names()
    assert after.names["iusrone"] == "Files/b.cs" and after.spellings["iusrone"] == ("IUsrOne",)
    files.texts["Files/b.cs"] = "record UsrOrder"  # last file loses it -> gone; object keeps its name
    assert "iusrone" not in names().names and names().names["usrorder"] == "UsrOrder"
    look = files.look()
    files.texts["Files/late.cs"] = "class UsrLate {}"  # it came after the look: it is not there yet
    assert "usrlate" not in symbols(Reading(files, look), {}).names and "usrlate" in names().names


def test_source_schema_types_enter_symbols_with_all_rules():
    """T12B: declared types of `SourceCodeSchemaManager` `.cs` files enter `types` (exact case) and `spellings` with S2 and `unread`; comments, other managers, and `*.Autogenerated.cs` do not."""
    schemas = {
        "UsrPkg/Schemas/UsrLogic": Identity("5d2a1c3e-0000-4000-8000-000000000011", "UsrLogic", "SourceCodeSchemaManager"),
        "UsrPkg/Schemas/UsrOther": Identity("5d2a1c3e-0000-4000-8000-000000000012", "UsrOther", "SourceCodeSchemaManager"),
        "UsrPkg/Schemas/UsrClosed": Identity("5d2a1c3e-0000-4000-8000-000000000013", "UsrClosed", "SourceCodeSchemaManager"),
        "UsrPkg/Schemas/UsrWide": Identity("5d2a1c3e-0000-4000-8000-000000000014", "UsrWide", "SourceCodeSchemaManager"),
        "UsrPkg/Schemas/UsrOrder": Identity("5d2a1c3e-0000-4000-8000-000000000015", "UsrOrder", "EntitySchemaManager"),
    }
    files = Files({
        "Schemas/UsrLogic/UsrLogic.cs": "// the class that matters\npublic class UsrHelper { }\npublic class UsrShared { }\npublic class Type { }\n",
        "Schemas/UsrLogic/UsrLogic.Autogenerated.cs": "class UsrAutoOnly { }\n",
        "Schemas/UsrOther/UsrOther.cs": "class UsrShared { }\nclass UsrOrder { }\nclass UsrDupWithFile { }\n",
        "Schemas/UsrClosed/UsrClosed.cs": PermissionError("closed"),
        "Schemas/UsrWide/UsrWide.cs": Text("class UsrRefused { }\n", refused=WIDE, where="Schemas/UsrWide/UsrWide.cs"),
        "Schemas/UsrOrder/UsrOrder.cs": "class UsrEntityHelper { }\n",
        "Files/cs/UsrFile.cs": "class UsrDupWithFile { }\n",
    })
    reading = Reading(files, files.look())
    found = symbols(reading, schemas)
    assert "usrhelper" not in found.names and "usrshared" not in found.names and "type" not in found.names and "that" not in found.names
    assert found.types == {"UsrHelper": "UsrLogic", "UsrShared": "UsrLogic", "Type": "UsrLogic"}
    assert found.spellings["usrhelper"] == ("UsrHelper",) and found.spellings["type"] == ("Type",) and "usrshared" not in found.spellings
    assert found.names["usrdupwithfile"] == "Files/cs/UsrFile.cs" and "usrdupwithfile" not in found.spellings and "UsrDupWithFile" not in found.types
    assert found.names["usrorder"] == "UsrOrder" and "usrorder" not in found.spellings and "UsrOrder" not in found.types
    assert "UsrEntityHelper" not in found.types and "UsrAutoOnly" not in found.types and "UsrRefused" not in found.types and "that" not in found.types
    assert reading.unread == {"packages/UsrPkg/Schemas/UsrClosed/UsrClosed.cs"}
    assert mentioned([("Schemas/UsrA/metadata.json", '{"type": "string"}')], found, "UsrA") == {}
    assert mentioned([("Schemas/UsrA/metadata.json", '{"Type": "string"}')], found, "UsrA") == {"UsrLogic": "literal"}
    assert mentioned([("Files/cs/Use.cs", 'var s = "type";\n// Type\n')], found, "Files/cs/Use.cs") == {"UsrLogic": "text"}
    assert mentioned([("Schemas/UsrA/UsrA.js", 'var a = "type"; var b = Type;')], found, "UsrA") == {"UsrLogic": "text"}
    assert mentioned([("Schemas/UsrA/UsrA.js", 'var a = "Type";')], found, "UsrA") == {"UsrLogic": "literal"}
    assert mentioned([("Files/cs/Use.cs", "Type t = null;\n")], found, "Files/cs/Use.cs") == {"UsrLogic": "type"}
    assert mentioned([("Files/cs/Use.cs", "UsrHelper.Run();\n")], found, "Files/cs/Use.cs") == {"UsrLogic": "type"}
    assert mentioned([("Files/cs/Use.cs", "UsrShared.Run();\n")], found, "Files/cs/Use.cs") == {"UsrLogic": "text"}


def test_what_a_text_mentions():
    found = Symbols({"usrorder": "UsrOrder", "usrstatus": "UsrStatus", "usrbox": "Files/cs/UsrBox.cs", OWN.lower(): "UsrFar"},
                    {"usrorder": ("UsrOrder",), "usrstatus": ("UsrStatus",), "usrbox": ("UsrBox",)}, {})
    # each of the five reasons on a minimal text
    assert mentioned([("Files/cs/A.cs", f'"{OWN}"')], found, "UsrSelf") == {"UsrFar": "uid"}
    assert mentioned([("Schemas/A/a.sql", "select UsrOrder")], found, "UsrSelf", deps=["usrorder"]) == {"UsrOrder": "metadata"}
    assert mentioned([("Files/cs/A.cs", "var b = new UsrBox();")], found, "UsrSelf") == {"Files/cs/UsrBox.cs": "type"}
    assert mentioned([("Files/cs/A.cs", 'var s = "UsrBox";')], found, "UsrSelf") == {"Files/cs/UsrBox.cs": "literal"}
    assert mentioned([("Schemas/A/metadata.json", '{"x": "UsrOrder"}')], found, "UsrSelf") == {"UsrOrder": "literal"}
    assert mentioned([("Files/cs/A.cs", "// UsrBox")], found, "UsrSelf") == {"Files/cs/UsrBox.cs": "text"}
    assert mentioned([("SqlScripts/A/A.sql", "select * from UsrOrder")], found, "UsrSelf") == {"UsrOrder": "text"}
    # surest wins across two texts (in either order)
    for pair in ((("SqlScripts/A/A.sql", "UsrOrder"), ("Schemas/A/a.json", '"UsrOrder"')), (("Schemas/A/a.json", '"UsrOrder"'), ("SqlScripts/A/A.sql", "UsrOrder"))):
        assert mentioned(pair, found, "UsrSelf") == {"UsrOrder": "literal"}
    for pair in ((("Files/cs/A.cs", 'var s = "UsrBox";'), ("Files/cs/B.cs", "UsrBox b;")), (("Files/cs/B.cs", "UsrBox b;"), ("Files/cs/A.cs", 'var s = "UsrBox";'))):
        assert mentioned(pair, found, "UsrSelf") == {"Files/cs/UsrBox.cs": "type"}
    with_own = Symbols(found.names | {OWN.lower(): "UsrOrder"}, found.spellings, {})
    assert mentioned([("Files/cs/A.cs", "UsrOrder o;"), ("Schemas/A/a.json", OWN)], with_own, "UsrSelf", deps=["UsrOrder"]) == {"UsrOrder": "uid"}
    # case matters for C# type positions, and an item never mentions itself
    assert mentioned([("Files/cs/A.cs", "var b = new usrbox();")], found, "UsrSelf") == {"Files/cs/UsrBox.cs": "text"}
    assert mentioned([("Files/cs/A.cs", f'x = USRORDER.UsrStatus; "{OWN}" UsrOrder;'), ("SqlScripts/B/B.sql", "UsrOrder UsrOrders")], found, "UsrStatus") == {"UsrFar": "uid", "UsrOrder": "text"}
    assert mentioned([], found, "") == {} and mentioned([("Files/cs/A.cs", "UsrOrder")], Symbols({"usrorder": "usrorder"}, {"usrorder": ("usrorder",)}, {}), "UsrOrder") == {}


def test_t12_review_cases():
    """Known limits from the T12 review: attribute by stem is missed; duplicate type is `text`; `define([...])` and rule JSON without an edge are `literal`."""
    files = Files({
        "Files/UsrMarkAttribute.cs": "namespace Usr {\n    public class UsrMarkAttribute : System.Attribute {}\n}",
        "Files/UsrDupA.cs": "namespace Usr.A {\n    public class UsrShared { public static int X = 1; }\n}",
        "Files/UsrDupB.cs": "namespace Usr.B {\n    public class UsrShared { public static int X = 2; }\n}",
        "Files/UsrMarked.cs": "namespace Usr {\n    [UsrMark]\n    public class UsrMarked {}\n}",
        "Files/UsrDupUse.cs": "namespace Usr {\n    public class UsrDupUse { int Y() { return UsrShared.X; } }\n}",
        "Schemas/UsrCallPage/UsrCallPage.js": 'define("UsrCallPage", ["UsrTargetObj"], function() { return {}; });',
        "Schemas/UsrRule/metadata.json": '{"MetaData": {"Schema": {"AD4": {"BRS1": [{"BRX1": "UsrTargetObj"}]}}}}',
    })
    found = symbols(Reading(files, files.look()), {"UsrPkg/Schemas/UsrTargetObj": Identity(BASE, "UsrTargetObj", "EntitySchemaManager")})
    # (1) attribute written by its stem -> not found at all
    assert mentioned([("Files/UsrMarked.cs", files.texts["Files/UsrMarked.cs"])], found, "Files/UsrMarked.cs") == {}
    # (2) type declared by two files -> uncertain `text` (not confirmed `type`)
    assert mentioned([("Files/UsrDupUse.cs", files.texts["Files/UsrDupUse.cs"])], found, "Files/UsrDupUse.cs") == {"Files/UsrDupA.cs": "text"}
    # (3) `define([...])` without an extractor edge -> weak `literal`
    page_entry = built(NodeId("UsrPkg", "Schemas", "UsrCallPage"), Files({"Schemas/UsrCallPage/UsrCallPage.js": files.texts["Schemas/UsrCallPage/UsrCallPage.js"]}),
                       Readers(Item("page", "", "0 elements", None, "ClientUnitSchemaManager", "u2", (), name="UsrCallPage")), found.names)
    assert page_entry["reasons"] == {"UsrTargetObj": "literal"}
    # (4) object in a business rule JSON without an extractor edge -> weak `literal`
    rule_entry = built(NodeId("UsrPkg", "Schemas", "UsrRule"), Files({"Schemas/UsrRule/metadata.json": files.texts["Schemas/UsrRule/metadata.json"]}),
                       Readers(Item("rules", "", "1 rule", None, "AddonSchemaManager", "u3", (), name="UsrRule")), found.names)
    assert rule_entry["reasons"] == {"UsrTargetObj": "literal"}


def test_what_the_store_has_no_row_for_is_an_error():
    """What a reader took from a file and the store keeps in a column as it is; and a file that did not open is said by its item."""
    big, half = 10**30, "\ud800"
    for what, item in {
            "the caption is no text: [1]": Item("page", [1]), "the parent is no text: {'a': 1}": Item("page", parent={"a": 1}), f"the name of one of the parameters is no text: {big}": Item("page", captions={"parameters": {big: "x"}}),
            "the caption of one of the elements is no text: [1]": Item("page", captions={"elements": ["UsrA", {"name": "UsrB", "caption": [1]}]}),
            "it says half of a surrogate pair, which is no text: '\\ud800'": Item("page", summary=half)}.items():
        assert built(ORDER, Files({"Schemas/UsrOrder/a.js": "UsrStatus"}), Readers(item), {"usrstatus": "UsrStatus"}) == {
            "kind": "page", "caption": "", "summary": "", "parent": None, "error": what, "files": {"Schemas/UsrOrder/a.js": [1, 1]}, "refs": ["UsrStatus"], "reasons": {"UsrStatus": "text"}}, what
    entry = made(CODE, Files({"Files/x.cs": PermissionError("closed")}), Readers(Item("csharp", 5)))
    assert entry["unread"] == ["packages/UsrPkg/Files/x.cs"] and entry["caption"] == 5 and "error" not in entry


# ---------- a schema ----------

def test_the_entry_of_a_schema():
    files = Files({"Schemas/UsrOrder/metadata.json": "UsrStatus", "Schemas/UsrOrder/note.txt": "UsrNote", "Resources/UsrOrder.Entity/resource.en-US.xml": '<Item Name="A" Value="UsrNote" /><Item Name="B" Value="" />',
                   "Resources/UsrOrder.Entity/resource.uk-UA.xml": '<Item Name="A" X="1" Value="a" />'})
    readers = Readers(Item("object", "Order", "2 columns", "BaseEntity", "EntitySchemaManager", "u1", (SchemaEdge("object", "UsrStatus", "u2", "lookup"),), {"columns": {"UsrA": "A"}}, name="UsrOrder"))
    entry = built(ORDER, files, readers, {"usrstatus": "UsrStatus", "usrnote": "UsrNote"})
    assert entry == {"kind": "object", "caption": "Order", "summary": "2 columns", "parent": "BaseEntity", "files": {path: [1, 1] for path in files.texts}, "refs": ["UsrStatus"],
                     "reasons": {"UsrStatus": "metadata"}, "deps": [{"kind": "object", "name": "UsrStatus", "via": "lookup", "ref": "uid", "uid": "u2"}], "columns": {"UsrA": "A"}, "traits": ["unclear"],  # the text is no metadata
                     "manager": "EntitySchemaManager", "uid": "u1", "resources": {"cultures": ["en-US", "uk-UA"], "keys": 2, "missing": {"uk-UA": 1}}}
    assert readers.asked == [(ORDER, tuple(files.texts), "en-US", "8.3.2")]
    entry |= {"made_from": {"owned": ["UsrOrder.Entity"]}}
    again = matched_again(files, Around(Now(files.look(), {}), readers, Symbols({"usrstatus": "UsrNew"}, {"usrstatus": ("UsrNew",)}, {}), "", frozenset()), ORDER, entry)
    assert again == entry | {"refs": ["UsrNew"], "reasons": {"UsrNew": "literal"}} and list(again) == list(entry) and entry["refs"] == ["UsrStatus"]  # the old entry stays as it was
    again_same = matched_again(files, Around(Now(files.look(), {}), readers, Symbols({"usrstatus": "UsrStatus"}, {"usrstatus": ("UsrStatus",)}, {}), "", frozenset()), ORDER, entry)
    assert again_same == entry  # matched_again uses `deps` to keep `metadata`


def test_guessed_edge_does_not_confirm_metadata():
    """M1: `via` in `UNCONFIRMED_EDGE_VIAS` (`string`, `uncovered`) stays in `deps` without confirming `metadata`; `table` and `query` confirm `metadata`."""
    files = Files({"Files/x.cs": 'namespace Usr { class UsrSaid { string s = "UsrStatus"; } }'})
    guessed = Readers(Item("csharp", "", "1 type", None, None, None, (SchemaEdge("object", "UsrStatus", None, "string", "text"),)))
    entry = built(CODE, files, guessed, {"usrstatus": "UsrStatus"})
    assert entry["deps"] == [{"kind": "object", "name": "UsrStatus", "via": "string", "ref": "text"}]
    assert entry["refs"] == ["UsrStatus"] and entry["reasons"] == {"UsrStatus": "literal"}
    again = matched_again(files, Around(Now(files.look(), {}), guessed, Symbols({"usrstatus": "UsrStatus"}, {}, {}), "", frozenset()), CODE, entry | {"made_from": {}})
    assert again["reasons"] == {"UsrStatus": "literal"}
    uncovered = Readers(Item("csharp", "", "1 type", None, None, None, (SchemaEdge("unknown", "UsrStatus", None, "uncovered", "text"),)))
    assert built(CODE, files, uncovered, {"usrstatus": "UsrStatus"})["reasons"] == {"UsrStatus": "literal"}
    sql_table = Readers(Item("csharp", "", "1 type", None, None, None, (SchemaEdge("object", "UsrStatus", None, "table", "text"),)))
    assert built(CODE, files, sql_table, {"usrstatus": "UsrStatus"})["reasons"] == {"UsrStatus": "metadata"}
    confirmed = Readers(Item("csharp", "", "1 type", None, None, None, (SchemaEdge("object", "UsrStatus", None, "query", "name"),)))
    assert built(CODE, files, confirmed, {"usrstatus": "UsrStatus"})["reasons"] == {"UsrStatus": "metadata"}


def test_an_empty_resource_folder_is_not_none():
    texts = {"Schemas/UsrOrder/metadata.json": ""}
    assert built(ORDER, Files(texts, ["Resources/UsrOrder.Entity"]))["resources"] == {"cultures": [], "keys": 0, "missing": {}} and "resources" not in built(ORDER, Files(texts))


def test_a_file_in_the_windows_code_page_is_said_wherever_it_is():
    for path in ("Schemas/UsrOrder/x.js", "Resources/UsrOrder.Entity/resource.en-US.xml"):
        files = Files({"Schemas/UsrOrder/metadata.json": "", path: Text("", cp1251=True)})
        assert built(ORDER, files)["summary"] == "2 columns (cp1251)", path
        assert built(ORDER, files, Readers(Item(summary="x", error="broken")))["summary"] == "x", path


def test_a_refused_file_is_the_error_of_its_item():
    strings = "Resources/UsrOrder.Entity/resource.en-US.xml"
    files = Files({"Schemas/UsrOrder/x.js": "", strings: Text(refused=WIDE, where=strings)})
    assert built(ORDER, files)["error"] == f"{strings}: {WIDE}" == built(ORDER, files, Readers(Item(error="ValueError: y")))["error"]  # also when a reader stopped before
    said = f"x: {WIDE} as the reader says it"
    assert built(ORDER, files, Readers(Item(error=said)))["error"] == said  # it stopped at the same bytes


def test_a_descriptor_is_there_in_any_spelling_the_disk_takes():
    """Else the item of `DESCRIPTOR.JSON` would say nothing of what its descriptor lacks. A script beside it has nothing to do with it."""
    files = Files({"Schemas/UsrOrder/DESCRIPTOR.JSON": "{}", "SqlScripts/UsrOrder/descriptor.json": "{}"})
    for item, missing in ((Item("object", manager="EntitySchemaManager", name="UsrOrder"), "UId"), (Item("object", manager="EntitySchemaManager", uid="u1"), "Name"), (Item("object", uid="u1", name="UsrOrder"), "ManagerName")):
        said = built(ORDER, files, Readers(item)).get("error", "")
        assert said.startswith(f"ValueError: descriptor.json: missing {missing} (raised") if os.name == "nt" else not said, (missing, said)
        assert "error" not in built(NodeId("UsrPkg", "SqlScripts", "UsrOrder"), files, Readers(item))


def test_a_schema_without_a_manager_and_a_closed_resource():
    files = Files({"Schemas/UsrOrder/descriptor.json": "{}"})
    entry = built(ORDER, files, Readers(Item("object")))
    assert entry["kind"] == "?" and re.fullmatch(r"ValueError: descriptor\.json: missing ManagerName \(raised at build\.py:\d+\)", entry["error"]) and "uid" not in entry, entry
    for uid, name, missing in ((None, "UsrOrder", "UId"), ("u1", None, "Name"), (None, None, "UId")):  # nobody finds it, and it says so itself
        entry = built(ORDER, files, Readers(Item("object", manager="EntitySchemaManager", uid=uid, name=name)))
        assert entry["error"].startswith(f"ValueError: descriptor.json: missing {missing} (raised at build.py:") and entry["kind"] == "object" and "uid" not in entry, entry
    assert "error" not in built(CODE, Files({"Files/x.cs": ""}), Readers(Item("csharp")))  # what has no descriptor needs none
    strings = "Resources/UsrOrder.Entity/resource.en-US.xml"
    entry = built(ORDER, Files({"Schemas/UsrOrder/metadata.json": "", strings: PermissionError("closed")}))
    assert re.fullmatch(r"PermissionError: closed \(raised at test_index_build\.py:\d+\)", entry["error"]) and "resources" not in entry, entry  # the line that raised, not the one that caught


# ---------- a binding ----------

def binding(columns, *rows, translated=(), **more):
    texts = {"Data/UsrRows/descriptor.json": json.dumps({"Descriptor": {"Schema": {"Name": "usrStatus"}, "Columns": columns}}), "Data/UsrRows/data.json": json.dumps({"PackageData": list(rows)}), **more}
    texts |= {f"Data/UsrRows/Localization/data.{culture}.json": json.dumps({"PackageData": found}) for culture, found in translated}
    return Files(texts)


def row(**values):
    return {"Row": [{"ColumnName": name, "Value": value} for name, value in values.items()]}


def test_the_entry_of_a_binding():
    columns = [{"ColumnName": "Code", "ColumnUId": "A", "IsKey": True}, {"ColumnName": "Name", "ColumnUId": "B"}]
    files = binding(columns, {"Row": [{"SchemaColumnUId": "a", "Value": "new"}]}, row(Code="done", Name="Done"), translated=[("en-US", [row(Code="NEW", Name="New")]), ("uk-UA", [row(Code="new", Name="Novyi")])])
    readers = Readers()
    entry = built(ROWS, files, readers, {"usrstatus": "UsrStatus"}, culture="uk-UA")
    assert entry == {"schema": "usrStatus", "columns": ["Code", "Name"], "rows": 2, "keys": [{"value": "new", "caption": "Novyi"}, {"value": "done", "caption": "Done"}],
                     "files": {path: [1, 1] for path in files.texts}, "refs": ["UsrStatus"], "reasons": {"UsrStatus": "metadata"},
                     "deps": [{"kind": "object", "name": "Usrstatus", "via": "binds", "ref": "name", "uid": "u9", "detail": ["Code", "Name"]}]}
    assert readers.asked == [("usrStatus", "8.3.2")] and list(entry) == ["schema", "columns", "rows", "keys", "files", "refs", "reasons", "deps"]


def test_a_row_without_its_value_takes_the_first_translation():
    columns = [{"ColumnName": "Id", "IsKey": True}, {"ColumnName": "Name"}]
    files = binding(columns, row(Id="1"), row(Id="2"), translated=[("en-US", [row(Id="1", Name="New")]), ("uk-UA", [row(Id="1", Name="Novyi")])])
    assert built(ROWS, files, culture="de-DE")["keys"] == [{"value": "New", "caption": "New"}]


def test_a_long_binding_counts_all_rows_and_keeps_some_keys():
    entry = built(ROWS, binding([{"ColumnName": "Name"}], *(row(Name=str(number)) for number in range(MOST_KEYS + 5))))
    assert entry["rows"] == MOST_KEYS + 5 and [key["value"] for key in entry["keys"]] == [str(number) for number in range(MOST_KEYS)]


def test_the_errors_of_a_binding():
    good = binding([{"ColumnName": "Name"}])
    for path, content, said in (("Data/UsrRows/descriptor.json", FileNotFoundError(), "ValueError: Data/UsrRows/descriptor.json: missing"), ("Data/UsrRows/data.json", " ", "ValueError: Data/UsrRows/data.json: empty file"),
                                ("Data/UsrRows/data.json", "{", "ValueError: Data/UsrRows/data.json: not JSON ("), ("Data/UsrRows/descriptor.json", "{}", "KeyError: 'Descriptor'")):
        entry = built(ROWS, Files(good.texts | {path: content}))
        assert entry["error"].startswith(said) and re.search(r" \(raised at build\.py:\d+\)$", entry["error"]) and entry["refs"] == [] and entry["reasons"] == {} and "rows" not in entry, entry
    for path in ("Data/UsrRows/data.json", "Data/UsrRows/filter.json"):  # one that is read for its rows, and one that is only searched
        entry = built(ROWS, Files(good.texts | {path: Text(refused=WIDE, where=f"{path}:7")}))
        assert entry["error"] == f"{path}:7: {WIDE}"



# ---------- what an item was made from ----------

FAR, CHILD = "packages/UsrFar/Schemas/UsrBase", Identity("U7", "UsrBase", "EntitySchemaManager", Reference("U1", "UsrBase"), True)


def far(files, stamp=(5, 5), **more):
    """The look at the files with another package beside them."""
    mine = {f"packages/UsrPkg/{path}": [1, 1] for path in files.texts} | {f"packages/UsrPkg/{folder}": None for folder in files.folders}
    return look_of(mine | {f"{FAR}/metadata.json": stamp} | {f"{FAR}/{name}": found for name, found in more.items()})


def test_an_item_keeps_what_it_was_made_from():
    """The files of others with their time in the look, what is not there, the lists and the look-ups; not its own files, they are in the entry."""
    hit = Hit("UsrFar/Schemas/UsrBase", "UsrBase", "u7", "u1", "EntitySchemaManager")
    asked = Inputs(frozenset({"packages/UsrPkg/Schemas/UsrOrder/metadata.json", f"{FAR}/metadata.json", f"{FAR}/late.js"}), frozenset({FAR}), frozenset({f"{FAR}/gone.js"}), frozenset({f"{FAR}/closed.js"}),
                   {(FAR, "*.js"): frozenset({"b.js", "A.js"})}, {("usrbase", None): (hit,), ("usrnone", "EntitySchemaManager"): ()}, True)
    files = Files({"Schemas/UsrOrder/metadata.json": "UsrStatus"}, ["Resources/UsrOrder.Entity"])
    entry = made(ORDER, files, Readers(inputs=asked), look=far(files))
    assert entry["made_from"] == {
        "files": {f"{FAR}/metadata.json": [5, 5], f"{FAR}/late.js": "?", FAR: "", f"{FAR}/gone.js": None, f"{FAR}/closed.js": "?"}, "lists": {FAR: {"*.js": ["A.js", "b.js"]}},
        "schemas": {"": {"usrbase": [["UsrFar/Schemas/UsrBase", "UsrBase", "u7", "u1", "EntitySchemaManager"]]}, "EntitySchemaManager": {"usrnone": []}}, "owned": ["UsrOrder.Entity"]}
    look = far(files)
    not_all = made(ORDER, files, Readers(inputs=Inputs(*[frozenset()] * 4, {}, {}, False)), look=look)["made_from"]
    assert not_all == {"owned": ["UsrOrder.Entity"], "look": look.digest} and made(CODE, Files({"Files/x.cs": ""}), Readers(Item("csharp")))["made_from"] == {}


def test_two_answers_about_one_path_are_none():
    """In one record or in two; also when one of them is what the look says. What is said twice alike stands."""
    files, there, gone = Files({"Schemas/UsrOrder/x.js": ""}), f"{FAR}/metadata.json", f"{FAR}/gone.js"
    reading = Reading(files, far(files))

    def asked(given=(), folders=(), absent=(), listed=()):
        return Inputs(frozenset(given), frozenset(folders), frozenset(absent), frozenset(), dict(listed), {}, True)

    def said(*given):
        return made_from(ORDER, {"Schemas/UsrOrder/x.js": [1, 1]}, list(given), reading)

    assert said(asked([there], absent=[gone]), asked([there], absent=[gone])) == {"files": {there: [5, 5], gone: None}}
    for given in ((asked([there, gone], absent=[there, gone]),), (asked([there]), asked(absent=[there]), asked([gone]), asked(absent=[gone])), (asked(absent=[there, gone]), asked(folders=[there, gone]))):
        assert said(*given) == {"files": {there: "?", gone: "?"}}, given
    own = "packages/UsrPkg/Schemas/UsrOrder/x.js"
    assert said(asked(absent=[own])) == {"files": {own: None}} and said(asked(folders=[own])) == {"files": {own: ""}}  # another answer than the look has
    assert said(asked([own])) == {} and said(asked([own], absent=[own])) == {"files": {own: "?"}}
    one, other = asked(listed={(FAR, "*"): frozenset({"a"})}), asked(listed={(FAR, "*"): frozenset()})
    assert "files" not in said(one, one) and said(one, other)["files"] == {FAR: "?"}


def test_a_binding_keeps_the_look_up_of_its_object():
    asked = Inputs(frozenset(), frozenset(), frozenset(), frozenset(), {}, {("usrstatus", "EntitySchemaManager"): ()}, True)
    assert made(ROWS, binding([{"ColumnName": "Name"}]), Readers(inputs=asked))["made_from"] == {"schemas": {"EntitySchemaManager": {"usrstatus": []}}}


def test_a_file_that_came_after_the_look_is_not_there():
    """Also when it can be opened by now: the look says which files an item has."""
    whole = binding([{"ColumnName": "Name"}])
    before = Files({path: text for path, text in whole.texts.items() if not path.endswith("descriptor.json")}).look()
    entry = made(ROWS, whole, look=before)
    assert entry["error"].startswith("ValueError: Data/UsrRows/descriptor.json: missing") and entry["made_from"] == {}, entry


def test_a_file_that_does_not_open_is_to_be_tried_again():
    """Every file the index opens itself, also one that is gone for the moment; and when only the texts are read again."""
    for node, path, texts in ((ORDER, "Schemas/UsrOrder/x.js", {}), (ORDER, "Resources/UsrOrder.Entity/resource.en-US.xml", {"Schemas/UsrOrder/metadata.json": ""}), (CODE, "Files/x.cs", {}),
                              (ROWS, "Data/UsrRows/descriptor.json", {"Data/UsrRows/data.json": "{}"}), (ROWS, "Data/UsrRows/data.json", binding([{"ColumnName": "Name"}]).texts)):
        for error in (PermissionError("closed"), FileNotFoundError("away")):
            assert made(node, Files(texts | {path: error}))["made_from"] == {"files": {f"packages/UsrPkg/{path}": "?"}} | ({"owned": ["UsrOrder.Entity"]} if "Resources" in path else {}), (path, error)
    files = Files({"Files/x.cs": "UsrStatus"})
    entry = made(CODE, files, Readers(Item("csharp")))
    files.texts["Files/x.cs"] = PermissionError("closed")
    again = matched_again(files, Around(Now(files.look(), {}), Readers(), Symbols({}, {}, {}), "", frozenset()), CODE, entry)
    assert again["made_from"] == {"files": {"packages/UsrPkg/Files/x.cs": "?"}} and entry["made_from"] == {}


def test_a_file_in_a_closed_folder_may_be_there():
    """The reader was told that it is not, and nobody knows."""
    files = Files({"Schemas/UsrOrder/x.js": ""})
    look = look_of({f"packages/UsrPkg/{path}": [1, 1] for path in files.texts}, [".creatio-bases/UsrPkg"])
    gone = frozenset({".creatio-bases/UsrPkg/deep/a.json", ".creatio-bases/UsrPkg2/a.json"})
    entry = made(ORDER, files, Readers(inputs=Inputs(frozenset(), frozenset(), gone, frozenset(), {}, {}, True)), look=look)
    assert entry["made_from"] == {"files": {".creatio-bases/UsrPkg/deep/a.json": "?", ".creatio-bases/UsrPkg2/a.json": None}}


def test_a_binding_without_rows_is_not_matched():
    """As it is built, it refers to nothing. One whose file the platform refuses has rows, and is."""
    whole = binding([{"ColumnName": "Name"}])
    around = Around(Now(whole.look(), {}), Readers(), Symbols({"usrstatus": "UsrStatus"}, {"usrstatus": ("UsrStatus",)}, {}), "", frozenset())
    for path, content, refs in (("Data/UsrRows/data.json", "{", []), ("Data/UsrRows/filter.json", Text(refused=WIDE, where="x"), ["UsrStatus"])):
        files = Files(whole.texts | {path: content})
        entry = made(ROWS, files, names={"usrstatus": "UsrStatus"})
        assert "error" in entry and entry["refs"] == refs == matched_again(files, around, ROWS, entry | {"refs": []})["refs"], (path, entry)


def test_the_cultures_and_what_they_were_counted_in():
    """Every resource file of the package, those of no item as well; a file that is refused has none, and one that does not open is said."""
    texts = {"Resources/UsrOrder.Entity/resource.en-US.xml": '<Item Name="A" /><Item Name="B" />', "Resources/UsrNobody.Entity/resource.en-US.xml": '<Item Name="C" />',
             "Resources/UsrNobody.Entity/resource.uk-UA.xml": Text(refused=WIDE), "Resources/UsrNobody.Entity/resource.de-DE.xml": PermissionError("closed"), "Resources/UsrNobody.Entity/note.xml": ""}
    files = Files(texts)
    reading = Reading(files, files.look())
    assert cultures(reading, "UsrPkg") == {"en-US": 3} and reading.unread == {"packages/UsrPkg/Resources/UsrNobody.Entity/resource.de-DE.xml"}
    was = digest_of_strings(files.look(), "UsrPkg")
    for more, is_same in (({"Resources/UsrNobody.Entity/other.xml": "", "Schemas/UsrOrder/x.js": ""}, True), ({"Resources/UsrFar.Entity/resource.en-US.xml": ""}, False)):
        assert (digest_of_strings(Files(texts | more).look(), "UsrPkg") == was) == is_same, more
    stamped = look_of({f"packages/UsrPkg/{path}": [1, 2 if "en-US" in path else 1] for path in texts})
    assert digest_of_strings(stamped, "UsrPkg") != was


def test_when_an_item_is_behind():
    """Each thing it was made from, one at a time; and what is no matter for it."""
    files, schemas = Files({"Schemas/UsrOrder/metadata.json": ""}, ["Resources/UsrOrder.Entity"]), {"UsrFar/Schemas/UsrBase": CHILD}
    look = far(files, **{"A.js": (1, 1)})
    hit = Hit("UsrFar/Schemas/UsrBase", "UsrBase", "u7", "u1", "EntitySchemaManager")
    asked = Inputs(frozenset({f"{FAR}/metadata.json"}), frozenset({FAR}), frozenset({f"{FAR}/gone.js"}), frozenset(), {(FAR, "*.js"): frozenset({"A.js"})},
                   {("usrbase", None): (hit,), ("u1", "EntitySchemaManager"): (hit,), ("u1", "ClientUnitSchemaManager"): (), ("usrnone", None): ()}, True)
    said = made(ORDER, files, Readers(inputs=asked), look=look)["made_from"]

    def what(look=look, schemas=schemas, said=said):
        return list(behind(ORDER, said, Now(look, schemas)))

    assert what() == [] == what(far(files, **{"A.js": (2, 2), "note.txt": (1, 1)}))  # a file it only saw the name of, and one it never asked about
    assert what(far(files, (6, 5), **{"A.js": (1, 1)})) == [f"{FAR}/metadata.json"]
    assert what(far(files, **{"A.js": (1, 1), "gone.js": (1, 1)})) == [f"{FAR}/gone.js", f"*.js in {FAR}"] and what(far(files)) == [f"*.js in {FAR}"]
    assert what(files.look()) == [f"{FAR}/metadata.json", FAR, f"*.js in {FAR}"]
    assert what(far(Files(files.texts), **{"A.js": (1, 1)})) == ["its folders of Resources"]
    assert what(schemas={}) == ["the schema usrbase", "the schema u1"]
    assert what(schemas=schemas | {"UsrPkg/Schemas/UsrNone": Identity("U8", "UsrNone", None)}) == ["the schema usrnone"]
    assert what(schemas=schemas | {"UsrPkg/Schemas/UsrBase": Identity("U1", "UsrBase", "ClientUnitSchemaManager")}) == ["the schema usrbase", "the schema u1"]
    assert what(said={"files": {f"{FAR}/closed.js": "?"}, "owned": ["UsrOrder.Entity"]}) == [f"{FAR}/closed.js did not open or is another one now"]
    assert what(said={"look": look.digest, "owned": ["UsrOrder.Entity"]}) == [] and what(said={"look": "another", "owned": ["UsrOrder.Entity"]}) == ["anything"]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
