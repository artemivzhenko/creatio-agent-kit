"""observed_coverage.py on packages the kit's own generators wrote. Run: python measure/tests/test_observed_coverage.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from creatio_schemas.compare import tool  # noqa: E402
import observed_coverage as oc  # noqa: E402


def build(root: Path) -> Path:
    """packages/UsrPkg with an object and its Freedom form page, written by objects.py and pages.py; returns the packages folder."""
    pkg = root / "packages" / "UsrPkg"
    pkg.mkdir(parents=True)
    descriptor = {"Descriptor": {"UId": "5d2a1c3e-0000-4000-8000-000000000001", "Name": "UsrPkg", "PackageVersion": "7.8.0",
                                 "ModifiedOnUtc": "/Date(1796025242000)/", "Maintainer": "Customer", "DependsOn": []}}
    (pkg / "descriptor.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(descriptor, indent=2).replace("\n", "\r\n").encode("utf-8"))
    tool("objects/objects.py", "new", pkg, "UsrOrder", "--caption", "Order")
    tool("objects/objects.py", "column", pkg, "UsrOrder", "add", "UsrNumber", "--type", "Integer", "--caption", "Number")
    tool("objects/objects.py", "column", pkg, "UsrOrder", "add", "UsrContact", "--type", "Lookup", "--ref", "Contact", "--caption", "Contact")
    tool("pages/pages.py", "new", pkg, "UsrOrder_FormPage", "--entity", "UsrOrder")
    return root / "packages"


def test_generated_package_matches():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        out = oc.measure(build(Path(tmp)), ["UsrOrder"])
        assert "object         UsrPkg/UsrOrder " in out and "page-freedom   UsrPkg/UsrOrder_FormPage " in out, out
        assert out.count(" match\n") == 2, out
        assert out.endswith("files matched byte for byte: 10 of 10 (100.0 %)"), out


def test_hand_edited_file_differs_once():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        packages = build(Path(tmp))
        res = packages / "UsrPkg" / "Resources" / "UsrOrder.Entity" / "resource.en-US.xml"
        res.write_bytes(res.read_bytes().replace(b"Number", b"Order number"))
        out = oc.measure(packages, ["UsrOrder"])
        lines = [ln for ln in out.splitlines() if "differs (" in ln]
        assert len(lines) == 1 and lines[0].startswith("object         UsrPkg/UsrOrder "), out
        assert "differs (1 files, first diff at Resources/UsrOrder.Entity/resource.en-US.xml: content from line" in lines[0], out
        assert "UsrPkg/Resources/UsrOrder.Entity/resource.en-US.xml" in out.split("top differing files")[1], out
        assert out.endswith("files matched byte for byte: 9 of 10 (90.0 %)"), out


def test_unreadable_and_refused_are_rows_not_crashes():
    read, writers = oc.read, dict(oc.WRITERS)

    def unreadable(pkg, kind, name):
        if kind == "page":
            raise ValueError("broken")
        return read(pkg, kind, name)

    def refuses(src, pkg):
        raise ValueError(f"no such parent in {pkg}")

    try:
        oc.read, oc.WRITERS["object"] = unreadable, refuses
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out = oc.measure(build(Path(tmp)), ["UsrOrder"])
    finally:
        oc.read, oc.WRITERS = read, writers
    assert "page-freedom   UsrPkg/UsrOrder_FormPage                         no generator for page-freedom" in out, out
    assert "differs (5 files, first diff at " in out and "not regenerated: ValueError: no such parent in <scratch>" in out and "coverage-" not in out, out
    assert out.endswith("files matched byte for byte: 0 of 10 (0.0 %)"), out


def test_unknown_object_is_named():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            oc.measure(build(Path(tmp)), ["UsrMissing"])
        except KeyError as exc:
            assert "UsrMissing" in str(exc)
        else:
            raise AssertionError("an unknown object must stop the measurement")


def test_identity_follows_the_line_not_the_count():
    """A line only the original has (a display column UId) must not shift the UIds of the lines after it."""
    a, b, c = "5d2a1c3e-0000-4000-8000-00000000000a", "5d2a1c3e-0000-4000-8000-00000000000b", "5d2a1c3e-0000-4000-8000-00000000000c"
    x, y = "5d2a1c3e-0000-4000-8000-000000000001", "5d2a1c3e-0000-4000-8000-000000000002"
    orig = {"m": f'+ D4 "{a}"\n"UId": "{b}", "A2": "UsrName"\n"UId": "{c}", "A2": "UsrCode"\n'.encode()}
    new = {"m": f'"UId": "{x}", "A2": "UsrName"\n"UId": "{y}", "A2": "UsrCode"\n'.encode()}
    assert oc.carry_identity(orig, new)["m"] == f'"UId": "{b}", "A2": "UsrName"\n"UId": "{c}", "A2": "UsrCode"\n'.encode()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
