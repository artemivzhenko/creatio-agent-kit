"""switch_tools on a temp copy of the skills folder: both directions, the round trip, --check."""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import switch_tools as st  # noqa: E402


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): p.read_bytes() for p in st.skill_files(root)}


def test_the_text_forms():
    flat = "Call `get_recipe(id)`, then get_recipe() or `kb_overview`; `run_tests` stays. not_get_recipe( and x.get_recipe( stay."
    fam = st.to_families(flat)
    assert fam == 'Call `recipe("get", id)`, then recipe("get",) or `recipe("overview")`; `run_tests` stays. not_get_recipe( and x.get_recipe( stay.', fam
    assert st.to_flat(fam) == flat
    assert st.to_families("`describe_item(`, `find_text`, who_sets(path)") == '`describe("item", `, `find("text")`, uses("sets", path)'
    assert st.to_flat('find("nope", x) `find("nope")` `find("text")`') == 'find("nope", x) `find("nope")` `find_text`'


def test_the_real_skills_round_trip_on_a_copy_and_check_reports_the_list():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "skill"
        shutil.copytree(st.SKILLS, root)
        before = snapshot(root)
        start = st.which(root)  # the repository names the families list since S52-T09; the test holds from either state
        other = "flat" if start == "families" else "families"
        assert start in ("flat", "families"), start
        assert st.switch(other, root) > 0 and st.which(root) == other
        assert snapshot(root) != before and not (set(st.TO_FAMILY) & {"run_tests"})
        assert st.switch(start, root) > 0 and snapshot(root) == before and st.which(root) == start
        assert st.switch(start, root) == 0
        (root / "creatio-kb" / "SKILL.md").write_text("`get_recipe(x)` and `recipe(\"get\", x)`\n", encoding="utf-8")
        assert st.which(root) == "mixed"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
