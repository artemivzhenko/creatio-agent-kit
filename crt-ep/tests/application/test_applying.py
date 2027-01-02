"""Many files of many packages saved as one: what is refused leaves everything as it was, and what is cut off is taken back.  python tests/application/test_applying.py

The steps come from here; the first plan that makes real ones is a later card. A cut is a process of its own that ends before one of its steps on the disk. **The law**, at random: whatever is changed, wherever it ends and
whatever somebody else writes meanwhile, no byte that was there is ever nowhere, and going back gives what was there."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from random import Random
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "creatio-knowledge-base/no-code/tools")]

from creatio_schemas.integrity import check_in_progress, write_marker  # noqa: E402
from test_comparing import PAGE, Written  # noqa: E402
from throwaway_git import HAS_GIT, committed, folder, git  # noqa: E402

from crt_ep.application.merge import applying  # noqa: E402
from crt_ep.application.merge.applying import Proposal, apply, go_back, joined  # noqa: E402
from crt_ep.application.merge.comparing import compare  # noqa: E402
from crt_ep.application.ports.changes import Changes, Kept, Objection, Refused, Why  # noqa: E402
from crt_ep.application.ports.files import BOX, MARK  # noqa: E402
from crt_ep.domain.schema.identity import NodeId  # noqa: E402
from crt_ep.domain.schema.state import EQUAL, Allowed  # noqa: E402
from crt_ep.infrastructure.files import changes as on_disk  # noqa: E402
from crt_ep.infrastructure.files.changes import Saving  # noqa: E402
from crt_ep.infrastructure.files.contents import OnDisk  # noqa: E402
from crt_ep.infrastructure.git.history import GitHistory  # noqa: E402
from crt_ep.interfaces.merge import show_plan  # noqa: E402
from crt_ep.interfaces.text.applying import TEXTS, told  # noqa: E402
from crt_ep.shared.errors import QueryError  # noqa: E402

DIGEST, SCRIPT, DESCRIPTOR = "the digest", "Files/src/a b.js", "descriptor.json"
OLD, NEW, BASE = "UsrOld", "UsrNew", "UsrBase"


def workspace(root):
    """UsrOld goes into UsrNew, which is not there yet, and UsrBase gets a dependency. Beside them one that nobody touches."""
    made = Written(root, UsrBase="", UsrOld=BASE, UsrFar="")
    made.schema(OLD, "UsrPage", "uid-page", f'= MetaData.Schema.A5 "{made.uid(OLD)}"', manager=PAGE, js="define();", texts={"Caption": "x"})
    made.file(f"{OLD}/Data/UsrRows/descriptor.json", {"Descriptor": {"UId": "rows", "Name": "UsrRows"}}).file(f"{OLD}/Data/UsrRows/data.json", "[]").file(f"{OLD}/{SCRIPT}", "a")
    made.file(f"{OLD}/Files/UsrOld.csproj", "<Project/>").file(f"{OLD}/Files/bin/UsrOld.dll", "built").file("UsrFar/Files/src/far.js", "far")
    (Path(root) / ".gitignore").write_text("bin/\n.creatio-index/\nlate.js\n", encoding="utf-8")
    return Path(root)


def descriptor(name, *needs, **more):
    return json.dumps({"Descriptor": {"UId": Written.uid(name), "Name": name, "DependsOn": [{"UId": Written.uid(other), "Name": other} for other in needs], **more}}).encode()


def plan(contents, **more):
    """What is to be changed, made of what the workspace holds."""
    write, rename, remove = {}, {}, {(OLD, DESCRIPTOR)}
    for node, files in contents.items().items():
        for path in files:
            if node.package == OLD and path in ("Files/UsrOld.csproj", "Files/bin/UsrOld.dll"):
                remove.add((OLD, path))
            elif node.package == OLD:
                raw = contents.read(OLD, path)
                changed = raw.replace(Written.uid(OLD).encode(), Written.uid(NEW).encode())
                if changed == raw:
                    rename[OLD, path] = NEW, path
                else:
                    write[NEW, path] = changed
                    remove.add((OLD, path))
    write |= {(NEW, DESCRIPTOR): descriptor(NEW, BASE), (BASE, DESCRIPTOR): descriptor(BASE, "UsrFar")} | more.get("write", {})
    rename = {source: to for source, to in (rename | more.get("rename", {})).items() if to}
    return Proposal(Changes(write, rename, frozenset(remove | more.get("remove", set())), frozenset(more.get("emptied", {OLD}))), DIGEST, more.get("allowed"), is_together=True)


def one_more(contents):
    return Proposal(Changes({(BASE, DESCRIPTOR): descriptor(BASE)}, {}, frozenset()), DIGEST, is_together=True)


def run(root, make=plan, **how):
    return apply(Saving(root), GitHistory(root / "packages"), make, **how)


def tree(root):
    """All below the packages: the bytes and the time of a file, and the folders."""
    return {path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_mtime_ns) if path.is_file() else None for path in (root / "packages").rglob("*")}


def files_of(root):
    return {path: one[0] for path, one in tree(root).items() if one}


def whys(outcome):
    return [one.why for one in outcome.objections]


def ready(temp, name="w s"):
    root = temp / name
    committed(workspace(root))
    return root


def is_clean(root):
    """No apply is under way or was cut off. What the last one kept can be there."""
    return not (root / MARK).exists() and (not (root / BOX).exists() or {*os.listdir(root / BOX)} == {".gitignore", "done", "old"})


def test_it_is_as_the_comparison_read_it():
    """What lies ready on top of the disk is what the disk holds afterwards: the same items, packages, folders and bytes. Also where the packages lie in the workspace folder itself, beside the box."""
    with folder() as temp:
        flat = temp / "flat"
        shutil.copytree(workspace(temp / "w") / "packages", flat)
        (flat / ".gitignore").write_text("bin/", encoding="utf-8")
        committed(flat)
        for root, inside in ((root := ready(temp), root / "packages"), (flat, flat)):
            seen = []

            def spying(old, new, *given, **how):
                read = {(node.package, path): new.read(node.package, path) for node, files in new.items().items() for path in files}
                seen.append((dict(new.items()), {name: package.descriptor for name, package in new.packages().items()}, read, new.look.tree.keys()))
                return compare(old, new, *given, **how)

            with patch.object(applying, "compare", spying):
                done = apply(Saving(root), GitHistory(inside), plan, DIGEST)
            assert done.is_saved and not done.left and is_clean(root) and done.lost == (f"{OLD}/Files/bin/UsrOld.dll",) and "Output of a build is taken out" in "\n".join(told(done)), told(done)
            [(items, packages, read, folders)], then = seen, OnDisk(root)
            assert {node: sorted(paths) for node, paths in items.items()} == {node: sorted(paths) for node, paths in then.items().items()} and packages == {name: package.descriptor for name, package in then.packages().items()}
            assert read == {(node.package, path): then.read(node.package, path) for node, paths in then.items().items() for path in paths} and folders == then.look.tree.keys()
            assert not (inside / OLD).exists() and (inside / NEW / SCRIPT).read_bytes() == b"a" and not any(name.startswith(".creatio") for name in then.look.tree.get("", ()))


def test_a_dry_run_leaves_nothing():
    with folder() as temp:
        root = ready(temp)
        before = tree(root)
        dry = run(root, dry_run=True)
        assert tree(root) == before and is_clean(root) and not dry.is_saved and not dry.objections and dry.answer and told(dry)[0].startswith("nothing speaks against it") and dry.lost
        assert whys(go_back(Saving(root))) == [Why.NOT_CUT_OFF]


def refused(root, why, make=plan, about="", **how):
    before = tree(root)
    outcome = run(root, make, **how)
    names = "\n".join(name for one in outcome.objections if one.why is why for name in one.about)
    assert why in whys(outcome) and about in names and not outcome.is_saved and tree(root) == before and is_clean(root), (why, outcome.objections)
    assert told(outcome)[0] == "not saved" and any(line.startswith(TEXTS[why][:30]) for line in told(outcome))


def test_what_cannot_be_done():
    """Before git is asked, and before anything lies ready."""
    with folder() as temp:
        root = ready(temp)
        with_more = lambda **more: lambda contents: plan(contents, **more)
        new, far, long = (NEW, "Files/src/x.js"), ("UsrFar", "Files/src/far.js"), len(str(root / "packages" / NEW)) + 1
        for why, about, more in (
                (Why.TWO_ROLES, SCRIPT, {"write": {(NEW, SCRIPT): b""}}), (Why.TWO_ROLES, SCRIPT, {"remove": {(OLD, SCRIPT)}}), (Why.TWO_ROLES, "far.js", {"rename": {(OLD, SCRIPT): far}, "remove": {far}}),
                (Why.TWO_ROLES, SCRIPT, {"rename": {(OLD, SCRIPT): (OLD, SCRIPT.upper())}}), (Why.THERE, "FAR.js", {"write": {("UsrFar", "FILES/src/FAR.js"): b""}}), (Why.THERE, "far.js", {"rename": {(OLD, SCRIPT): far}}),
                (Why.THERE, "Files/src", {"write": {("UsrFar", "Files/src"): b""}}), (Why.THERE, "far.js/x", {"write": {("UsrFar", "Files/src/far.js/x"): b""}}), (Why.THERE, "x.js/y", {"write": {new: b"", (NEW, "Files/src/x.js/y"): b""}}),
                (Why.NOT_THERE, "none", {"remove": {(OLD, "none")}}), (Why.NOT_THERE, "none", {"rename": {(OLD, "none"): (NEW, "none")}}), (Why.NOT_THERE, "FAR.JS", {"remove": {("UsrFar", "Files/src/FAR.JS")}}),
                (Why.NOT_THERE, "FILES", {"rename": {("UsrFar", "FILES/src/far.js"): (NEW, "x")}}), (Why.NAME, "x/y", {"write": {("x/y", "a"): b""}}), *((Why.NAME, name, {"write": {(name, "a"): b""}}) for name in (BOX, BOX.upper(), MARK, ".Creatio-Index", "packages")),
                *((Why.NAME, name, {"write": {(NEW, name): b""}}) for name in ("../x", "a//b", "a/", "", "a.", "b /c", "a:b", "C:/x", "a\\b", "a?", "CON", "Files/aux.txt", "com1.a", "nul .x/y", "LPT\xb9")),
                (Why.TOO_LONG, "fff", {"write": {(NEW, "f" * (260 - long)): b""}}), (Why.TOO_LONG, "fff", {"write": {(NEW, f"{'f' * (248 - long)}/x"): b""}}), (Why.TOO_LONG, "\U0001f600", {"write": {(NEW, "\U0001f600" * ((261 - long) // 2)): b""}})):
            refused(root, why, with_more(**more), about)
        assert run(root, with_more(write={(NEW, "f" * (259 - long)): b"", (NEW, "console.js"): b"", (NEW, "Files/com10"): b""}), dry_run=True).answer
        refused(root, Why.OTHER_PLAN, plan="another", about="another")
        one, other = Changes({(NEW, "a"): b""}, {(OLD, "b"): (NEW, "b")}, frozenset()), Changes({}, {}, frozenset({(OLD, "c")}), frozenset({OLD}))
        assert joined([one, other]) == Changes(one.write, one.rename, other.remove, other.emptied)
        for clash in (Changes({(NEW, "b"): b""}, {}, frozenset()), Changes({}, {}, frozenset({(OLD, "b")}))):
            try:
                raise AssertionError(joined([one, clash]))
            except Refused as error:
                assert error.objections[0].why is Why.TWO_ROLES
        saving = Saving(root)
        with patch.object(on_disk.os, "name", "posix"):
            outcome = apply(saving, None, None)
        assert whys(outcome) == [Why.SYSTEM]


def test_what_git_has_against_it():
    """A refusal, until the user says yes; without a repository there is no yes. And a dry run goes on and says it beside what it compared."""
    with folder() as temp:
        root = workspace(temp / "w")
        for how in ({}, {"agreed": [f"{OLD}/{SCRIPT}"]}):
            refused(root, Why.NO_GIT, about="not a git repository", **how)
        committed(root)
        late = root / "packages" / OLD / "Files/src/late.js"
        late.write_text("", encoding="utf-8")  # ignored: one that only moves is in no danger
        assert not run(root, dry_run=True).objections
        refused(root, Why.NOT_KEPT, lambda contents: Proposal(Changes({}, {}, frozenset({(OLD, "Files/src/late.js")})), DIGEST), about="late.js")
        git(root, "update-index", "--assume-unchanged", f"packages/{OLD}/{SCRIPT}")
        refused(root, Why.HIDDEN, about=SCRIPT)
        (root / "packages" / OLD / "Files/new.txt").write_text("", encoding="utf-8")
        refused(root, Why.NOT_COMMITTED, about="new.txt")
        dry = run(root, dry_run=True)
        assert whys(dry) == [Why.NOT_COMMITTED, Why.HIDDEN] and dry.answer and f"{OLD}/Files/bin/UsrOld.dll" in dry.lost and told(dry)[0] == "not saved"
        shown = [path for one in dry.objections for path in one.about]
        write = root / "packages" / OLD / "Files/UsrOld.csproj"
        write.write_text("<Project> </Project>", encoding="utf-8")  # R8: another one than those that were shown
        refused(root, Why.NOT_COMMITTED, about="UsrOld.csproj", agreed=shown)
        assert whys(run(root, agreed=shown)) == [Why.NOT_COMMITTED] and run(root, agreed=[*shown, f"{OLD}/Files/UsrOld.csproj"]).is_saved and (root / "packages" / NEW / "Files/src/late.js").exists() and (root / "packages" / NEW / "Files/new.txt").exists()


def test_what_the_comparison_has_against_it():
    """Nothing is published that is another one, and nothing that was not read."""
    with folder() as temp:
        root = ready(temp)
        before, far, gone = tree(root), NodeId("UsrFar", "Files", "Files/src/far.js"), NodeId(OLD, "Files", DESCRIPTOR)
        text = OLD, "Resources/UsrPage.ClientUnit/resource.en-US.xml"
        for more, what in (({"rename": {(OLD, SCRIPT): (NEW, "Files/src/other.js")}}, NodeId(OLD, "Files", SCRIPT)), ({"rename": {(OLD, SCRIPT): None}, "remove": {(OLD, SCRIPT)}}, NodeId(OLD, "Files", SCRIPT)),
                           ({"write": {("UsrFar", "Files/src/far.js"): b"x"}}, far), ({"write": {("UsrFar", "Files/src/n.js"): b"x"}}, NodeId("UsrFar", "Files", "Files/src/n.js")),
                           ({"write": {(BASE, DESCRIPTOR): descriptor(BASE, Maintainer="x")}}, NodeId(BASE, "Files", DESCRIPTOR)), ({"emptied": ()}, gone),
                           ({"write": {(NEW, DESCRIPTOR): descriptor(OLD, BASE, Maintainer="x")}}, gone),  # the same package in another folder: it is followed by who it is
                           ({"rename": {text: None}, "remove": {text}}, (PAGE, "uid-page"))):
            outcome = run(root, lambda contents, more=more: plan(contents, **more))
            assert not outcome.is_saved and not outcome.objections and outcome.answer.verdicts[what].word != EQUAL and tree(root) == before and is_clean(root) and len(told(outcome)) > 1 and told(outcome)[0] == "not saved", more
        for left_out in ((OLD, SCRIPT), (OLD, "Files/UsrOld.csproj")):
            def blind(*given, **how):
                answer = compare(*given, **how)
                return answer._replace(seen=({place: digest for place, digest in answer.seen[0].items() if place != left_out}, answer.seen[1]))
            with patch.object(applying, "compare", blind):
                refused(root, Why.NOT_COMPARED, about=left_out[1])
        make = lambda contents, **more: plan(contents, write={("UsrFar", "Files/src/far.js"): b"x"}, **more)
        [(view, one)] = run(root, make).answer.verdicts[far].left
        assert run(root, lambda contents: make(contents, allowed={far: [Allowed(view, *one, "the owner")]})).is_saved and (root / "packages/UsrFar/Files/src/far.js").read_bytes() == b"x"


def test_who_made_the_changes_cannot_turn_them():
    """M11 of the mathematician: who holds the table still, and changes it after the comparison, changes nothing of the apply."""
    with folder() as temp:
        root = ready(temp)
        mine = plan(OnDisk(root))

        def turning(*given, **how):
            answer = compare(*given, **how)
            mine.changes.rename[OLD, SCRIPT] = NEW, "Files/src/elsewhere.js"
            mine.changes.write.clear()
            return answer

        with patch.object(applying, "compare", turning):
            assert run(root, lambda _: mine).is_saved
        assert (root / "packages" / NEW / SCRIPT).exists() and (root / "packages" / NEW / DESCRIPTOR).exists() and not (root / "packages" / NEW / "Files/src/elsewhere.js").exists()


def test_what_changes_before_the_first_step():
    """After the comparison: all of it is asked for once more, also what was only read."""
    def same_look(file):
        about = file.stat()
        file.write_bytes(bytes([file.read_bytes()[0] ^ 1]) + file.read_bytes()[1:])
        os.utime(file, ns=(about.st_atime_ns, about.st_mtime_ns))

    def write(file, raw=b"other"):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)

    def open_for_writing(file):  # not closed: no look shows it
        held.append(writing := file.open("r+b"))
        writing.write(b"zz")
        writing.flush()

    held = []
    for path, change in ((f"{BOX}/new/0", write), (f"packages/{OLD}/{SCRIPT}", same_look), (f"packages/{BASE}/{DESCRIPTOR}", same_look), (f"packages/{OLD}/Schemas/UsrPage/metadata.json", same_look), ("packages/UsrFar/Files/src/far.js", write),
                         (f"packages/{NEW}/{SCRIPT}", write), (f"packages/{OLD}/nobody.txt", write), ("packages/UsrMore/descriptor.json", write), ("packages/UsrFar/Files/src/far.js", Path.unlink), (f"packages/{OLD}/{SCRIPT}", Path.unlink),
                         (f"packages/{OLD}/{SCRIPT}", open_for_writing)):
        with folder() as temp:
            root, after = ready(temp), {}

            def then(*given, **how):
                answer = compare(*given, **how)
                change(root / path)
                after.update(tree(root))
                return answer

            with patch.object(applying, "compare", then):
                outcome = run(root)
            while held:
                held.pop().close()
            assert Why.CHANGED in whys(outcome) and {*whys(outcome)} <= {Why.CHANGED, Why.HELD} and tree(root).keys() == after.keys() and is_clean(root), (path, change, outcome.objections)


def test_what_another_program_holds():
    with folder() as temp:
        root = ready(temp)
        for path in (f"{BASE}/{DESCRIPTOR}", f"{OLD}/{SCRIPT}", f"{OLD}/Files/UsrOld.csproj"):
            with (root / "packages" / path).open("rb"):
                refused(root, Why.HELD, about=path)
            (root / "packages" / path).chmod(0o444)  # may not be written to, and nobody does that
        with Saving(root).opened():
            assert whys(run(root)) == whys(go_back(Saving(root))) == [Why.RUNS]
        elsewhere = lambda path, *given, real=os.stat, **how: os.stat_result((*real(path)[:2], 7, *real(path)[3:])) if Path(path).name == BASE and not given and not how else real(path, *given, **how)
        with patch.object(on_disk.os, "stat", elsewhere):
            refused(root, Why.OTHER_DISK, about=BASE)
        standing = subprocess.Popen([sys.executable, "-c", "input()"], cwd=root / "packages" / OLD, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            done = run(root)
        finally:
            standing.communicate(b"\n")
        assert done.is_saved and done.left == (f"packages/{OLD}",) and "Another program did not let these go" in "\n".join(told(done)) and is_clean(root)


# ---------- on the way ----------

@contextmanager
def at_each_rename(act, at_the_end=lambda: None):
    """`act(source, to)` before each step of an apply, or of going back. A rename onto itself is a question and no step. `at_the_end`: before it says that it is done."""
    real, real_replace = os.rename, os.replace

    def rename(source, to):
        if source != to:
            act(Path(source), Path(to))
        return real(source, to)

    def replace(source, to):
        if Path(to).name == "done":
            at_the_end()
        return real_replace(source, to)

    with patch.object(on_disk.os, "rename", rename), patch.object(on_disk.os, "replace", replace), patch.object(on_disk.time, "sleep", lambda _: None):
        yield


def own(package, path):
    return f"packages/{package}/{path}"


def put(file, raw):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(raw)


def test_what_an_apply_took_away_is_there_until_the_next_one():
    """An apply deletes nothing. What went and what was written over lies in the box, and git neither shows it nor cleans it away. A dry run, a refusal and going back leave it; the next apply that begins takes it away."""
    with folder() as temp:
        root = ready(temp)
        before, done = files_of(root), run(root)
        kept = dict(line.split(" -> ") for line in done.kept)
        assert done.is_saved and {path: (root / where).read_bytes() for path, where in kept.items()} == {path: before[path] for path in (own(OLD, DESCRIPTOR), own(OLD, "Files/UsrOld.csproj"), own(OLD, "Files/bin/UsrOld.dll"), own(OLD, "Schemas/UsrPage/metadata.json"), own(BASE, DESCRIPTOR))}
        assert "Nothing was deleted" in "\n".join(told(done)) and is_clean(root)
        assert BOX not in git(root, "status", "--porcelain") and git(root, "clean", "-fd") is not None and all((root / where).exists() for where in kept.values())
        for make, how in ((one_more, {"dry_run": True}), (one_more, {}), (lambda _: Proposal(Changes({}, {("UsrFar", "none"): ("UsrFar", "x")}, frozenset()), DIGEST), {})):
            assert not run(root, make, **how).is_saved and all((root / where).exists() for where in kept.values()) and is_clean(root)
        assert whys(go_back(Saving(root))) == [Why.NOT_CUT_OFF]
        committed(root)
        with (root / kept[own(BASE, DESCRIPTOR)]).open("rb"):
            outcome = run(root, one_more)  # somebody reads it just now
        assert whys(outcome) == [Why.HELD] and is_clean(root) and not (root / MARK).exists()
        again = run(root, one_more)
        assert again.is_saved and [line.split(" -> ")[0] for line in again.kept] == [own(BASE, DESCRIPTOR)] and len(list((root / BOX / "old").iterdir())) == 1


def test_somebody_writes_while_it_goes_on():
    """M1 and R4. What comes to a new place is not replaced, what comes into a file before it is taken is not thrown away, and what comes to an old place again is seen: each ends it in the middle, and nothing is lost."""
    before_it, after_it = (lambda at: lambda source, to, last: to.as_posix().endswith(at)), (lambda at: lambda source, to, last: last.endswith(at))
    with folder() as temp:
        for number, (when, where, why, aside) in enumerate(((before_it(f"{NEW}/{SCRIPT}"), own(NEW, SCRIPT), Why.ERROR, own(NEW, SCRIPT)), (before_it(f"{NEW}/{SCRIPT}"), own(OLD, SCRIPT), Why.CHANGED, ""), (before_it("old/2"), own(BASE, DESCRIPTOR), Why.CHANGED, ""),
                                                             (after_it(f"{OLD}/{SCRIPT}"), own(OLD, SCRIPT), Why.CHANGED, own(OLD, SCRIPT)), (after_it("UsrOld.csproj"), own(OLD, "Files/UsrOld.csproj"), Why.CHANGED, own(OLD, "Files/UsrOld.csproj")))):
            root, last = ready(temp, str(number)), [""]
            before = files_of(root)

            def theirs(source, to):
                if when(source, to, last[0]):
                    put(root / where, b"theirs")
                last[0] = source.as_posix()

            with at_each_rename(theirs):
                outcome = run(root)
            assert not outcome.is_saved and whys(outcome) == [why, Why.CUT_OFF] and (root / MARK).exists(), (number, outcome)
            if aside:
                assert whys(go_back(Saving(root))) == [Why.IN_THE_WAY] and aside in go_back(Saving(root)).objections[0].about, number
                (root / aside).rename(temp / f"aside {number}")
            assert go_back(Saving(root)).is_back and files_of(root) == before | ({} if aside else {where: b"theirs"}) and is_clean(root), number


def test_an_error_in_the_middle_is_a_cut():
    """A file that is let go in a moment is no error. One that is not: every door stops, and it is taken back; also where the last descriptor is gone just now (M18)."""
    with folder() as temp:
        for name, times in (("once", 1), ("for ever", 99)):
            root, left = ready(temp, name), [times]
            before = tree(root)

            def held(source, to):
                if to.as_posix().endswith(f"{BASE}/{DESCRIPTOR}") and left[0]:
                    left[0] -= 1
                    raise PermissionError(13, "held")

            with at_each_rename(held):
                outcome = run(root)
            assert outcome.is_saved is (times == 1) and is_clean(root) is (times == 1)
        assert whys(outcome) == [Why.ERROR, Why.CUT_OFF] and whys(run(root)) == whys(run(root, dry_run=True)) == [Why.CUT_OFF] and DIGEST in "\n".join(told(run(root)))
        for at in (root, root / "packages"):
            try:
                raise AssertionError(show_plan(at))
            except QueryError as error:
                assert "An apply was cut off here" in str(error) and "`merge back`" in str(error)
        assert DIGEST in check_in_progress(root) and f"command: merge apply; packages: {BASE}, {NEW}, {OLD};" in check_in_progress(root)
        with at_each_rename(lambda source, to: None), (root / own(NEW, SCRIPT)).open("rb"):
            back = go_back(Saving(root))
        assert whys(back) == [Why.ERROR, Why.CUT_OFF] and not back.is_back and told(back)[0] == "it is not done, and the packages are between two states"
        assert go_back(Saving(root)).is_back and tree(root) == before and is_clean(root)
        alone = alone_in(temp)
        before = tree(alone)

        def stop(source, to):
            if source.parent.name == "new":
                raise OSError(5, "no more")
        with at_each_rename(stop):
            assert Why.CUT_OFF in whys(run(alone, lambda _: Proposal(Changes({(BASE, DESCRIPTOR): descriptor(BASE, "UsrFar")}, {}, frozenset()), DIGEST)))
        assert not list(alone.glob("packages/*/*")) and whys(run(alone)) == [Why.CUT_OFF] and go_back(Saving(alone)).is_back and tree(alone) == before


def alone_in(temp):
    """A workspace with one package, and nothing in it but its descriptor."""
    root = temp / "alone"
    Written(root, UsrBase="")
    committed(root)
    return root


def cut_at_the_end(temp, name="first"):
    """All is renamed, and nobody has said that it is done."""
    root = ready(temp, name)
    before = files_of(root)
    with at_each_rename(lambda source, to: None, at_the_end=ended):
        try:
            run(root)
        except _Ended:
            pass
    assert (root / MARK).exists() and (root / BOX / "journal").exists()
    return root, before


class _Ended(BaseException):
    """Like the end of a process: nobody catches it."""


def ended():
    raise _Ended


def test_what_is_in_the_way_of_going_back():
    """A file that is not what the apply left there, or one that is nowhere: nothing is touched, and it is named. Put right by hand, it goes on. A file at both ends is compared with the other one, and not with the journal (R1)."""
    with folder() as temp:
        first, before = cut_at_the_end(temp)
        same, lost = before[own(OLD, DESCRIPTOR)], own(OLD, SCRIPT)
        for number, (path, raw, named) in enumerate(((lost, b"theirs", [own(NEW, SCRIPT), lost]), (own(OLD, DESCRIPTOR), b"theirs", [f"{BOX}/old/", own(OLD, DESCRIPTOR)]), (own(NEW, SCRIPT), b"theirs", [own(NEW, SCRIPT)]),
                                                     (own(NEW, DESCRIPTOR), b"theirs", [own(NEW, DESCRIPTOR)]), (own(BASE, DESCRIPTOR), b"theirs", [own(BASE, DESCRIPTOR)]), (own(NEW, SCRIPT), None, [lost]), (own(NEW, DESCRIPTOR), None, []), (own(BASE, DESCRIPTOR), None, []),
                                                     (own(OLD, DESCRIPTOR), same, []), (own(BASE, DESCRIPTOR), before[own(BASE, DESCRIPTOR)], []), (lost, b"a", []), (own(NEW, "theirs.txt"), b"theirs", []))):
            root = temp / f"{number}"
            shutil.copytree(first, root)
            (root / path).unlink() if raw is None else put(root / path, raw)
            now, back = tree(root), go_back(Saving(root))
            assert back.is_back is not bool(named), (path, back)
            if named:
                about = back.objections[0].about
                assert whys(back) == [Why.IN_THE_WAY] and len(about) == len(named) and all(one.startswith(other) for one, other in zip(about, named)) and tree(root) == now and (root / MARK).exists(), (path, about)
                if raw:
                    (root / path).rename(temp / f"aside {number}")
                if path == own(NEW, SCRIPT):  # the only one there was
                    put(root / lost, b"a")
                assert go_back(Saving(root)).is_back, path
            assert files_of(root) == before | ({path: raw} if "theirs.txt" in path else {}) and is_clean(root), path


def test_both_copies_are_kept_when_they_differ():
    """R1: a newer one was taken into the box, and the older one is put back to its place. And a move of which both ends are there."""
    with folder() as temp:
        root = ready(temp)
        before = files_of(root)
        newer = lambda source, to: put(source, b"newer") if to.as_posix().endswith("old/2") else ended() if source.as_posix().endswith("new/2") else None
        with at_each_rename(newer):
            try:
                run(root)
            except _Ended:
                pass
        put(root / own(BASE, DESCRIPTOR), before[own(BASE, DESCRIPTOR)])
        for _ in range(2):
            back = go_back(Saving(root))
            assert whys(back) == [Why.IN_THE_WAY] and back.objections[0].about == (f"{BOX}/old/2", own(BASE, DESCRIPTOR)) and (root / BOX / "old/2").read_bytes() == b"newer"
        (root / own(BASE, DESCRIPTOR)).rename(temp / "older")
        assert go_back(Saving(root)).is_back and files_of(root) == before | {own(BASE, DESCRIPTOR): b"newer"}


def test_somebody_writes_or_takes_away_while_it_is_taken_back():
    """R4 and R5. Into a file that is new or stands for another one, just before it is taken back: it is kept in the box and told, and the one that was there is there. One that is taken away again: that is not "where and what it was"."""
    with folder() as temp:
        for number, name in enumerate((NEW, BASE)):
            root, before = cut_at_the_end(temp, str(number))
            with at_each_rename(lambda source, to: put(source, b"theirs") if source.as_posix().endswith(f"{name}/{DESCRIPTOR}") else None):
                back = go_back(Saving(root))
            [line] = back.kept
            again, _ = cut_at_the_end(temp, f"again {number}")  # cut off once more when it is all back: what stands there is not taken for ours
            with at_each_rename(lambda source, to: put(source, b"theirs") if source.as_posix().endswith(f"{name}/{DESCRIPTOR}") else None, at_the_end=ended):
                try:
                    go_back(Saving(again))
                except _Ended:
                    pass
            assert (again / BOX / "journal").exists() and go_back(Saving(again)).kept == back.kept and files_of(again) == before and is_clean(again)
            assert back.is_back and files_of(root) == before and (root / line.split(" -> ")[1]).read_bytes() == b"theirs" and line.startswith(own(name, DESCRIPTOR)) and is_clean(root) and "Nothing was deleted" in "\n".join(told(back))
        root, before = cut_at_the_end(temp, "away")
        with at_each_rename(lambda source, to: (root / own(OLD, DESCRIPTOR)).unlink() if source.as_posix().endswith(f"{NEW}/{DESCRIPTOR}") else None):
            back = go_back(Saving(root))
        assert whys(back) == [Why.IN_THE_WAY] and back.objections[0].about == (own(OLD, DESCRIPTOR),) == go_back(Saving(root)).objections[0].about
        put(root / own(OLD, DESCRIPTOR), before[own(OLD, DESCRIPTOR)])
        assert go_back(Saving(root)).is_back and files_of(root) == before
        root = ready(temp, "gone")  # before its turn came
        with at_each_rename(lambda source, to: ended() if source.as_posix().endswith(f"{BASE}/{DESCRIPTOR}") else None):
            try:
                run(root)
            except _Ended:
                (root / own(BASE, DESCRIPTOR)).unlink()
        now = tree(root)
        assert whys(go_back(Saving(root))) == [Why.IN_THE_WAY] and go_back(Saving(root)).objections[0].about == (own(BASE, DESCRIPTOR),) and tree(root) == now


def test_whose_mark_it_is():
    """R2, R12, R13, R15. Only the mark of the apply that is done is taken away, before a package is looked for; that of somebody else stays and stops, and it is not written over."""
    with folder() as temp:
        root = ready(temp)
        write_marker(root, "merge UsrOld", ["UsrOld"])
        for outcome in (run(root), run(root, dry_run=True), go_back(Saving(root))):
            assert whys(outcome) == [Why.OF_ANOTHER] and "  command: merge UsrOld" in told(outcome) and "Then git is the way back" in "\n".join(told(outcome)) and (root / MARK).exists()
        (root / MARK).unlink()
        before = tree(root)
        real = on_disk._begin
        with patch.object(on_disk, "_begin", lambda *given: (write_marker(root, "merge UsrOld", ["UsrOld"]), real(*given))):
            outcome = run(root)
        assert whys(outcome) == [Why.OF_ANOTHER] and tree(root) == before and "merge UsrOld" in (root / MARK).read_text(encoding="utf-8")
        (root / MARK).unlink()
        with patch.object(on_disk.Path, "unlink", lambda self, missing_ok=False, real=Path.unlink: ended_by(PermissionError(13, "held")) if self.name == MARK else real(self, missing_ok=missing_ok)):
            done = run(root)
        assert done.is_saved and done.left == (MARK,) and (root / MARK).exists() and check_in_progress(root)
        committed(root)
        assert run(root, one_more).is_saved and not (root / MARK).exists() and is_clean(root)
        write_marker(root, "merge UsrOld", ["UsrOld"])  # another one, while the box still says done
        assert whys(run(root, one_more, dry_run=True)) == [Why.OF_ANOTHER] and (root / MARK).exists()
        alone = alone_in(temp)
        with patch.object(on_disk, "_end", lambda root: os.replace(root / BOX / "journal", root / BOX / "done") or ended()), patch.object(on_disk, "_settle", lambda root: None):  # a process that ends settles nothing
            try:
                run(alone, lambda _: Proposal(Changes({}, {}, frozenset({(BASE, DESCRIPTOR)}), frozenset({BASE})), DIGEST))
            except _Ended:
                pass
        assert (alone / MARK).exists() and not list(alone.glob("packages/*"))
        try:
            raise AssertionError(run(alone))
        except FileNotFoundError:
            assert not (alone / MARK).exists() and [file.name for file in (alone / BOX / "old").iterdir()] == ["0"]


def ended_by(error):
    raise error


def test_a_box_without_its_journal():
    """R3: somebody took the journal away. What lies there is never deleted, also where an apply before this one was done."""
    with folder() as temp:
        for marked in (True, False):
            root = ready(temp, str(marked))
            assert run(root, one_more).is_saved and (root / BOX / "old/0").exists()
            with at_each_rename(lambda source, to: None, at_the_end=ended):
                try:
                    run(root)
                except _Ended:
                    (root / BOX / "journal").unlink()
            put(root / BOX / "new/7", b"7")
            if not marked:
                (root / MARK).unlink()
            kept = {file.name: file.read_bytes() for file in (root / BOX / "old").iterdir()}
            for outcome in (run(root), run(root, dry_run=True), go_back(Saving(root))):
                assert whys(outcome) == [Why.ORPHANED] and len(outcome.objections[0].about) == len(kept) == 5 and {file.name: file.read_bytes() for file in (root / BOX / "old").iterdir()} == kept and (root / BOX / "new/7").exists()


def test_what_says_where_it_belongs_cannot_be_read():
    """M1 of the architect-reviewer. Like one that is gone, with its own name: every door stops and says it, and nothing is deleted. Half a draft is what a cut leaves while it is written, before there is a mark: nothing has begun."""
    with folder() as temp:
        first, before = cut_at_the_end(temp)
        for number, raw in enumerate((b"{", b"", b"[]", b"\xff", b"{}")):
            root = temp / f"journal {number}"
            shutil.copytree(first, root)
            (root / BOX / "journal").write_bytes(raw)
            now, box = tree(root), contents_of(root)
            for outcome in (run(root), run(root, dry_run=True), go_back(Saving(root))):
                assert whys(outcome) == [Why.ORPHANED] and outcome.objections[0].about[0] == f"{BOX}/journal" and len(outcome.objections[0].about) == 6 and tree(root) == now and contents_of(root) == box, raw
            try:
                raise AssertionError(show_plan(root))
            except QueryError as error:
                assert f"{BOX}/journal" in str(error) and "git status" in str(error)
        root = ready(temp, "only moves")  # nothing lies in `old`, and it is a cut all the same
        with at_each_rename(lambda source, to: None, at_the_end=ended):
            try:
                run(root, lambda _: Proposal(Changes({}, {("UsrFar", "Files/src/far.js"): (BASE, "Files/src/far.js")}, frozenset()), DIGEST))
            except _Ended:
                pass
        (root / BOX / "journal").write_text("", encoding="utf-8")
        for _ in range(2):
            assert whys(run(root)) == [Why.ORPHANED] and run(root).objections[0].about == (f"{BOX}/journal",) and (root / BOX / "journal").exists()
            (root / MARK).unlink(missing_ok=True)
        root = ready(temp, "done")
        assert run(root).is_saved
        (root / BOX / "done").write_text("{", encoding="utf-8")
        box = contents_of(root)
        assert whys(run(root, one_more)) == [Why.ORPHANED] and run(root, one_more).objections[0].about[0] == f"{BOX}/done" and contents_of(root) == box
        root = ready(temp, "draft")
        put(root / BOX / "draft", b"{")
        assert not run(root, dry_run=True).objections and is_clean(root)
        put(root / BOX / "draft", b"{")
        (root / MARK).write_text("command: merge apply\nid: 1\n", encoding="utf-8")
        outcome = run(root)
        assert whys(outcome) == [Why.OF_ANOTHER] and f"{BOX}/draft" in "\n".join(outcome.objections[0].about) and (root / MARK).exists() and (root / BOX / "draft").exists()
        root = ready(temp, "locked")
        with at_each_rename(lambda source, to: None, at_the_end=ended):
            try:
                run(root)
            except _Ended:
                pass
        with patch.object(on_disk.Path, "read_text", lambda self, *given, real=Path.read_text, **how: ended_by(PermissionError(13, "held")) if self.name == "journal" else real(self, *given, **how)):
            assert whys(go_back(Saving(root))) == [Why.ORPHANED]
        assert go_back(Saving(root)).is_back and files_of(root) == before


def test_the_states_of_a_file_written_over():
    """What is in its place, in `old` and in `new`: the renames of going back, and what is in the way. A: the one that was there, B: ours, X: somebody's."""
    back, off = ("box/old", "place"), ("place", "box/new")
    with folder() as temp:
        for number, (state, renames, in_the_way) in enumerate((("A.B", [], []), (".AB", [back], []), ("BA.", [off, back], []), ("X.B", [], []), ("A..", [], []), (".A.", [back], []), ("AAB", [], []), ("AA.", [], []),
                                                               ("XAB", [], ["box/old", "place"]), ("XA.", [], ["place"]), ("BAB", [], ["box/old", "place"]), ("..B", [], ["place"]), ("...", [], ["place"]), ("B..", [], ["place"]))):
            for name, raw in zip(("place", "box/old", "box/new"), state):
                if raw != ".":
                    put(temp / str(number) / name, raw.encode())
            step = on_disk._Step("box/new", "place", hashlib.sha256(b"B").hexdigest(), "box/old")
            assert on_disk._undo_over(temp / str(number), step, 0) == (renames, in_the_way), state


def test_what_a_program_holds_of_what_lay_ready():
    """S1: a file of a call before this one, which could not be taken away."""
    with folder() as temp:
        root = ready(temp)
        put(root / BOX / "new/0", b"0")
        with (root / BOX / "new/0").open("rb"):
            refused_here = run(root)
        assert whys(refused_here) == [Why.HELD] and refused_here.objections[0].about == (f"{BOX}/new/0",) and run(root).is_saved
        root = ready(temp, "full")
        with patch.object(on_disk.Path, "write_bytes", lambda self, raw: ended_by(OSError(28, "no space"))):
            refused(root, Why.ERROR, about="no space")


def test_the_words_when_it_ended_in_the_middle():
    """S2: what to do stands first, and nothing says the opposite. And two plans are told apart."""
    with folder() as temp:
        root = ready(temp)
        with at_each_rename(lambda source, to: put(source, b"theirs") if to.as_posix().endswith(f"{NEW}/{SCRIPT}") else None):
            outcome = run(root)
        lines = told(outcome)
        assert whys(outcome) == [Why.CHANGED, Why.CUT_OFF] and lines[1].startswith("An apply was cut off here") and "Run it again" not in "\n".join(lines) and any(line.startswith("These are other ones") for line in lines)
        assert go_back(Saving(root)).is_back
        lines = told(run(root, plan="another"))
        assert "  the dry run: another" in lines and f"  now: {DIGEST}" in lines


# ---------- cut off ----------

def contents_of(root):
    return [file.read_bytes() for place in (root / "packages", root / BOX) if place.exists() for file in place.rglob("*") if file.is_file() and file.name not in ("journal", "done", "draft", ".gitignore")]


@contextmanager
def at_each_step(act):
    """`act(number)` before everything that changes the disk: what a process that ends there leaves behind is what is there just then."""
    steps, is_acting = [0], [False]

    def counted(real, is_step):
        def step(*given, **how):
            if not is_acting[0] and is_step(*given, *how.values()):
                steps[0] += 1
                is_acting[0] = True
                act(steps[0])
                is_acting[0] = False
            return real(*given, **how)
        return step

    with contextmanager_of([patch.object(os, name, counted(getattr(os, name), lambda *given: not (len(given) == 2 and given[0] == given[1]))) for name in ("replace", "rename", "unlink", "rmdir", "mkdir", "fsync")]
                           + [patch.object(io, "open", counted(io.open, lambda *given: any(isinstance(one, str) and one in ("wb", "w", "x") for one in given[1:2])))]):
        yield


@contextmanager
def contextmanager_of(patches):
    for one in patches:
        one.start()
    try:
        yield
    finally:
        for one in patches:
            one.stop()


class _NoGit:
    def kept(self, packages, taken):
        return Kept()


def without_git(root, **how):
    return apply(Saving(root), _NoGit(), plan, **how)


def cut(root, way, at):
    """In a process of its own."""
    with at_each_step(lambda number: os._exit(77) if number == at else None):
        without_git(Path(root)) if way == "forward" else go_back(Saving(root))


def test_cut_off_before_every_step_of_both_ways():
    """Before the journal nothing has happened, after it everything has. In between the next call stops, and going back gives the bytes, the times, the names and the folders that were there, output of a build and ignored files as well;
    also when it is cut off itself, before each of its steps, and called again. And then the same plan makes the same bytes.

    What a cut leaves is the disk before that step: it is copied there, by one process that goes on. Some are made by the end of a real process as well, and leave the same."""
    with folder() as temp:
        first = workspace(temp / "first")
        put(first / own(OLD, "Files/src/late.js"), b"ignored")
        (first / own(OLD, "Files/empty")).mkdir()
        (first / ".creatio-index").mkdir()
        before, whole, was = tree(first), temp / "whole", {one[0] for one in tree(first).values() if one}
        shutil.copytree(first, whole)

        def copied(root, name):
            return at_each_step(lambda number: shutil.copytree(root, temp / f"{name} {number}"))

        states = {}
        with copied(whole, "f"):
            assert without_git(whole).is_saved
        forward = [path for path in sorted(temp.glob("f *"), key=lambda path: int(path.name[2:]))]
        after = files_of(whole)
        for root in forward:
            state = "before"
            if (root / BOX / "journal").exists():
                assert was <= {*contents_of(root)}, root.name
                shutil.copytree(root, temp / f"kept {root.name}")
                now = tree(root)
                assert whys(without_git(root)) == [Why.CUT_OFF] and tree(root) == now and go_back(Saving(root)).is_back, root.name
                state = "between"
            elif files_of(root) == after:
                state = "after"
                assert whys(go_back(Saving(root))) == [Why.NOT_CUT_OFF] and is_clean(root) and apply(Saving(root), _NoGit(), one_more).is_saved, root.name
            if state != "after":
                assert tree(root) == before, root.name
                assert without_git(root).is_saved and files_of(root) == after and is_clean(root), root.name
            states[root.name] = state
        order = list(states.values())
        assert order == sorted(order, key=["before", "between", "after"].index) and order.count("between") > 15 and {"before", "after"} < {*order}, order
        between, backs = [name for name, state in states.items() if state == "between"], 0
        some = [between[len(between) // 3], between[2 * len(between) // 3], between[-1]]
        for name in some:
            root = temp / f"kept {name}"
            with copied(root, f"b {name}"):
                assert go_back(Saving(root)).is_back
            for cut_again in temp.glob(f"b {name} *"):
                if (cut_again / BOX / "journal").exists():
                    assert go_back(Saving(cut_again)).is_back, cut_again.name
                assert tree(cut_again) == before and without_git(cut_again, dry_run=True).answer and is_clean(cut_again), cut_again.name
                backs += 1
        # A process that really ends leaves the same, and its lock is free
        numbers = [int(name[2:]) for name in states]
        for at in (numbers[len(numbers) // 8], int(between[0][2:]), int(between[len(between) // 2][2:]), int(between[-1][2:]), numbers[-1]):
            root = temp / f"real {at}"
            shutil.copytree(first, root)
            assert child(root, "forward", at).returncode == 77 and (root / BOX / "journal").exists() is (states[f"f {at}"] == "between"), at
            if states[f"f {at}"] == "between":
                assert child(root, "back", 3).returncode == 77 and go_back(Saving(root)).is_back
            assert files_of(root) == (after if states[f"f {at}"] == "after" else files_of(first)), at
        print(f"   {len(order)} steps: {', '.join(f'{order.count(state)} {state}' for state in ('before', 'between', 'after'))}; {backs} cuts of going back, from {len(some)} of them")


def child(root, way, at):
    run_it = "import sys; sys.path.insert(0, sys.argv[1]); import test_applying as t; t.cut(sys.argv[2], sys.argv[3], int(sys.argv[4]))"
    return subprocess.run([sys.executable, "-c", run_it, str(HERE), str(root), way, str(at)], capture_output=True, text=True, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"}, check=False)


# ---------- the law ----------

def made_up(chance, root):
    """Files of two packages with few names, so that they meet, some with the same bytes; and what is to be changed in them."""
    places = [(package, f"Files/{path}") for package in ("UsrA", "UsrB", "UsrC") for path in ("x", "y", "s/x", "s/t/x", "q/z")]
    Written(root, UsrA="", UsrB="UsrA")
    there = [place for place in places if place[0] != "UsrC" and chance.random() < 0.6]
    for number, place in enumerate(there):
        put(root / "packages" / "/".join(place), f"was {number if chance.random() < 0.7 else 0}".encode())
    free = [place for place in places if place not in there]
    chance.shuffle(free)
    write, rename, remove = {}, {}, set()
    for place in there:
        role = chance.randrange(5)
        if role == 0:
            remove.add(place)
        elif role == 1:
            write[place] = f"over {len(write)}".encode()
        elif role < 4 and free:
            rename[place] = free.pop()
    write |= {free.pop(): f"new {number}".encode() for number in range(chance.randrange(3)) if free}
    if chance.random() < 0.3:
        write["UsrB", DESCRIPTOR] = descriptor("UsrB")
    if any(place[0] == "UsrC" for place in (*write, *rename.values())):
        write["UsrC", DESCRIPTOR] = descriptor("UsrC", "UsrA")
    return places + [("UsrB", DESCRIPTOR)], Changes(write, rename, frozenset(remove))


def files_by_identity(root):
    """Each file for itself, whatever it is called: two with the same bytes are two."""
    return {file.stat().st_ino: file.read_bytes() for place in (root / "packages", root / BOX) if place.exists() for file in place.rglob("*") if file.is_file() and file.name not in ("journal", "done", "draft", ".gitignore")}


def somebody(chance, root, places, known, number):
    """Writes over a file or a new one, puts back what was there, takes one away, or gives a folder another name. What he takes away or writes over is his affair."""
    file = root / "packages" / "/".join(chance.choice(places))
    act = chance.randrange(6)
    if act < 4 and file.parent.is_dir() and not file.is_dir():
        file.write_bytes(f"theirs {number}".encode() if act < 2 else f"was {chance.randrange(5)}".encode())
    elif act == 4 and file.is_file():
        file.unlink()
    elif act == 5 and file.parent.is_dir() and file.parent.parent.name == "Files":
        file.parent.rename(file.parent.with_name(f"{file.parent.name}{number}"))
    else:
        return False
    known.clear()
    known.update(files_by_identity(root))
    return True


def lived_through(seed, root, told_of):
    chance = Random(seed)
    places, changes = made_up(chance, root)
    before, known, acts, at_last = tree(root), files_by_identity(root), [0], [False]
    is_crowded, ends = chance.random() < 0.6, chance.choice([0, 0.05, 0.15])

    def nothing_is_lost():
        now = files_by_identity(root)
        assert not {number: raw for number, raw in known.items() if now.get(number) != raw}, (seed, known, now)
        known.update(now)

    def on_the_way(*_):
        nothing_is_lost()
        if is_crowded and chance.random() < 0.12:
            acts[0] += somebody(chance, root, places, known, acts[0])
        if chance.random() < ends:
            raise _Ended

    def at_the_end():
        nothing_is_lost()
        if is_crowded and chance.random() < 0.2 and somebody(chance, root, places, known, acts[0]):
            acts[0], at_last[0] = acts[0] + 1, True
        if chance.random() < ends:
            raise _Ended

    path = lambda place: root / "packages" / "/".join(place)
    with at_each_rename(on_the_way, at_the_end), patch.object(applying, "may_publish", lambda answer: {}):
        try:
            outcome = apply(Saving(root), _NoGit(), lambda _: Proposal(changes, DIGEST))
        except _Ended:
            outcome = None
        nothing_is_lost()
        if outcome and outcome.is_saved:
            assert is_clean(root) and (at_last[0] or all(path(place).is_file() for place in (*changes.write, *changes.rename.values())) and not any(path(place).exists() for place in (*changes.rename, *changes.remove))), seed
            assert acts[0] or all(path(place).read_bytes() == raw for place, raw in changes.write.items()), seed
            told_of["saved"] += 1
            return
        assert outcome is None or acts[0] and Why.CUT_OFF in whys(outcome), (seed, outcome)
        back, tries = None, 0
        while back is None and (root / BOX / "journal").exists():
            tries += 1
            at_last[0] = False
            try:
                back = go_back(Saving(root))
            except _Ended:
                pass
    is_back = back is None or back.is_back
    assert is_back or acts[0] and whys(back)[0] in (Why.IN_THE_WAY, Why.ERROR), (seed, back)
    assert not is_back or at_last[0] or all(path(place).is_file() for place in (*changes.rename, *changes.remove, *changes.write) if f"packages/{'/'.join(place)}" in before), seed
    now = files_by_identity(root)
    lost = {number: raw for number, raw in known.items() if now.get(number) != raw and not raw.startswith((b"new", b"over", b"{"))}  # ours go when it is taken back
    assert not lost and (acts[0] or tree(root) == before), (seed, lost)
    told_of["in the way" if not is_back else "back at once" if tries == 1 else "back after cuts"] += 1


def test_no_byte_is_ever_nowhere():
    """The law. Before every rename, and before it says that it is done, somebody can write, put back, take away or rename a folder, and it can end there; going back as well, and then again. No file is lost that he did not take away
    himself, counted one by one, and none after it is done. With nobody else going back gives what was there, with its times."""
    told_of = dict.fromkeys(("saved", "back at once", "back after cuts", "in the way"), 0)
    with folder() as temp:
        for seed in range(250):
            lived_through(seed, temp / str(seed), told_of)
    assert all(number > 10 for number in told_of.values()), told_of
    print("  ", ", ".join(f"{number} {what}" for what, number in told_of.items()))


def test_every_reason_has_its_text():
    assert set(TEXTS) == set(Why)
    assert len(told(applying.Outcome(objections=(Objection(Why.HELD, tuple(map(str, range(30)))),)))) == 13


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            if HAS_GIT and os.name == "nt":
                test()
                print("ok", name)
            else:
                print("skipped: no git here, or no Windows", name)
