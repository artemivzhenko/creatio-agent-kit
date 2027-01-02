"""The page of a plan and its sections: every word has its text, the first line says what holds, and what was asked for is there."""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "application"))

import merge_workspace as M  # noqa: E402
import test_merge_plan as made_up  # noqa: E402

from crt_ep.application.index.coordinator import Refreshed, State  # noqa: E402
from crt_ep.application.merge import plan as P  # noqa: E402
from crt_ep.domain.package.levels import WORDS, Part  # noqa: E402
from crt_ep.domain.package.regroup import Need  # noqa: E402
from crt_ep.domain.schema.identity import NodeId, Reference  # noqa: E402
from crt_ep.interfaces import merge  # noqa: E402
from crt_ep.interfaces.text import default_call  # noqa: E402
from crt_ep.interfaces.text.merge import EXAMPLE, SECTIONS, TEXTS, WIDTH, Known, overview, section  # noqa: E402
from crt_ep.shared.errors import QueryError  # noqa: E402

ONE, TWO = (Part(NodeId(package, "Schemas", "UsrThing"), "UsrPages", "", ()) for package in ("UsrOldA", "UsrOldB"))
NEED = Need(ONE, TWO, "parent", True)
# What a finding is about, where it is not two parts: as the plan gives it.
ABOUT = {P.UPWARD: ("UsrCode", "UsrPages"), P.LEVEL_1_NEEDS: ("UsrModel", "UsrPages"), P.CIRCLE: ("UsrCode", "UsrPages"), P.ONE_PATH: (ONE.node, TWO.node), P.ORDER_CHANGES: (ONE, TWO, "turned round"), P.GONE_ONE: ("UsrOldA", "UsrOldB"),
         P.SEES_MORE: ("UsrModel", ONE), P.SEES_LESS: ("UsrModel", ONE), P.NOT_EMPTIED: ("UsrOldA", ONE.node), P.PROJECT_NAMES: (ONE.node, "Some.Library"), P.SEVERAL_PROJECTS: ("UsrCode", "UsrOldA", "UsrOldB"),
         P.MAYBE_UPWARD: (), "without-a-site": (), "outside-needs-none-of-ours": (Reference("u-far", "CrtFar"),), P.NOT_HERE: ("UsrFar", ONE.node), P.MISSING_TODAY: (), P.WITHHELD: ("UsrOldA",), P.NO_GRAPH: ("UsrOldA", "UsrOldB"),
         "installed-together": ("UsrModel", "UsrPages")}


def small(*findings: P.Finding, steps=()) -> P.Plan:
    made = made_up.by_hand([made_up.fact("UsrPages", "UsrPage")], lines={"said": []})
    return replace(made, findings=findings, steps=tuple(steps), parts={**made.parts, ONE.node: (ONE,), TWO.node: (TWO,)})


def told(what: str, number: int, weight: str) -> list[P.Finding]:
    return [P.Finding(what, weight, ABOUT.get(what, (ONE, TWO)), (NEED,) if what in (P.UPWARD, P.LEVEL_1_NEEDS, P.MAYBE_UPWARD, P.MISSING_TODAY) else ())] * number


def refused(wanted: type[Exception], *given, **more) -> str:
    try:
        merge.show_plan(*given, **more)
    except wanted as error:
        return str(error)
    raise AssertionError("no error")


def made(folder: str, planted=M.PLANTED) -> tuple[Path, M.Answers]:
    root = Path(folder) / "ws"
    said = M.write(root, planted=planted)
    (root / "architecture.json").write_text(json.dumps(said.config), encoding="utf-8")
    return root, said


def test_every_word_has_its_text():
    """And no text is of a word nobody says. Each one is on the page with its section, alone and as one of four, and the section it names has it."""
    assert set(TEXTS) == set(P.FINDINGS) and {text.section for text in TEXTS.values()} <= set(SECTIONS)
    for what in P.FINDINGS:
        for weight in (P.DECIDE,) if what in WORDS else P.WEIGHTS if what in (P.SEES_LESS, P.SEES_MORE) else (P.STOPS, P.WAITS) if what == P.ONE_PATH else (P.STOPS, P.KNOW):
            for number in (1, 4):
                made = small(*told(what, number, weight))
                page = overview(made, None, Known(), default_call)
                shown = [line for line in page[2:] if line.startswith("  ") and "items: " not in line]
                assert any(line.endswith(f"> {TEXTS[what].section}") or line.endswith("not answered") for line in shown) and max(map(len, page[:-1])) <= WIDTH + 15, (what, weight, page)
                whole = section(made, None, Known(), TEXTS[what].section, "", 0, 0, default_call)
                assert "  nothing" not in whole, (what, weight, whole)
                assert not any(sign in line for line in page + [line for line in whole if '": ' not in line] for sign in ("{", "}", "None", "NodeId(", "Part(", "Reference(")) or what in WORDS, (what, page, whole)


def test_why_an_item_cannot_be_read():
    """As the index says it: nobody reads a shorter reason out of the text of an error."""
    lost = P.Finding(P.UNREADABLE, P.STOPS, (ONE.node,))
    for why in ("JSONDecodeError: Expecting value: line 1", "a.js: PermissionError: no"):
        known = Known(why={ONE.node: why})
        assert f"UsrThing, {why} " in overview(small(lost), None, known, default_call)[3] and f"UsrThing, {why}" in section(small(lost), None, known, "gaps", "", 0, 0, default_call)[3]


def test_the_words_of_a_line_fit_what_it_counts():
    """Three pairs of copies of one schema are one schema; a kind is called by its name; a zero is not said."""
    three = [P.Finding(P.ORDER_CHANGES, P.STOPS, (ONE, TWO, "turned round"))] * 3
    assert "  for 1 schema the order of its copies would change: UsrThing " in "".join(overview(small(*three), None, Known(), default_call))
    known = Known({ONE.node: "user-task"})
    page = " ".join(" ".join(overview(small(P.Finding(P.CANNOT_FOLD, P.STOPS, (ONE, TWO))), None, known, default_call)).split())
    assert "UsrThing is a user task with several copies: a user task is never put together by a tool; keep > folds one copy, or keep them in different packages" in page and "0 only move" not in page, page


def test_many_questions_of_one_word_are_three_and_a_number():
    asked = [P.Finding(P.SEES_MORE, P.DECIDE, (f"UsrKept{n}", ONE)) for n in range(5)]
    page = overview(small(*asked), None, Known(), default_call)
    assert sum("May UsrKept" in line for line in page) == 3 and "  and 2 more of these" in page
    lines = section(small(*asked), None, Known(), "lines", "", 0, 0, default_call)
    assert sum("May UsrKept" in line for line in lines) == 3 and "    and 2 more of these" in lines and sum('"gains-allowed"' in line for line in lines) == 1


def test_the_first_line_says_what_holds():
    upward, asks, twice, far = (told(*one)[0] for one in ((P.UPWARD, 1, P.STOPS), ("without-a-site", 1, P.DECIDE), (P.ONE_PATH, 1, P.WAITS), (P.NOT_HERE, 1, P.KNOW)))
    said = {"It cannot be carried out yet.": (upward, asks, twice, far), "It waits for your answers.": (asks, twice, far), "Nothing stands against it but what waits.": (twice, far), "Nothing stands against it.": (far,)}
    goes = P.Move(ONE.node, "UsrPages")
    assert "1 package into 1. Nothing would happen. Nothing was written." in overview(small(far), None, Known(), default_call)[0]
    assert "It cannot be carried out yet." in overview(small(upward, far), None, Known(), default_call)[0]  # a stop is one without a step as well
    for words, findings in said.items():
        assert words in overview(small(*findings, steps=[goes]), None, Known(), default_call)[0], words
        for lacks in (Refreshed([], None, unseen={"UsrOldA": "its descriptor did not open"}), Refreshed([], None, unread=("packages/UsrOldA/a.js",)), Refreshed([State("UsrOldA", {})], None)):
            page = overview(small(*findings), lacks, Known(), default_call)
            assert "UsrOldA" in page[0] and "Nobody can say if it can be carried out." in page[1] and "can be carried out" not in "".join(page).replace("if it can be carried out", "") and "Nothing stands" not in "".join(page), page
            assert "UsrOldA" in section(small(*findings), lacks, Known(), "gaps", "", 0, 0, default_call)[0]
    fold = P.Fold("page", "UsrPages", (ONE, TWO), None)
    assert "but what waits" in overview(small(far, steps=[fold]), None, Known(), default_call)[0]


def test_what_a_called_process_needs_goes_down_with_it():
    """Also what only it needs, though the two are in one package then."""
    caller, called, behind = (made_up.fact("UsrOld", name, "process", traits=["script"] * (name == "UsrCaller")) for name in ("UsrCaller", "UsrCalled", "UsrBehind"))
    plan = made_up.by_hand([caller, called, behind], [made_up.edge(caller, called, "sub-process"), made_up.edge(called, behind, "sub-process")])
    kinds = Known({node: "process" for node in plan.parts})
    lines = [line.strip() for line in section(plan, None, kinds, "upward", "", 0, 0, default_call)]
    assert [json.loads(line[:-1])["item"] for line in lines if line.startswith("{")] == ["UsrOld/Schemas/UsrBehind", "UsrOld/Schemas/UsrCalled"], lines


def test_what_leaves_a_package_that_stays():
    made = made_up.by_hand([made_up.fact("UsrPortal", "UsrPage"), made_up.fact("UsrPortal", "UsrGoes")], lines={"packages": [{"package": "UsrPortal", "to": "UsrPortal"}], "items": [{"item": "UsrPortal/Schemas/UsrGoes", "to": "UsrCode", "why": "x"}]})
    row = next(line for line in overview(made, None, Known(), default_call) if line.startswith("  UsrPortal "))
    assert row.split() == ["UsrPortal", "stays", "2", "-", "1", "1", "leave"], row


def test_the_page_of_the_made_up_workspace():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root, said = made(folder)
        before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
        page = merge.show_plan(root)
        assert {path: path.read_bytes() for path in root.rglob("*") if path.is_file() and ".creatio-index" not in path.parts} == before
        lines = page.splitlines()
        titles = [line for line in lines if line and not line.startswith((" ", "<", "35", "> "))]
        assert [title.split(",")[0] for title in titles] == ["THIS STOPS IT", "YOU DECIDE", "WHAT WOULD HAPPEN", "WAITS FOR A LATER VERSION OF THIS TOOL", "GOOD TO KNOW"], titles
        assert "35 packages into 6. It cannot be carried out yet. Nothing was written." in page and max(map(len, lines)) <= WIDTH + 15, max(lines, key=len)
        assert "  1 item cannot be read: UsrShelf/Schemas/UsrBroken, Schemas/UsrBroken/descriptor.json:1:" in page and "      JSONDecodeError: " in page and lines[-1].startswith("> word: this call with section=word; with of=name ")
        count = said.numbers
        assert f"  {count['items']} items: {count['stay']} stay, {count['move']} only move, {count['meet']} meet another copy and become {count['become']}, {count['parted']} more are taken apart, 2 without a place" in lines, page
        table = lines[lines.index(next(line for line in lines if line.startswith("  package "))):]
        for name, has, gets, then, leaves, is_new in said.rows:
            row = next(line.split() for line in table if line.startswith(f"  {name} "))
            assert [number for number in row if number == "-" or number.isdigit()][-3 - (leaves > 0):] == [str(has or "-"), str(gets or "-"), str(then), *[str(leaves)] * (leaves > 0)] and (row[-1] == "new") == is_new, row
        # every section the page names is one, and has what the page says it has
        named = {line.rpartition("> ")[2] for line in lines[:-1] if "> " in line}
        assert named <= set(SECTIONS)
        whole = {name: merge.show_plan(root, name, limit=0) for name in SECTIONS}
        assert not any("  nothing\n" in text for text in whole.values())
        assert all(f"UsrCalled{n:02}" in whole["upward"] for n in range(17)) and "calls the process" in whole["upward"] and "opens the page" in whole["upward"]
        assert whole["upward"].count('"to": "UsrCode"') == 17 and "UsrOpened_FormPage in UsrCode" in whole["upward"]  # a page has no business in level 3
        # the lines can be copied into the file, and then nothing of it is asked again and nothing points up from there
        config = said.config
        for line in (json.loads(line.strip().removesuffix(",")) for line in whole["lines"].splitlines() if line.startswith("    {")):
            if "line" in line:
                config["map"].setdefault("said", []).append(line | {"by": "the owner", "on": "2027-01-01"})
            elif line["to"]:
                config["map"]["items"].append(line | {"why": "called from below"})
        other = Path(folder) / "other.json"
        other.write_text(json.dumps(config), encoding="utf-8")
        answered = merge.show_plan(root, map=str(other))
        assert "YOU DECIDE" not in answered and "not answered" not in answered and "1 reference from UsrCode points upward to UsrPages" in answered, answered
        # of one package, one schema, one path; in every section, or in one
        of = merge.show_plan(root, of="usrfoldedpages00", limit=0)
        assert "only what has to do with usrfoldedpages00" in of and "UsrFoldedPages00 in UsrPages, in this order" in of and "UsrCalled" not in of, of
        assert "UsrBroken" in merge.show_plan(root, "gaps", of=f"{M.SHELF}/Schemas/UsrBroken")
        # of a package also what comes into it; and a name nobody has is no good news
        names = merge.show_plan(root, "names", of=M.DATA, limit=0)
        assert names.count("UsrTwice") == 4 and "  nothing" in merge.show_plan(root, "names", of=M.LONE) and "UsrTwice" not in merge.show_plan(root, "names", of=M.PAGES)
        assert "UsrShelff: no package, schema or path" in refused(QueryError, root, "names", of="UsrShelff")
        assert "SysModuleEdit: " in whole["gaps"]
        for more in ({"limit": 3}, {"offset": 2}):
            assert "the page has one length" in refused(QueryError, root, **more)
        # a page of a section and the next one are the section
        text, parts = whole["files"].splitlines(), []
        for offset in range(0, 400, 7):
            shown = merge.show_plan(root, "files", limit=7, offset=offset).splitlines()
            if any("is past the end" in line for line in shown):
                break
            parts += [line for line in shown[2:] if " more; " not in line]
        assert parts == text[2:]


def test_what_is_refused_says_why_and_what_to_write():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root, said = made(folder, ())
        file = root / "architecture.json"
        assert "is one package" in refused(QueryError, root / "packages" / M.LONE)
        assert "no section 'downward'; there are upward, " in refused(QueryError, root, "downward")
        assert "non-negative" in refused(QueryError, root, limit=-1)
        file.unlink()
        missing = refused(QueryError, root)
        assert str(file) in missing and "is not there" in missing
        file.write_text(missing.splitlines()[1], encoding="utf-8")  # the example, as it stands
        assert json.loads(missing.splitlines()[1]) == EXAMPLE and "35 packages into 4" in merge.show_plan(root)
        # all reasons at once
        wrong = {"levels": [{"level": 1, "package": "UsrModel"}, {"level": "nine", "package": "UsrFar"}], "map": {"items": [{"item": "UsrOld00/Schemas/UsrNever", "to": "UsrModel", "why": "x"}], "said": [{"line": "maybe"}]}}
        file.write_text(json.dumps(wrong), encoding="utf-8")
        reasons = refused(QueryError, root)
        assert all(word in reasons for word in ("architecture.json: ", "UsrNever", "nine", "maybe")) and len(reasons.splitlines()) >= 4, reasons
        file.write_text("{", encoding="utf-8")
        assert "architecture.json: 1 thing is wrong" in refused(QueryError, root)
        # elsewhere: as the project says, and as the call says
        (root / "maps").mkdir()
        (root / "maps/ours.json").write_text(json.dumps(said.config), encoding="utf-8")
        assert "35 packages into" in merge.show_plan(root, map=str(root / "maps/ours.json"))
        (root / "project.json").write_text(json.dumps({"paths": {"architecture": "maps/ours.json"}}), encoding="utf-8")
        assert "35 packages into" in merge.show_plan(root)


def test_a_file_a_project_names_moves():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root, _ = made(folder, ())
        inside = next(root.glob("packages/*/Files/*.csproj")).parent
        for path, text in {"bin/UsrNamed.js": "", "bin/UsrMade.js": "", "UsrMore.csproj": '<Project><Content Include="bin\\UsrNamed.js" /></Project>'}.items():
            (inside / path).parent.mkdir(exist_ok=True)
            (inside / path).write_text(text, encoding="utf-8")
        shown = merge.show_plan(root, "files", limit=0)
        assert "Files/bin/UsrNamed.js -> " in shown and "UsrMade.js" not in shown


def test_a_workspace_that_changes_gives_no_plan():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root, _ = made(folder, ())
        look = merge.Workspace.look
        looks = []

        def changed(self):
            looks.append(1)
            if len(looks) == 2:  # the one after the rows were read
                (root / "packages" / M.LONE / "new.txt").write_text("x", encoding="utf-8")
            return look(self)

        merge.show_plan(root)
        with patch.object(merge.Workspace, "look", changed):
            assert "the workspace changed while it was read" in refused(QueryError, root)
        assert len(looks) == 2 and "35 packages" in merge.show_plan(root)


def test_a_package_that_does_not_open():
    """Then the page begins with it, and never says that the plan can be carried out."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root, _ = made(folder, ())
        (root / "packages" / M.LONE / "descriptor.json").write_text("{", encoding="utf-8")
        page = merge.show_plan(root).splitlines()
        assert M.LONE in page[0] and "Nobody can say if it can be carried out." in page[1] and any(f"{M.LONE} cannot be looked at" in line for line in page), page[:8]


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
