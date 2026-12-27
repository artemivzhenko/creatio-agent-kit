"""The scan of the descriptors and its cache."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from crt_ep.infrastructure.files import files, workspace
from crt_ep.infrastructure.files.workspace import Workspace


def uid(number):
    return f"5d2a1c3e-0000-4000-8000-{number:012}"


def schema(package, name, number, parent=None, replacing=False, manager="EntitySchemaManager"):
    folder = package / "Schemas" / name
    folder.mkdir(parents=True, exist_ok=True)
    says = {"UId": uid(number), "Name": name, "ManagerName": manager, "ExtendParent": replacing}
    if parent:
        says["Parent"] = {"UId": uid(parent[0]), "Name": parent[1]}
    (folder / "descriptor.json").write_text(json.dumps({"Descriptor": says}), encoding="utf-8")


def scans(call):
    """(result, how many descriptors the call read)."""
    with patch.object(workspace, "read_text", side_effect=files.read_text) as read:
        return call(), read.call_count


def test_a_scan_is_used_again_until_a_folder_changes_or_it_is_dropped():
    with tempfile.TemporaryDirectory() as temp:
        package = Path(temp) / "UsrPkg"
        schema(package, "UsrOrder", 1)
        first, read = scans(lambda: Workspace(package))
        assert read == 1 and [s["name"] for s in first.schemas] == ["UsrOrder"]
        again, read = scans(lambda: Workspace(package))
        assert read == 0 and again.schemas == first.schemas and again.schemas is not first.schemas
        schema(package, "UsrShipment", 2)
        os.utime(package / "Schemas", ns=(7, 7))  # the clock of the folder may stand still between two writes
        assert len(Workspace(package).schemas) == 2
        descriptor = package / "Schemas/UsrOrder/descriptor.json"
        descriptor.write_text(descriptor.read_text().replace(uid(1), uid(3)))  # no folder time moves
        assert uid(1) in [s["uid"] for s in Workspace(package).schemas]
        Workspace.forget(Path(temp))
        assert [s["uid"] for s in Workspace(package).schemas] == [uid(3), uid(2)]
        Workspace.forget(Path(temp))


def test_two_copies_with_the_same_times_are_told_apart():
    """A copied packages folder keeps every folder time (fixed 2026-12-25): each answers from its own files, in any order."""
    with tempfile.TemporaryDirectory() as temp:
        first, second = Path(temp) / "a/packages", Path(temp) / "b/packages"
        schema(first / "UsrPkg", "UsrOrder", 1)
        shutil.copytree(first, second)
        for folder in [first, *(path for path in first.rglob("*") if path.is_dir())]:
            os.utime(second / folder.relative_to(first), ns=(folder.stat().st_atime_ns, folder.stat().st_mtime_ns))
        assert workspace._fingerprint(first) == workspace._fingerprint(second)
        for root in (first, second, first):
            assert all(s["dir"].is_relative_to(root) for s in Workspace(root / "UsrPkg").schemas), root
        assert scans(lambda: Workspace(first / ".." / "packages" / "UsrPkg"))[1] == 0  # one folder, two spellings
        Workspace.forget(first)
        Workspace.forget(second)


def test_descendants_by_uid_and_by_name():
    with tempfile.TemporaryDirectory() as temp:
        package = Path(temp) / "UsrPkg"
        schema(package, "UsrBase", 1)
        schema(package, "UsrChild", 2, (1, "UsrOldName"))  # the parent was renamed
        schema(package, "UsrGrandchild", 3, (2, "UsrChild"))
        schema(package, "UsrOrphan", 4, (9, "UsrGone"))
        schema(package, "UsrPage", 5, (1, "UsrBase"), manager="ClientUnitSchemaManager")
        schema(Path(temp) / "UsrNext", "UsrBase", 6, (1, "UsrBase"), replacing=True)
        found = Workspace(package)
        assert found.with_descendants(frozenset({"usrbase"})) == {"usrbase", "usrchild", "usrgrandchild"}
        assert found.with_descendants(frozenset({"usrgone"})) == {"usrgone", "usrorphan"}
        assert found.with_descendants(frozenset()) == frozenset()
        assert [(s["uid"], s["base"]) for s in found.schemas if s["name"] == "UsrBase"] == [(uid(6), uid(1)), (uid(1), uid(1))]


def test_a_descriptor_that_cannot_be_read_is_left_out():
    with tempfile.TemporaryDirectory() as temp:
        package = Path(temp) / "UsrPkg"
        for number, raw in enumerate((b"{", b"\x98", "{}".encode("utf-16"), b"{}")):
            schema(package, f"Usr{number}", number)
            (package / f"Schemas/Usr{number}/descriptor.json").write_bytes(raw)
        schema(package, "UsrGood", 9)
        assert [s["name"] for s in Workspace(package).schemas] == ["UsrGood"]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
