"""What git knows of the packages: `application/ports/changes.History` made real. It asks and changes nothing, not even its own index (`--no-optional-locks`)."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Collection
from pathlib import Path

from crt_ep.application.ports.changes import Kept
from crt_ep.application.ports.contents import Place

# Who calls us from a hook of git hands down where that one works. What says which settings count stays.
_OURS = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_CEILING_DIRECTORIES", "GIT_EXEC_PATH")


class _NoAnswer(Exception):
    pass


class GitHistory:
    """`folder`: that of the packages, in a workspace or the workspace itself."""

    def __init__(self, folder: Path):
        self._folder = folder

    def kept(self, packages: Collection[str], taken: Collection[Place]) -> Kept:
        try:
            base = self._git("rev-parse", "--show-prefix").rstrip("\n")
            if not self._git("rev-parse", "--verify", "-q", "HEAD^{commit}", fine=(0, 1)):
                raise _NoAnswer("nothing is committed yet")
            # Of all packages, and the names compared here: asked for one in another case than it knows git says nothing
            inside = tuple(_norm(f"{base}{package}/") for package in packages)
            changed = [row[3:] for row in self._git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", "--", ".").split("\0") if _norm(row[3:]).startswith(inside)]
            known = {base + path: flag for flag, _, path in (row.partition(" ") for row in self._git("ls-files", "-v", "-z").split("\0")) if path}
        except _NoAnswer as error:
            return Kept(refused=str(error))
        names = {_norm(path) for path in known}
        hidden = [path for path, flag in known.items() if (flag == "S" or flag.islower()) and _norm(path).startswith(inside)]
        return Kept("", tuple(sorted(path.removeprefix(base) for path in changed)), tuple(sorted(path.removeprefix(base) for path in hidden)), frozenset(place for place in taken if _norm(base + "/".join(place)) not in names))

    def _git(self, *words: str, fine: Collection[int] = (0,)) -> str:
        env = {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_") or name.upper() in _OURS}
        try:
            done = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(self._folder), *words], stdin=subprocess.DEVNULL, capture_output=True, env=env | {"LC_ALL": "C"}, check=False)
        except FileNotFoundError:
            raise _NoAnswer("git is not found") from None
        if done.returncode not in fine:
            raise _NoAnswer(done.stderr.decode(errors="replace").strip() or f"git {words[0]} ended with {done.returncode}")
        return done.stdout.decode(errors="surrogateescape")


def _norm(path: str) -> str:
    return os.path.normcase(path).replace("\\", "/")
