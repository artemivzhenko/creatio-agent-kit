"""creatio_schemas.compare: the byte comparison of two package folders and the tool runner. Run: python -I tests/test_compare.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from creatio_schemas.compare import byte_compare, tool  # noqa: E402


def write(root: Path, rel: str, data: bytes) -> None:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)


def test_byte_compare():
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "a", Path(tmp) / "b"
        d = b'{\r\n  "ModifiedOnUtc": "/Date(1)/",\r\n  "Name": "X"\r\n}'
        for root in (a, b):
            write(root, "Schemas/X/descriptor.json", d)
            write(root, "Data/D/data.json", b'{"a": [1, 2]}')
        assert byte_compare(a, b, ["X", "Data/D"]) == "same"
        write(b, "Schemas/X/descriptor.json", d.replace(b"(1)", b"(2)"))
        assert byte_compare(a, b, ["X"]) == "differs (X/descriptor.json: dates only)"
        write(b, "Schemas/X/descriptor.json", d.replace(b"\r\n", b"\n"))
        assert byte_compare(a, b, ["X"]) == "differs (X/descriptor.json: line ends only)"
        write(b, "Schemas/X/descriptor.json", b"\xef\xbb\xbf" + d)
        assert byte_compare(a, b, ["X"]) == "differs (X/descriptor.json: BOM only)"
        write(b, "Data/D/data.json", b'{"a":[2,1]}')
        assert byte_compare(a, b, ["Data/D"]) == "differs (D/data.json: list order only)"
        write(b, "Data/D/data.json", b'{"a":[1,2]}')
        assert byte_compare(a, b, ["Data/D"]) == "differs (D/data.json: JSON layout only)"
        (b / "Data/D/data.json").unlink()
        assert "not read back" in byte_compare(a, b, ["Data/D"])
        assert "not built" in byte_compare(a, b, ["Nope"])


def test_tool():
    assert "usage" in tool("describe/describe.py", "--help", check=False).lower()
    try:
        tool("describe/describe.py", "no-such-command")
    except RuntimeError as exc:
        assert "exit" in str(exc)
    else:
        raise AssertionError("Expected a failing tool to raise")


if __name__ == "__main__":
    test_byte_compare()
    test_tool()
    print("ok")
