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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
