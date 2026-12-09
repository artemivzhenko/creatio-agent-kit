"""Checks for the no-real-names hook:  python config/hooks/test_no_real_names.py"""

import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import no_real_names as hook  # noqa: E402

PATS = [re.compile(r"\bAcmeCorp\b"), re.compile(r"\bZzq[A-Z]\w+"), re.compile(r"(?i)\bsite77\b")]
KIT = HERE.parents[1]
INSIDE = KIT / "docs" / "T01.md"  # under the kit, not exempt


def write(path, content, **inp):
    return hook.decide({"tool_name": "Write", "tool_input": {"file_path": str(path), "content": content, **inp}}, PATS)


def test_a_write_with_a_listed_name_is_denied_with_the_matches():
    reason = write(INSIDE, "the client package ZzqOrder on AcmeCorp's Site77")
    assert reason and "AcmeCorp, Site77, ZzqOrder" in reason, reason
    assert write(INSIDE, "UsrOrder on the test site") is None
    assert "AcmeCorp" in write(INSIDE, r'HOST = re.compile(r"\bAcme\Corp\b")')  # a name spelled as a regex counts


def test_an_edit_and_a_multiedit_check_only_the_new_text():
    edit = {"tool_name": "Edit", "tool_input": {"file_path": str(INSIDE), "old_string": "AcmeCorp", "new_string": "the client"}}
    assert hook.decide(edit, PATS) is None
    multi = {"tool_name": "MultiEdit", "tool_input": {"file_path": str(INSIDE), "edits": [{"new_string": "ok"}, {"new_string": "ZzqPage"}]}}
    assert "ZzqPage" in hook.decide(multi, PATS)


def test_the_file_name_counts_and_exempt_paths_and_outside_paths_pass():
    assert "ZzqThing" in write(INSIDE.with_name("ZzqThing.md"), "clean")
    assert write(KIT / "feedback" / "x.md", "AcmeCorp") is None
    assert write(KIT / "notes" / "workspace" / "x.py", "AcmeCorp") is None
    assert write(Path(tempfile.gettempdir()) / "x.md", "AcmeCorp") is None
    assert hook.decide({"tool_name": "Read", "tool_input": {"file_path": str(INSIDE)}}, PATS) is None


def test_the_check_lists_file_and_line_and_the_missing_list_is_none():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "ok.md").write_text("UsrOrder\n", encoding="utf-8")
        (d / "bad.md").write_text("line one\nAcmeCorp here\n", encoding="utf-8")
        (d / "ZzqNote.txt").write_text("clean\n", encoding="utf-8")
        (d / "skip.bin").write_bytes(b"AcmeCorp")
        (d / ".gitignore").write_text("Cases/AcmeCorp-*.act\n", encoding="utf-8")
        found = hook.check([str(d)], PATS)
        assert len(found) == 3, found
        assert any(s.endswith("bad.md:2: AcmeCorp") for s in found), found
        assert any("ZzqNote.txt: file name: ZzqNote" in s for s in found), found
        assert hook.patterns(d / "none.txt") is None
        (d / "names.txt").write_text("# comment\n\\bAcmeCorp\\b\n\n", encoding="utf-8")
        assert [p.pattern for p in hook.patterns(d / "names.txt")] == [r"\bAcmeCorp\b"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
