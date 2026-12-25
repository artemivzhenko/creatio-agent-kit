#!/usr/bin/env python3
"""Run every test suite of the kit, the two hooks and the .NET tests: the one list the CI workflow and a human share.

    python tests.py [--list] [<substring>...]

A suite is a plain script (`python <path>`, exit 0 = ok) from `no-code/tools/**/tests/test_*.py` (run from the tools
folder), the two MCP servers' test files (run from their folder), `crt-ep/tests.py` (the platform's suites, its architecture
check, the parity cases) and `dotnet test` of the framework's test project.
A suite prints `skipped <test>: needs <what>` for a test whose tool is absent (S70-T03); those lines are counted, not failed.
The hooks (`config/hooks/`) run over the tracked and new files; `no_real_names.py` needs a private list above the kit, and
without one it is a skip, not a failure. Exit 1 on any failure, else 0. Summary: `ok N, fail N, skip N`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KB = ROOT / "creatio-knowledge-base"
TOOLS = KB / "no-code" / "tools"
SKIP_DIRS = {"fixtures", ".venv", "node_modules", "__pycache__", "bin", "obj"}
SKIPPED = re.compile(r"^skipped .*: needs ", re.M)
CONFIG = ROOT / "config"
HOOKS = CONFIG / "hooks"
HOOK_SCRIPTS = ("no_secrets.py", "no_real_names.py")


def python_suites() -> list[tuple[str, Path, list[str]]]:
    """(name, working folder, command) per Python suite."""
    found = [p for p in sorted(TOOLS.rglob("test_*.py")) if p.parent.name == "tests" and not SKIP_DIRS & set(p.relative_to(TOOLS).parts)]
    suites = [(p.relative_to(ROOT).as_posix(), TOOLS, [sys.executable, str(p)]) for p in found]
    servers = [KB / "mcp-server" / "test_kb_index.py", KB / "mcp-server" / "test_server_tools.py",
               ROOT / "automatic-creatio-tests" / "mcp-server" / "test_server.py"]
    servers += sorted(HOOKS.glob("test_*.py")) + sorted(CONFIG.glob("test_*.py"))  # the hooks' and switch_tools' own tests
    return suites + [(p.relative_to(ROOT).as_posix(), p.parent, [sys.executable, str(p)]) for p in servers]


def hook(script: str) -> tuple[int, str]:
    """A hook over the tracked and new files (ignored ones - the kitchen, reports - are not content), in chunks; no git: the folders."""
    git = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT, capture_output=True) if shutil.which("git") else None
    names = [n.decode() for n in git.stdout.split(b"\0") if n] if git and git.returncode == 0 else []
    names = names or sorted(p.name for p in ROOT.iterdir() if not p.name.startswith(".") and p.name != "dev")
    worst, out = 0, ""
    for i in range(0, len(names), 100):
        code, text = execute([sys.executable, str(HOOKS / script), *names[i:i + 100]], ROOT)
        worst, out = max(worst, code), out + text
    return worst, out


def execute(cmd: list[str], cwd: Path) -> tuple[int, str]:
    # the temp folder in its long form: a hosted Windows runner's TEMP is an 8.3 short name (RUNNER~1), and the tests compare
    # paths the tools resolved against paths built from tempfile
    temp = str(Path(tempfile.gettempdir()).resolve())
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", TMP=temp, TEMP=temp, TMPDIR=temp)
    done = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def main(argv: list[str]) -> int:
    listing = "--list" in argv
    words = [a for a in argv if a != "--list"]
    jobs = [(n, cwd, cmd) for n, cwd, cmd in python_suites()]
    jobs.append(("crt-ep/tests.py", ROOT, [sys.executable, str(ROOT / "crt-ep" / "tests.py")]))
    for script in HOOK_SCRIPTS:  # an empty command = the hook is not in this checkout
        jobs.append((f"config/hooks/{script} over the tree", ROOT, [script] if (HOOKS / script).is_file() else []))
    dotnet = shutil.which("dotnet")
    project = ROOT / "automatic-creatio-tests" / "tests" / "CreatioAutoTests.Tests"
    jobs.append(("dotnet test CreatioAutoTests.Tests", ROOT, [dotnet, "test", str(project), "--nologo", "-v", "q", "--logger", "console;verbosity=normal"] if dotnet else []))
    jobs = [j for j in jobs if not words or any(w in j[0] for w in words)]
    if listing:
        print("\n".join(j[0] for j in jobs))
        return 0
    ok = fail = skip = skipped_tests = 0
    for name, cwd, cmd in jobs:
        start = time.time()
        if not cmd:
            skip += 1
            print(f"skip  {name}: needs {'dotnet' if name.startswith('dotnet') else 'config/hooks/'}", flush=True)
            continue
        code, out = hook(cmd[0]) if cmd[0] in HOOK_SCRIPTS else execute(cmd, cwd)
        took = f"{time.time() - start:.0f}s"
        if cmd[0] == "no_real_names.py" and code == 2:  # no private list: the hook says so and cannot check
            skip += 1
            print(f"skip  {name}: needs the private name list ({took})", flush=True)
        elif code == 0:
            ok += 1
            n = len(SKIPPED.findall(out))
            skipped_tests += n
            print(f"ok    {name} ({took}{f', {n} tests skipped' if n else ''})", flush=True)
        else:
            fail += 1
            lines = out.strip().splitlines()
            named = [l for l in lines if re.match(r"\s*Failed \S", l)]  # dotnet names each failed test long before its summary
            print(f"FAIL  {name} (exit {code}, {took})\n" + "\n".join("      " + l for l in named[:40] + lines[-25:]), flush=True)
    print(f"ok {ok}, fail {fail}, skip {skip}" + (f" ({skipped_tests} tests skipped inside suites)" if skipped_tests else ""))
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
