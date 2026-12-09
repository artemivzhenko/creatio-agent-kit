"""Byte-level comparison of two package folders, and the runner for the kit's own tools.

    byte_compare(sent, back, items) -> "same" | "differs (<file>: <how>; ..)"   (items: schema names, `Data/<N>`, `SqlScripts/<N>`)
    tool("describe/describe.py", "diff", ...) -> the tool's stdout+stderr as text

Shared by `certify/certify.py` (the record step) and `dev/measure/roundtrip.py`: the kit never imports from the kitchen."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
DATE_LINE = re.compile(rb'^\s*"ModifiedOnUtc":.*$', re.M)


def run(args: list, cwd: Path | None = None, check: bool = True) -> str:
    """Run a command; stdout+stderr as text. A failure with check raises with the tail of the output."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, env=env)
    out = (p.stdout + p.stderr).decode("utf-8", errors="replace")
    if check and p.returncode:
        raise RuntimeError(f"{' '.join(str(a) for a in args[:4])} ... exit {p.returncode}: {out.strip()[-600:]}")
    return out


def tool(*args, check: bool = True) -> str:
    return run([sys.executable, TOOLS / args[0], *args[1:]], check=check)


def files_of(pkg: Path, item: str) -> dict[str, bytes]:
    """Every file of one item, keyed by its path in the package: the schema folder and its Resources, or the Data / SqlScripts folder."""
    if item.startswith(("Data/", "SqlScripts/")):
        roots = [pkg / item]
    else:
        roots = [pkg / "Schemas" / item] + sorted((pkg / "Resources").glob(f"{item}.*")) if (pkg / "Resources").is_dir() else [pkg / "Schemas" / item]
    out = {}
    for root in roots:
        for f in sorted(root.rglob("*")) if root.is_dir() else []:
            if f.is_file():
                out[f.relative_to(pkg).as_posix()] = f.read_bytes()
    return out


def byte_compare(sent: Path, back: Path, items: list[str]) -> str:
    """`same`, or `differs (<file>: <how>; ..)`; a file equal once the ModifiedOnUtc lines are dropped is `dates only`."""
    notes = []
    for item in items:
        a, b = files_of(sent, item), files_of(back, item)
        if not a:
            notes.append(f"{item}: not built")
        for path in sorted(set(a) | set(b), key=str.lower):
            name = path.split("/", 1)[-1]
            if path not in b:
                notes.append(f"{name}: not read back")
            elif path not in a:
                notes.append(f"{name}: added by the site")
            elif a[path] != b[path]:
                notes.append(f"{name}: {_how(a[path], b[path])}")
    return "same" if not notes else f"differs ({'; '.join(notes)})"


def _how(a: bytes, b: bytes) -> str:
    if DATE_LINE.sub(b"", a) == DATE_LINE.sub(b"", b):
        return "dates only"
    if a.replace(b"\r\n", b"\n") == b.replace(b"\r\n", b"\n"):
        return "line ends only"
    if a.lstrip(b"\xef\xbb\xbf") == b.lstrip(b"\xef\xbb\xbf"):
        return "BOM only"
    try:
        ja, jb = json.loads(a.decode("utf-8-sig")), json.loads(b.decode("utf-8-sig"))
        if ja == jb:
            return "JSON layout only"
        if _sorted(ja) == _sorted(jb):
            return "list order only"
    except ValueError:
        pass
    la, lb = a.decode("utf-8-sig", "replace").splitlines(), b.decode("utf-8-sig", "replace").splitlines()
    first = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
    return f"content from line {first + 1} ({len(la)} -> {len(lb)} lines)"


def _sorted(value):
    """JSON with every list sorted: equal when two files differ only in the order of their entries."""
    if isinstance(value, dict):
        return {k: _sorted(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((_sorted(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value
