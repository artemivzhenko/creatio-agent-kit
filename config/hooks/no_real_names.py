#!/usr/bin/env python3
"""No real names in repository content: a PreToolUse hook for Write / Edit / MultiEdit, and a check over files.

The names themselves (clients, environments, packages, prefixes, servers) are not in the repository: they are regexes,
one per line, in a private file outside it - `NO_REAL_NAMES_FILE` in the environment, else the first
`.private/real-names.txt` in a folder above the kit. A line starting with `#` is a comment.

Hook (stdin: the hook input JSON): a Write, Edit or MultiEdit under the kit whose new text or file name matches a line
is denied with the matches. `feedback/`, `*/workspace/` and `.private/` pass. Without the private file the hook allows
(it never blocks on its own failure); the check does not.

Check (arguments: files or folders):  python config/hooks/no_real_names.py <path>...
Prints `path:line: <match>` per hit, exit 1 on any hit, exit 2 without the private file. Run it over everything you
changed before you hand the work over.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the kit (config/hooks/ is two levels down)
DEFAULT_FILE = next((p / ".private" / "real-names.txt" for p in ROOT.parents if (p / ".private" / "real-names.txt").is_file()),
                    ROOT.parent / ".private" / "real-names.txt")  # the first one above the kit
EXEMPT = ("feedback/", "/facts/", "/workspace/", ".private/")
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", "bin", "obj", ".creatio-index"}
TEXT = {".md", ".py", ".cs", ".js", ".ts", ".json", ".txt", ".sql", ".xml", ".yml", ".yaml", ".act", ".toml", ".ps1", ".toon",
        ".sh", ".csproj", ".html", ".css", ".drawio", ".ini", ".cfg", ".resx", ".less"}
BARE = {".gitignore", "LICENSE"}  # extension-less text files the check reads too


def patterns(path: Path | None = None) -> list[re.Pattern] | None:
    """The denylist, or None when the private file is missing."""
    path = path or Path(os.environ.get("NO_REAL_NAMES_FILE") or DEFAULT_FILE)
    if not path.is_file():
        return None
    lines = [l.strip() for l in path.read_text(encoding="utf-8-sig").splitlines()]
    return [re.compile(l) for l in lines if l and not l.startswith("#")]


def hits(text: str, pats: list[re.Pattern]) -> list[str]:
    found = []
    # the second pass reads a name written as a regex: `\.` is `.`, `\b` is a boundary
    for t in (text, re.sub(r"\\(.)", lambda m: " " if m.group(1) == "b" else m.group(1), text)):
        for p in pats:
            found += [m.group(0) for m in p.finditer(t)]
    return sorted(set(found))


def exempt(path: str) -> bool:
    p = path.replace("\\", "/")
    return any(e in p for e in EXEMPT)


def decide(data: dict, pats: list[re.Pattern] | None = None) -> str | None:
    """The deny reason for a hook input, or None."""
    tool, inp = data.get("tool_name"), data.get("tool_input") or {}
    if tool not in ("Write", "Edit", "MultiEdit"):
        return None
    path = str(inp.get("file_path") or "")
    if not path or exempt(path) or ROOT not in Path(path).resolve().parents:
        return None
    pats = pats if pats is not None else patterns()
    if pats is None:
        return None
    texts = [Path(path).name, str(inp.get("content") or ""), str(inp.get("new_string") or "")]
    texts += [str(e.get("new_string") or "") for e in inp.get("edits") or [] if isinstance(e, dict)]
    found = hits("\n".join(texts), pats)
    if not found:
        return None
    return (f"no real names in repository content: {', '.join(found)} in {Path(path).name}. "
            "Use the placeholders of AGENTS.md (UsrOrder, UsrPkg, dev, 'the test site', 'the client package'); "
            "a real name belongs in the commands you run, never in a file you write.")


def check(paths: list[str], pats: list[re.Pattern]) -> list[str]:
    """`path:line: match` for every hit in the text files under `paths`."""
    out = []
    for arg in paths:
        root = Path(arg)
        files = [root] if root.is_file() else [f for f in root.rglob("*") if f.is_file() and not SKIP_DIRS & set(f.parts)]
        for f in files:
            if (f.suffix.lower() not in TEXT and f.name not in BARE) or exempt(str(f)):
                continue
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            name_hits = hits(f.name, pats)
            if name_hits:
                out.append(f"{f}: file name: {', '.join(name_hits)}")
            for n, line in enumerate(lines, 1):
                h = hits(line, pats)
                if h:
                    out.append(f"{f}:{n}: {', '.join(h)}")
    return out


def main(argv: list[str]) -> int:
    if argv:
        pats = patterns()
        if pats is None:
            print(f"no private name list: {os.environ.get('NO_REAL_NAMES_FILE') or DEFAULT_FILE} (one regex per line)")
            return 2
        found = check(argv, pats)
        print("\n".join(found) if found else "no real names found")
        return 1 if found else 0
    try:
        reason = decide(json.load(sys.stdin))
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
