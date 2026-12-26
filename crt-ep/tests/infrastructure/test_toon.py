import tempfile
from pathlib import Path

from crt_ep.infrastructure.files.files import UnreadableFile
from crt_ep.infrastructure.files.toon import read_file


def test_a_toon_file():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.toon"
        path.write_text("\ufeffUsrOrder,Order\nUsrA,A\n", encoding="utf-8")
        assert read_file(path) == [[["UsrOrder", "Order"], ["UsrA", "A"]]]
        for broken in (b"  UsrOrder\n", b"\xff\xfe\x98"):
            path.write_bytes(broken)
            try:
                read_file(path)
            except UnreadableFile as error:
                assert "a.toon" in str(error)
            else:
                raise AssertionError("read a broken file")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
