#!/usr/bin/env python3
"""PreToolUse hook for Read and Grep: describe before reading a package schema file (S30-T02).

A Read of a file under packages/<P>/Schemas/, SqlScripts/ or Data/, or of a Files/cs file over 50 KB, and a Grep
over those folders (or over a whole package without a glob), are denied with the describe call that answers instead.
They pass: a descriptor.json under 4 KB, a .cs under 50 KB, resources (packages/<P>/Resources), every file outside
packages/, and a Read with a `limit` of at most 200 lines (the window after find_text named the line). The store
`.creatio-index/index.sqlite` is never read raw (S26-T03): a Read or Grep under `.creatio-index/` is denied with the tools
that answer from it.
Bypass for a session: DESCRIBE_FIRST=off in the environment Claude Code starts with.

stdin: the hook input JSON; stdout: a deny decision, or nothing (allowed). Any error of the hook itself allows.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2] / "creatio-knowledge-base" / "no-code" / "tools"
SMALL_DESCRIPTOR = 4 * 1024
SMALL_CS = 50 * 1024
WINDOW = 200
INBOX = "a topic that does not answer is a line for tasks/INBOX.md"
ITEM_RE = re.compile(r"^(?P<pkg>.*/packages/[^/]+)/(?P<folder>Schemas|SqlScripts|Data)(?:/(?P<item>[^/]+))?(?:/.*)?$", re.I)
PACKAGE_RE = re.compile(r"^(?P<pkg>.*/packages(?:/[^/]+)?)/?$", re.I)
INDEX_RE = re.compile(r"(^|/)\.creatio-index(/|$)", re.I)
INDEX_HINT = ("the index is read through the describe tools, never raw: find_schema / describe_package / find_text / resolve_caption"
              " for what it holds, index_workspace(path, stats=True) for its size, rows and build times")
CS_RE = re.compile(r"^(?P<pkg>.*/packages/[^/]+)/(?P<rel>Files/cs/.+\.cs)$", re.I)


def _norm(path: str, cwd: str) -> str:
    p = Path(path)
    if not p.is_absolute():
        p = Path(cwd or ".") / p
    return str(p).replace("\\", "/")


def _size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return -1


def _topics(package: str, item: str) -> tuple[str, list[str]]:
    """(kind, topics) of an item from the describe registry; ('?', []) when it cannot tell."""
    try:
        sys.path.insert(0, str(TOOLS))
        from creatio_schemas.describe.queries import COMMON
        from creatio_schemas.describe.registry import _descriptor, find_kind
        pkg = Path(package)
        try:
            desc = _descriptor(pkg, item) if (pkg / "Schemas" / item / "descriptor.json").is_file() else None
        except (OSError, ValueError, KeyError):
            desc = None
        kind = find_kind(pkg, item, desc)
        return (kind.name, sorted({**kind.topics, **COMMON})) if kind else ("?", [])
    except Exception:  # the hook never breaks a session: an unknown kind only shortens the hint
        return "?", []


def _read_hint(package: str, item: str) -> str:
    kind, topics = _topics(package, item)
    name = Path(package).name
    return (f"describe first: {name}/{item} ({kind}) - use describe_item(\"{package}\", \"{item}\", \"<topic>\")"
            + (f"; topics: {', '.join(topics)}" if topics else "; describe_item(..., \"topics\") lists them")
            + f". The summary: describe_schema(\"{package}\", \"{item}\"). A line of text: find_text(\"{package}\", \"<regex>\"),"
            f" then Read with offset and limit <= {WINDOW}. {INBOX}")


def _grep_hint(path: str, package: str | None, item: str | None, pattern: str) -> str:
    target = package or path
    out = f"describe first: grep the index, not the raw files - find_text(\"{target}\", {json.dumps(pattern)})" \
          f" (CLI: describe.py find-text {target} <regex> [--kind ...] [--context 1])"
    if package and item:
        kind, topics = _topics(package, item)
        if "find" in topics:
            out += f", or describe_item(\"{package}\", \"{item}\", \"find {pattern}\")"
    return out + f". {INBOX}"


def decide(data: dict) -> str | None:
    """The deny reason for a hook input, or None when the call passes."""
    if os.environ.get("DESCRIBE_FIRST", "").lower() == "off":
        return None
    tool, args, cwd = data.get("tool_name"), data.get("tool_input") or {}, data.get("cwd", "")
    target = args.get("file_path") if tool == "Read" else (args.get("path") or cwd or ".") if tool == "Grep" else None
    if target and INDEX_RE.search(_norm(target, cwd)):
        return INDEX_HINT
    if tool == "Read":
        if not args.get("file_path"):
            return None
        if args.get("limit") and int(args["limit"]) <= WINDOW:
            return None
        path = _norm(args["file_path"], cwd)
        m = CS_RE.match(path)
        if m:
            return _read_hint(m.group("pkg"), m.group("rel")) if _size(path) > SMALL_CS else None
        m = ITEM_RE.match(path)
        if not m or not m.group("item") or path.rstrip("/").endswith(m.group("item")):
            return None  # the folder itself, not a file of an item
        size, base = _size(path), path.rsplit("/", 1)[-1].lower()
        if (base == "descriptor.json" and 0 <= size < SMALL_DESCRIPTOR) or (base.endswith(".cs") and 0 <= size <= SMALL_CS):
            return None
        return _read_hint(m.group("pkg"), m.group("item"))
    if tool == "Grep":
        path = _norm(args.get("path") or cwd or ".", cwd)
        pattern = args.get("pattern", "")
        m = ITEM_RE.match(path)
        if m:
            return _grep_hint(path, m.group("pkg"), m.group("item"), pattern)
        m = PACKAGE_RE.match(path)
        if m and not args.get("glob") and not args.get("type"):  # a whole package or packages folder; a glob narrows it
            return _grep_hint(path.rstrip("/"), None, None, pattern)
    return None


def main() -> int:
    try:
        reason = decide(json.load(sys.stdin))
    except Exception:
        return 0
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
