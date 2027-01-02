"""What git says of the packages of an apply, in throw-away repositories:  python tests/infrastructure/test_git_history.py"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "application"))

from throwaway_git import HAS_GIT, committed, folder, git  # noqa: E402

from crt_ep.application.ports.changes import Kept  # noqa: E402
from crt_ep.infrastructure.git import history  # noqa: E402

A, NAME = ("UsrA", "descriptor.json"), "packages/UsrA/descriptor.json"


def write(root, **files):
    for path, content in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


def workspace(temp, name="ws", **files):
    root = temp / name
    write(root, **{NAME: b"{}\r\n", "packages/UsrA/Files/src/a b.js": b"1\n", "packages/UsrB/descriptor.json": b"{}", ".gitignore": b"*.dll\n", **files})
    return root


def kept(root, packages=("UsrA",), taken=(A,), inside="packages"):
    return history.GitHistory(root / inside).kept(packages, taken)


def test_who_cannot_be_asked():
    with folder() as temp:
        root = workspace(temp)
        assert "not a git repository" in kept(root).refused
        git(root, "init", "-q")
        assert kept(root).refused == "nothing is committed yet"
        committed(root)
        assert kept(root) == Kept()
        with patch.object(history.subprocess, "run", side_effect=FileNotFoundError):
            assert kept(root).refused == "git is not found"
        os.environ["GIT_DIR"] = str(temp / "nowhere")  # as a hook of git hands it down
        try:
            assert kept(root) == Kept()
        finally:
            del os.environ["GIT_DIR"]


def test_what_is_not_as_in_the_last_commit():
    """All of a package that is touched, and nothing beside it: changed, staged, new, gone; and what git was told not to look at."""
    with folder() as temp:
        root = workspace(temp)
        committed(root)
        write(root, **{"packages/UsrB/new.txt": b"", "packages/UsrAB/new.txt": b"", "other.txt": b""})
        assert kept(root) == Kept()
        write(root, **{"packages/UsrA/Files/Ж 1.txt": b"", "packages/UsrA/Files/src/a b.js": b"2"})
        assert kept(root).changed == ("UsrA/Files/src/a b.js", "UsrA/Files/Ж 1.txt")
        committed(root)
        write(root, **{NAME: b"staged"})
        git(root, "add", NAME)
        write(root, **{NAME: b"{}\r\n"})
        assert kept(root).changed == ("UsrA/descriptor.json",)
        git(root, "reset", "-q")
        (root / NAME).unlink()
        assert kept(root).changed == ("UsrA/descriptor.json",)
        git(root, "checkout", "--", NAME)
        for flag in ("assume-unchanged", "skip-worktree"):
            git(root, "update-index", f"--{flag}", NAME)
            write(root, **{NAME: b"hidden"})
            assert kept(root) == Kept(hidden=("UsrA/descriptor.json",)) and kept(root, ("UsrB",)).hidden == (), flag
            git(root, "update-index", f"--no-{flag}", NAME)


def test_what_git_does_not_have():
    with folder() as temp:
        root = workspace(temp, **{"packages/UsrA/Files/bin/x.dll": b""})
        committed(root)
        built = ("UsrA", "Files/bin/x.dll")
        assert kept(root, taken=[A, built]) == Kept(missing=frozenset({built}))
        inside, place = root / "packages/UsrSub", ("UsrSub", "a.txt")
        write(inside, **{"a.txt": b""})
        committed(inside)
        assert kept(root, ("UsrSub",), [place]) == Kept(changed=("UsrSub/",), missing=frozenset({place}))
        git(root, "add", "packages/UsrSub")  # git takes it for one commit of another repository
        git(root, "commit", "-q", "-m", "x")
        assert kept(root, ("UsrSub",), [place]) == Kept(missing=frozenset({place}))


def test_below_a_larger_repository_and_without_a_folder_of_packages():
    with folder() as temp:
        root = workspace(temp, "big/a b/Ж")
        write(temp / "big", **{"other.txt": b"1", "UsrA/descriptor.json": b""})
        committed(temp / "big")
        write(temp / "big", **{"other.txt": b"2", "UsrA/new.txt": b""})
        assert kept(root) == Kept()
        write(root, **{"packages/UsrA/new.txt": b""})
        assert kept(root).changed == ("UsrA/new.txt",) == kept(temp / "big", inside="").changed


def test_a_name_in_another_case():
    """Where names that differ by their case are one: git goes on with the spelling it was told first."""
    if os.name != "nt":
        return print("skipped: names differ by their case here")
    with folder() as temp:
        root = workspace(temp)
        committed(root)
        for was, then in (("UsrA/Files", "UsrA/x"), ("UsrA/x", "UsrA/FILES"), ("UsrA", "y"), ("y", "USRA")):
            os.rename(root / "packages" / was, root / "packages" / then)
        place = ("USRA", "FILES/src/a b.js")
        assert kept(root, ("USRA",), [place]) == Kept()
        write(root, **{"packages/USRA/FILES/src/a b.js": b"2", "packages/USRA/new.txt": b""})
        assert len(kept(root, ("USRA",), [place]).changed) == 2


def test_nothing_is_written():
    with folder() as temp:
        root = workspace(temp)
        committed(root)
        os.utime(root / NAME, (10**9, 10**9))  # `git status` alone would write the new time into its index
        before = {path: path.read_bytes() for path in (root / ".git").rglob("*") if path.is_file()}
        assert kept(root) == Kept() and {path: path.read_bytes() for path in (root / ".git").rglob("*") if path.is_file()} == before
        assert subprocess.run(["git", "-C", str(root), "status"], capture_output=True, check=True) and before != {path: path.read_bytes() for path in (root / ".git").rglob("*") if path.is_file()}


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            if HAS_GIT:
                test()
                print("ok", name)
            else:
                print("skipped: no git here", name)
