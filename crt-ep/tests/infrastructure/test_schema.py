import tempfile
from pathlib import Path

from crt_ep.infrastructure.files.csharp import CSharpSource
from crt_ep.infrastructure.files.resources import Resources, package_resources
from crt_ep.infrastructure.files.schema import Descriptor, PackageItem

TOOLS = Path(__file__).resolve().parents[3] / "creatio-knowledge-base" / "no-code" / "tools"
PROCESSES = TOOLS / "process" / "tests" / "fixtures" / "UsrPkg"
USER_TASK = TOOLS / "usertask" / "tests" / "fixtures" / "UsrPkg" / "Resources" / "UsrRunCase_UserTask.ProcessUserTask"


def read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def test_package_resources_finds_every_folder_and_kind():
    found = package_resources(PROCESSES)
    assert sorted(found) == ["UsrDeleteOldLogs_Process", "UsrProcess_0d4c445"] and {r.kind for r in found.values()} == {"Process"}
    assert package_resources(PROCESSES / "Schemas") == {} and Resources(USER_TASK).kind == "ProcessUserTask"
    for res in found.values():  # the class renders what it read
        for path, (text, _) in res.files().items():
            assert read(path) == "﻿" + text, path


def test_descriptor_touch_keeps_the_date_form_the_file_has():
    for old in (r'\/Date(1)\/', "/Date(1)/"):
        d = Descriptor(Path("x"), '{"Descriptor": {"ModifiedOnUtc": "' + old + '"}}')
        d.touch()
        new = d.text.split('"ModifiedOnUtc": "')[1].split('"')[0]
        assert new != old and new.startswith(r"\/" if old.startswith("\\") else "/") and new.endswith(r")\/" if old.startswith("\\") else ")/"), (old, new)

def test_workspace_is_supplied_by_the_caller():
    workspace = object()
    assert PackageItem(Path("UsrPkg"), "UsrOrder", workspace=workspace).workspace is workspace


def test_csharp_by_signatures():
    package = TOOLS / "describe/tests/fixtures/UsrPkg"
    text = CSharpSource(package, package / "Schemas/UsrOrderService/UsrOrderService.cs").describe()
    assert "[ServiceContract] [AspNetCompatibilityRequirements] public class UsrOrderService : BaseService  - web service, 3 members" in text
    assert "[OperationContract] [WebInvoke] public OrderLabelResponse GetLabel(string orderId)  (42)" in text
    assert "operations: ESQ read, Update (raw SQL)" in text
    label = CSharpSource(package, package / "Files/cs/UsrOrderLabel.cs").describe()
    assert "public static class UsrOrderLabel  - static helper, 6 members, lines 22-46" in label
    assert "    private class Cache  - class, 2 members" in label and "values: Short, Padded" in label
    assert "method      public static bool IsLabel(string text)  (34)" in label


def test_missing_workspace_names_the_item():
    item = PackageItem(Path("UsrPkg"), "UsrOrder")
    try:
        item.workspace
    except RuntimeError as error:
        assert str(error) == "UsrOrder: no workspace was handed in"
    else:
        raise AssertionError("missing workspace")
    item._workspace = object()
    assert item.workspace is item._workspace


def test_legacy_broken_and_tuple_sources():
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "UsrPkg"
        cs = pkg / "Files" / "cs"
        cs.mkdir(parents=True)
        (cs / "UsrLegacy.cs").write_bytes("namespace Terrasoft.Configuration\r\n{\r\n\t// Комментарий в кодировке Windows\r\n"
                                          "\tpublic class UsrLegacy\r\n\t{\r\n\t\tpublic string Hello() {\r\n\t\t\treturn \"Привет\";\r\n\t\t}\r\n\t}\r\n}\r\n".encode("cp1251"))
        (cs / "UsrBroken.cs").write_bytes(b"public class UsrBroken { \x98\xff }")  # 0x98 is undefined in cp1251 too
        (cs / "UsrTuple.cs").write_text("public class UsrTuple\r\n{\r\n\tprivate (string url, Guid id) GetPair() {\r\n\t\treturn (\"\", Guid.Empty);\r\n\t}\r\n"
                                        "\tpublic UsrTuple(int a) : base(a) {\r\n\t}\r\n}\r\npublic enum UsrState { New, Done = 2 }\r\n", encoding="utf-8")

        legacy = CSharpSource(pkg, cs / "UsrLegacy.cs")
        assert legacy.error is None and "Привет" in legacy.text and [m["name"] for m in legacy.members()] == ["Hello"]
        broken = CSharpSource(pkg, cs / "UsrBroken.cs")
        assert broken.summary().startswith("unreadable: UnicodeDecodeError") and broken.types == []
        tup = CSharpSource(pkg, cs / "UsrTuple.cs")  # the IndexError of a tuple return type, the KeyError of an enum value's source
        assert [(m["kind"], m["name"]) for m in tup.members("UsrTuple")] == [("method", "GetPair"), ("constructor", "UsrTuple")]
        assert tup.member("Done") == "Done = 2" and tup.member("New") == "New"


def resources_of(folder: str, items: str) -> Resources:
    Path(folder, "resource.en-US.xml").write_text(f'<Resources Culture="en-US"><Group Type="String"><Items>{items}</Items></Group></Resources>', encoding="utf-8")
    return Resources(Path(folder))


def test_a_removed_image_leaves_no_attributes():
    with tempfile.TemporaryDirectory() as folder:
        res = resources_of(folder, '<Item Name="UsrLogo" Type="Image" Value="x" />')
        assert ' Type="Image"' in res.render("en-US") and res.remove(lambda key: key == "UsrLogo") == 1
        res.set("UsrLogo", "text")  # the same key again, now a plain string
        assert '<Item Name="UsrLogo" Value="text" />' in res.render("en-US")


def test_remove_prefix_stops_at_the_dot():
    with tempfile.TemporaryDirectory() as folder:
        res = resources_of(folder, "".join(f'<Item Name="{key}" Value="x" />' for key in ("Caption", "Caption.Hint", "CaptionX")))
        assert res.remove_prefix("Caption") == 2 and list(res.cultures["en-US"]) == ["CaptionX"]


def test_rename_prefix_stops_at_the_dot_and_keeps_attributes():
    with tempfile.TemporaryDirectory() as folder:
        res = resources_of(folder, '<Item Name="UsrA" Value="1" /><Item Name="UsrA.Logo" Type="Image" Value="2" /><Item Name="UsrAX" Value="3" />')
        assert res.rename_prefix("UsrA", "UsrB") == 2
        assert res.cultures["en-US"] == {"UsrAX": "3", "UsrB": "1", "UsrB.Logo": "2"} and res.attrs["en-US"] == {"UsrB.Logo": ' Type="Image"'}


def test_descriptor_caption_changes_only_the_caption():
    before = '{\r\n  "Descriptor": {\r\n    "Name": "UsrOrder",\r\n    "Caption": "Order",\r\n    "ModifiedOnUtc": "\\/Date(1)\\/"\r\n  }\r\n}'
    descriptor = Descriptor(Path("x"), before)
    descriptor.set_caption('Orders "new"')
    assert descriptor.data["Caption"] == 'Orders "new"' and descriptor.text == before.replace('"Order"', '"Orders \\"new\\""')


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
