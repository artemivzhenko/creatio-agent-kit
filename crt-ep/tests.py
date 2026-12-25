#!/usr/bin/env python3
"""Everything that judges crt-ep: its suites, the architecture check, the parity cases.

    python crt-ep/tests.py      exit 1 when any of them fails

Runs from a checkout, no `pip install` needed: each part is a process of its own with this folder on PYTHONPATH.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parts = [[str(path)] for path in sorted((ROOT / "tests").rglob("test_*.py"))]
    parts += [["-m", "crt_ep.gates.kit_architecture"], [str(ROOT / "parity" / "run.py")]]
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")
    failed = []
    for part in parts:
        name = part[-1].removeprefix(str(ROOT) + os.sep)
        print(f"== {name}", flush=True)
        if subprocess.run([sys.executable, *part], cwd=ROOT, env=env).returncode:
            failed.append(name)
    print(f"crt-ep: ok {len(parts) - len(failed)}, fail {len(failed)}" + "".join(f"\n  FAIL {name}" for name in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
