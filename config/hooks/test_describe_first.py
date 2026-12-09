"""Checks for the describe-first hook:  python config/hooks/test_describe_first.py"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import describe_first as hook  # noqa: E402

PAGES = hook.TOOLS / "pages" / "tests" / "fixtures" / "UsrPkg"


def read(path, **extra):
    return hook.decide({"tool_name": "Read", "tool_input": {"file_path": str(path), **extra}, "cwd": ""})


def grep(path, pattern="UsrAmount", **extra):
    return hook.decide({"tool_name": "Grep", "tool_input": {"pattern": pattern, "path": str(path), **extra}, "cwd": ""})


def test_schema_files_are_denied_with_the_topics_of_their_kind():
    os.environ.pop("DESCRIBE_FIRST", None)
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "packages" / "UsrPkg"
        shutil.copytree(PAGES, pkg)
        (pkg / "Files" / "cs").mkdir(parents=True)
        (pkg / "Files" / "cs" / "UsrBig.cs").write_text("// x\n" * 20000, encoding="utf-8")
        (pkg / "Files" / "cs" / "UsrSmall.cs").write_text("class UsrSmall {}\n", encoding="utf-8")
        p = pkg.as_posix()

        hint = read(pkg / "Schemas" / "UsrOrder" / "metadata.json")
        assert hint.startswith(f'describe first: UsrPkg/UsrOrder (object) - use describe_item("{p}", "UsrOrder", "<topic>"); topics: '), hint
        assert "columns" in hint and "files" in hint and hint.endswith(hook.INBOX)
        page = read(pkg / "Schemas" / "UsrOrder_FormPage" / "UsrOrder_FormPage.js")
        assert "(page)" in page and "handlers" in page and f'find_text("{p}", "<regex>")' in page
        assert "(csharp)" in read(pkg / "Files" / "cs" / "UsrBig.cs")

        assert read(pkg / "Schemas" / "UsrOrder" / "descriptor.json") is None  # a small descriptor
        assert read(pkg / "Files" / "cs" / "UsrSmall.cs") is None  # a .cs under 50 KB
        assert read(next((pkg / "Resources").rglob("resource.en-US.xml"))) is None  # resources
        assert read(pkg / "descriptor.json") is None and read(Path(tmp) / "README.md") is None
        assert read(pkg / "Schemas" / "UsrOrder" / "metadata.json", offset=40, limit=60) is None  # a window
        assert read(pkg / "Schemas" / "UsrOrder" / "metadata.json", limit=5000) is not None

        g = grep(pkg / "Schemas" / "UsrOrder_FormPage", "usr\\.Approve")
        assert g.startswith(f'describe first: grep the index, not the raw files - find_text("{p}", "usr\\\\.Approve")'), g
        assert f'describe_item("{p}", "UsrOrder_FormPage", "find usr\\.Approve")' in g and g.endswith(hook.INBOX)
        assert "describe_item" not in grep(pkg / "Schemas" / "UsrOrder")  # an object has no find topic
        assert grep(pkg) is not None and grep(pkg.parent) is not None  # a package, the packages folder
        assert grep(pkg, glob="*.md") is None and grep(Path(tmp)) is None  # narrowed by a glob; outside packages/

        os.environ["DESCRIBE_FIRST"] = "off"
        try:
            assert read(pkg / "Schemas" / "UsrOrder" / "metadata.json") is None
        finally:
            os.environ.pop("DESCRIBE_FIRST")

        # the script itself: JSON in, a deny decision out; garbage in, nothing out (allowed)
        run = subprocess.run([sys.executable, str(HERE / "describe_first.py")], capture_output=True, text=True,
                             input=json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(pkg / "Data")}}))
        assert run.returncode == 0 and run.stdout == ""
        run = subprocess.run([sys.executable, str(HERE / "describe_first.py")], capture_output=True, text=True,
                             input=json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(pkg / "Schemas" / "UsrOrder" / "metadata.json")}}))
        out = json.loads(run.stdout)["hookSpecificOutput"]
        assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "deny" and "(object)" in out["permissionDecisionReason"]
        run = subprocess.run([sys.executable, str(HERE / "describe_first.py")], capture_output=True, text=True, input="not json")
        assert run.returncode == 0 and run.stdout == ""


def test_the_store_is_never_read_raw():
    os.environ.pop("DESCRIBE_FIRST", None)
    store = Path("C:/ws/.creatio-index/index.sqlite")
    assert read(store) == hook.INDEX_HINT and read(store, limit=10) == hook.INDEX_HINT  # a window does not help a database
    assert grep(store.parent) == hook.INDEX_HINT and "stats=True" in hook.INDEX_HINT
    assert read(Path("C:/ws/docs/creatio-index.md")) is None  # only the folder itself


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
