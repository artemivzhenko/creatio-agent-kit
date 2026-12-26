import tempfile
from datetime import datetime, timezone
from pathlib import Path

from crt_ep.domain.schema.captions import Captions, Culture
from crt_ep.domain.schema.diff import SchemaDiff
from crt_ep.domain.schema.model import Schema, effective, set_caption
from crt_ep.infrastructure.files.package import read_package
from crt_ep.infrastructure.files.schema import read_captions, read_descriptor, read_schema, resource_folders, stored_schema
from crt_ep.infrastructure.files.store import changes, save

TOOLS = Path(__file__).resolve().parents[3] / "creatio-knowledge-base" / "no-code" / "tools"
PROCESSES = TOOLS / "process" / "tests" / "fixtures" / "UsrPkg"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
UID = "5d2a1c3e-0000-4000-8000-000000000001"


def order(metadata) -> Schema:
    return Schema("UsrOrder", {"UId": UID, "Name": "UsrOrder", "ModifiedOnUtc": "", "ManagerName": "EntitySchemaManager", "Caption": "Order"}, metadata,
                  Captions({"en-US": Culture("en-US", {"Caption": "Order", "UsrLogo": "x"}, {"UsrLogo": {"Type": "Image"}})}), {"IsVirtual": "False"})


def test_the_same_model_from_memory_and_from_a_folder():
    for metadata in ({"MetaData": {"Schema": {"UId": UID, "D1": True, "Unknown": [None]}}}, SchemaDiff('= MetaData.Schema.D1 true\n+ MetaData.Schema.D2 {"UId": "c1"}')):
        with tempfile.TemporaryDirectory() as folder:
            made = order(metadata)
            save(stored_schema(folder, made, "Entity"), NOW)
            read, parent = read_schema(folder, "UsrOrder", "Entity").model, {"D1": False, "D2": []}
            assert read == made and effective(read, parent) == effective(made, parent)
            assert (read.uid, read.manager, read.caption, read.replacing) == (UID, "EntitySchemaManager", "Order", False)
            assert read_descriptor(folder, "UsrOrder") == made.descriptor and made.descriptor["ModifiedOnUtc"] == f"/Date({int(NOW.timestamp()) * 1000})/"


def test_a_new_schema_is_never_saved_over_an_old_one():
    with tempfile.TemporaryDirectory() as folder:
        save(stored_schema(folder, order({}), "Entity"), NOW)
        try:
            save(stored_schema(folder, order({}), "Entity"), NOW)
        except FileExistsError as error:
            assert "UsrOrder" in str(error)
        else:
            raise AssertionError("written over")


def test_every_resource_folder_and_its_kind():
    assert resource_folders(PROCESSES) == {"UsrDeleteOldLogs_Process": "Process", "UsrProcess_0d4c445": "Process"} and resource_folders(PROCESSES / "Schemas") == {}
    assert resource_folders(TOOLS / "usertask/tests/fixtures/UsrPkg") == {"UsrRunCase_UserTask": "ProcessUserTask"}
    assert all(read_captions(PROCESSES, name, suffix).cultures for name, suffix in resource_folders(PROCESSES).items())


def test_a_caption_with_a_quote_can_be_replaced():
    with tempfile.TemporaryDirectory() as folder:
        for old in ('Order "A"', "C:\\", "plain"):
            made = order({})
            made.name, made.descriptor["Caption"] = f"Usr{len(old)}", old
            save(stored_schema(folder, made, "Entity"), NOW)
            stored = read_schema(folder, made.name, "Entity")
            before = stored.sources[stored.descriptor].text.split("\r\n")
            set_caption(stored.model, 'Orders "new"')
            save(stored, NOW)
            after = read_schema(folder, made.name, "Entity")
            assert after.model.caption == 'Orders "new"'
            changed = [new for was, new in zip(before, after.sources[after.descriptor].text.split("\r\n"), strict=True) if was != new]
            assert changed == ['    "Caption": "Orders \\"new\\""']  # and nothing else


def test_a_package_from_its_folder():
    stored = read_package(PROCESSES)
    assert stored.model.name == "UsrPkg" and stored.model.uid and changes(stored, NOW) == {}
    stored.model.descriptor["Maintainer"] = "Usr"
    assert list(changes(stored, NOW)) == ["descriptor.json"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
