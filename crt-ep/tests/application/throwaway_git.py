"""Throw-away repositories for the tests: a config of their own, nothing of this machine, and none of them lies in another one."""

import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

HAS_GIT = shutil.which("git") is not None


@contextmanager
def folder():
    """A temporary folder in which git knows nobody but these tests."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        temp = os.path.realpath(temp)
        config = Path(temp) / "gitconfig"
        config.write_text("[user]\n\tname = x\n\temail = x@example.com\n[commit]\n\tgpgsign = false\n[core]\n\tautocrlf = false\n[init]\n\ttemplateDir =\n", encoding="utf-8")
        ours = {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": temp}
        before = {name: os.environ.get(name) for name in ours}
        os.environ.update(ours)
        try:
            yield Path(temp)
        finally:
            for name, value in before.items():
                os.environ.pop(name) if value is None else os.environ.update({name: value})


def git(where, *words):
    done = subprocess.run(["git", "-C", str(where), *words], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    assert not done.returncode, (words, done.stderr)
    return done.stdout


def committed(where):
    if not (where / ".git").exists():
        git(where, "init", "-q")
    git(where, "add", ".")
    git(where, "commit", "-q", "-m", "x")
