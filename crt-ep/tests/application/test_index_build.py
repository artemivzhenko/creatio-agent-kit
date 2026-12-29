"""The names of a workspace and the entry of one item, with files and readers that are values."""

import json
import re

from crt_ep.application.index.build import MOST_KEYS, build, matched_again
from crt_ep.application.index.symbols import declared_types, mentioned, symbols
from crt_ep.application.ports.files import Text
from crt_ep.application.ports.kinds import Item
from crt_ep.domain.schema.identity import Identity, NodeId, Reference
from crt_ep.domain.schema.references import SchemaEdge

BASE, OWN = "5d2a1c3e-0000-4000-8000-000000000001", "5D2A1C3E-0000-4000-8000-00000000000A"
ORDER, ROWS, CODE = NodeId("UsrPkg", "Schemas", "UsrOrder"), NodeId("UsrPkg", "Data", "UsrRows"), NodeId("UsrPkg", "Files", "Files/x.cs")
WIDE = "UTF-16; the platform reads UTF-8"


class Files:
    """`texts`: {path: text, a `Text`, or an error to raise}."""

    def __init__(self, texts, strings=None, schemas=(), scripts=(), rows=()):
        self.texts, self.strings, self.schemas, self.script_names, self.with_rows = texts, strings, list(schemas), list(scripts), list(rows)

    def text(self, package, path):
        found = self.texts.get(path, FileNotFoundError(path))
        if isinstance(found, Exception):
            raise found
        return found if isinstance(found, Text) else Text(found)

    def resources(self, node):
        return self.strings

    def rows_of(self, node):
        return self.with_rows, [path for path in self.texts if "/Localization/" in path]

    def identities(self):
        return self.schemas

    def scripts(self):
        return self.script_names

    def code(self):
        return [("UsrPkg", path) for path in self.texts if path.endswith(".cs")]


class Kinds:
    def __init__(self, item=Item("object", "Order", "2 columns", "BaseEntity", "EntitySchemaManager", "u1", ())):
        self.item, self.asked = item, []

    def build_item(self, node, files, culture, platform):
        self.asked.append((node, tuple(files), culture, platform))
        return self.item, None

    def object_named(self, name, platform):
        self.asked.append((name, platform))
        return (name.title(), "u9"), None


def built(node, files, kinds=None, names=(), culture="en-US", declared=None):
    return build(files, kinds or Kinds(), node, {path: [1, 1] for path in files.texts}, dict(names), culture, "8.3.2", declared)


# ---------- the names ----------

def test_which_name_means_which_item():
    layer = Identity(OWN, "UsrOrder", "EntitySchemaManager", Reference(BASE.upper(), "UsrOrder"), replacing=True)
    files = Files({"Files/a.cs": "class UsrView { } interface IUsrOne { } struct UsrB { } record UsrA { } class USRB { }",
                   "Files/b.cs": "enum IUsrOne { } record UsrOrder", "Files/gone.cs": PermissionError("closed"),
                   "Files/wide.cs": Text("class UsrRefused { }", refused=WIDE, where="Files/wide.cs")}, schemas=[layer], scripts=["UsrView", "UsrScript"])
    assert declared_types("class UsrB {} interface IUsrA {} struct UsrB {}") == ["iusra", "usrb"]
    names, types = symbols(files)
    assert names == {"usrorder": "UsrOrder", OWN.lower(): "UsrOrder", BASE: "UsrOrder",  # a lookup points at the UId of the base
                     "usrview": "UsrView", "usrscript": "UsrScript", "iusrone": "Files/a.cs", "usra": "Files/a.cs", "usrb": "Files/a.cs"}  # a type takes no name that is there
    assert types == {NodeId("UsrPkg", "Files", "Files/a.cs"): ["iusrone", "usra", "usrb", "usrview"],
                     NodeId("UsrPkg", "Files", "Files/b.cs"): ["iusrone", "usrorder"],
                     NodeId("UsrPkg", "Files", "Files/gone.cs"): [],
                     NodeId("UsrPkg", "Files", "Files/wide.cs"): []}
    files.texts["Files/a.cs"] = "class UsrView { }"  # first file loses duplicate type -> second wins
    assert symbols(files)[0]["iusrone"] == "Files/b.cs"
    files.texts["Files/b.cs"] = "record UsrOrder"  # last file loses it -> gone; object keeps its name
    after_names, _ = symbols(files)
    assert "iusrone" not in after_names and after_names["usrorder"] == "UsrOrder"
    # For packages in `disks`, only files present in their snapshots exist; packages outside `disks` are read as they are.
    scoped_files = Files({"Files/a.cs": "class UsrInSnap {}", "Files/late.cs": "class UsrAfterSnap {}"})
    scoped_names, scoped_types = symbols(scoped_files, {"UsrPkg": {NodeId("UsrPkg", "Files", "Files/a.cs"): {"Files/a.cs": [1, 1]}}})
    assert "usrinsnap" in scoped_names and "usraftersnap" not in scoped_names and NodeId("UsrPkg", "Files", "Files/late.cs") not in scoped_types
    outside_names, _ = symbols(scoped_files, {"UsrOther": {}})
    assert "usrinsnap" in outside_names and "usraftersnap" in outside_names


def test_the_entry_of_a_plain_csharp_file_lists_its_types():
    files = Files({"Files/x.cs": "public class UsrZ {} internal interface IUsrA {}"})
    assert built(CODE, files, Kinds(Item("csharp")), declared=["iusra", "usrz"])["types"] == ["iusra", "usrz"]
    assert built(CODE, files, Kinds(Item("csharp")))["types"] == []  # stores the handed-in types, not a fresh reading of the text
    assert "types" not in built(ORDER, Files({"Schemas/UsrOrder/x.cs": "public class UsrOrder {}"}), declared=["usrorder"])


def test_what_a_text_mentions():
    names = {"usrorder": "UsrOrder", "usrstatus": "UsrStatus", OWN.lower(): "UsrFar"}
    assert mentioned([f"x = USRORDER.UsrStatus; '{OWN}' UsrOrder UsrOrder", "UsrOrder UsrOrders"], names, "UsrStatus") == ["UsrFar", "UsrOrder"] and mentioned([], names, "") == []
    assert mentioned(["UsrOrder"], {"usrorder": "usrorder"}, "UsrOrder") == []  # a script spells the name of the object otherwise: still its own


# ---------- a schema ----------

def test_the_entry_of_a_schema():
    files = Files({"Schemas/UsrOrder/metadata.json": "UsrStatus", "Schemas/UsrOrder/note.txt": "UsrNote", "Resources/UsrOrder.Entity/resource.en-US.xml": '<Item Name="A" Value="UsrNote" /><Item Name="B" Value="" />',
                   "Resources/UsrOrder.Entity/resource.uk-UA.xml": '<Item Name="A" X="1" Value="a" />'},
                  [(culture, f"Resources/UsrOrder.Entity/resource.{culture}.xml") for culture in ("en-US", "uk-UA")])
    kinds = Kinds(Item("object", "Order", "2 columns", "BaseEntity", "EntitySchemaManager", "u1", (SchemaEdge("object", "UsrStatus", "u2", "lookup"),), {"columns": {"UsrA": "A"}}))
    entry = built(ORDER, files, kinds, {"usrstatus": "UsrStatus", "usrnote": "UsrNote"})
    assert entry == {"kind": "object", "caption": "Order", "summary": "2 columns", "parent": "BaseEntity", "files": {path: [1, 1] for path in files.texts}, "refs": ["UsrStatus"],
                     "deps": [{"kind": "object", "name": "UsrStatus", "via": "lookup", "ref": "uid", "uid": "u2"}], "columns": {"UsrA": "A"}, "manager": "EntitySchemaManager", "uid": "u1",
                     "resources": {"cultures": ["en-US", "uk-UA"], "keys": 2, "missing": {"uk-UA": 1}}}
    assert kinds.asked == [(ORDER, tuple(files.texts), "en-US", "8.3.2")]
    again = matched_again(files, ORDER, entry, {"usrstatus": "UsrNew"})
    assert again == entry | {"refs": ["UsrNew"]} and list(again) == list(entry) and entry["refs"] == ["UsrStatus"]  # the old entry stays as it was


def test_an_empty_resource_folder_is_not_none():
    texts = {"Schemas/UsrOrder/metadata.json": ""}
    assert built(ORDER, Files(texts, []))["resources"] == {"cultures": [], "keys": 0, "missing": {}} and "resources" not in built(ORDER, Files(texts))


def test_a_file_in_the_windows_code_page_is_said_wherever_it_is():
    for path in ("Schemas/UsrOrder/x.js", "Resources/UsrOrder.Entity/resource.en-US.xml"):
        files = Files({path: Text("", cp1251=True)}, [("en-US", "Resources/UsrOrder.Entity/resource.en-US.xml")] if path.endswith("xml") else None)
        assert built(ORDER, files)["summary"] == "2 columns (cp1251)", path
        assert built(ORDER, files, Kinds(Item(summary="x", error="broken")))["summary"] == "x", path


def test_a_refused_file_is_the_error_of_its_item():
    strings = "Resources/UsrOrder.Entity/resource.en-US.xml"
    files = Files({"Schemas/UsrOrder/x.js": "", strings: Text(refused=WIDE, where=strings)}, [("en-US", strings)])
    assert built(ORDER, files)["error"] == f"{strings}: {WIDE}" == built(ORDER, files, Kinds(Item(error="ValueError: y")))["error"]  # also when a reader stopped before
    said = f"x: {WIDE} as the reader says it"
    assert built(ORDER, files, Kinds(Item(error=said)))["error"] == said  # it stopped at the same bytes


def test_a_schema_without_a_manager_and_a_closed_resource():
    files = Files({"Schemas/UsrOrder/descriptor.json": "{}"})
    entry = built(ORDER, files, Kinds(Item("object")))
    assert entry["kind"] == "?" and re.fullmatch(r"ValueError: descriptor\.json: missing ManagerName \(raised at build\.py:\d+\)", entry["error"]) and "uid" not in entry, entry
    assert "error" not in built(CODE, Files({"Files/x.cs": ""}), Kinds(Item("csharp")))  # what has no descriptor needs none
    strings = "Resources/UsrOrder.Entity/resource.en-US.xml"
    entry = built(ORDER, Files({strings: PermissionError("closed")}, [("en-US", strings)]))
    assert re.fullmatch(r"PermissionError: closed \(raised at test_index_build\.py:\d+\)", entry["error"]) and "resources" not in entry, entry  # the line that raised, not the one that caught


# ---------- a binding ----------

def binding(columns, *rows, translated=(), **more):
    texts = {"Data/UsrRows/descriptor.json": json.dumps({"Descriptor": {"Schema": {"Name": "usrStatus"}, "Columns": columns}}), "Data/UsrRows/data.json": json.dumps({"PackageData": list(rows)}), **more}
    texts |= {f"Data/UsrRows/Localization/data.{culture}.json": json.dumps({"PackageData": found}) for culture, found in translated}
    return Files(texts, rows=["Data/UsrRows/data.json"])


def row(**values):
    return {"Row": [{"ColumnName": name, "Value": value} for name, value in values.items()]}


def test_the_entry_of_a_binding():
    columns = [{"ColumnName": "Code", "ColumnUId": "A", "IsKey": True}, {"ColumnName": "Name", "ColumnUId": "B"}]
    files = binding(columns, {"Row": [{"SchemaColumnUId": "a", "Value": "new"}]}, row(Code="done", Name="Done"), translated=[("en-US", [row(Code="NEW", Name="New")]), ("uk-UA", [row(Code="new", Name="Novyi")])])
    kinds = Kinds()
    entry = built(ROWS, files, kinds, {"usrstatus": "UsrStatus"}, culture="uk-UA")
    assert entry == {"schema": "usrStatus", "columns": ["Code", "Name"], "rows": 2, "keys": [{"value": "new", "caption": "Novyi"}, {"value": "done", "caption": "Done"}],
                     "files": {path: [1, 1] for path in files.texts}, "refs": ["UsrStatus"], "deps": [{"kind": "object", "name": "Usrstatus", "via": "binds", "ref": "name", "uid": "u9", "detail": ["Code", "Name"]}]}
    assert kinds.asked == [("usrStatus", "8.3.2")] and list(entry) == ["schema", "columns", "rows", "keys", "files", "refs", "deps"]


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
        entry = built(ROWS, Files(good.texts | {path: content}, rows=good.with_rows))
        assert entry["error"].startswith(said) and re.search(r" \(raised at build\.py:\d+\)$", entry["error"]) and entry["refs"] == [] and "rows" not in entry, entry
    for path in ("Data/UsrRows/data.json", "Data/UsrRows/filter.json"):  # one that is read for its rows, and one that is only searched
        entry = built(ROWS, Files(good.texts | {path: Text(refused=WIDE, where=f"{path}:7")}, rows=good.with_rows))
        assert entry["error"] == f"{path}:7: {WIDE}"


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
