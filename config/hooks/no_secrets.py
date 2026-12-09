#!/usr/bin/env python3
"""No secrets in repository content: a check over files, staged files and package folders.

Flags a credential shape: a private key block, a token with a well-known prefix, a JWT, a URL with a user and a password,
and a `password` / `secret` / `token` / `api key` key whose value is a real-looking literal (JSON, YAML, `.env`, INI,
PowerShell, Python, C#). A placeholder passes: `<password>`, `***`, `${PASSWORD}`, `changeme`, `example`, `Usr...`, a
value that is code (`args.password`, `os.environ[...]`) and a value shorter than six characters.

Check (arguments: files or folders; none = the whole kit):  python config/hooks/no_secrets.py [<path>...]
Prints `path:line: <kind>` per hit and never the value; exit 1 on any hit. `scan(name, text)` is the same rule over one
text (the precommit check reads staged content through it).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", "bin", "obj", ".creatio-index", ".private"}
EXEMPT = ("feedback/", "/facts/", "/workspace/", "/tests/", "/fixtures/")  # a test plants a secret on purpose
TEXT = {".md", ".py", ".cs", ".js", ".ts", ".json", ".txt", ".sql", ".xml", ".yml", ".yaml", ".act", ".toml", ".ps1", ".sh",
        ".csproj", ".html", ".ini", ".cfg", ".config", ".env", ".toon", ".lock"}
BARE = {".env", ".gitignore"}
LOOSE = {".env", ".yml", ".yaml", ".ini", ".cfg", ".toml", ".txt", ".md", ".config"}  # a bare `key=value` is a literal here

SHAPES = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}"
                         r"|sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}|glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{36,}"
                         r"|pypi-[A-Za-z0-9_-]{50,})")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
]
URL = re.compile(r"\b[a-z][a-z0-9+.-]*://([^/\s:@'\"<>]+):([^/\s@'\"<>]+)@", re.I)
KEY = re.compile(r"""(?ix)
    (?P<key>[\w$.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key))
    ["']?\s*(?::|=|:=)\s*
    (?:(?P<q>["'])(?P<quoted>[^"'\r\n]*)(?P=q)|(?P<bare>[^\s"',;#]+))""")
PLACEHOLDER = re.compile(r"(?i)^(?:<.*>|\*+|x+|\.+|-+|_+|\$.*|\{.*\}|%.*%|\[.*\]|.*\$\{.*|.*\{\{.*|"
                         r"(?:change|replace|put|your|my|some|the|an?|test|dummy|fake|sample|example|placeholder|redacted|secret|pass|password|token|none|null|"
                         r"true|false|default|postgres|admin|root|guest|usr|supervisor|demo|todo|tbd|empty|hidden)[\w-]*|\w*(?:changeme|placeholder|example|redacted)\w*)$")
UUID = re.compile(r"(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
CODE = re.compile(r"[()\[\]]|^\w+(?:\.\w+)+$|^\w+(?:::|->)\w+|^(?:args|self|os|env|config|params?|options|opts|settings|project|data|row|item|result|env)\b", re.I)
FRAMEWORK_PASSWORD = re.compile(r'"Password"\s*:\s*"((?:[^"\\]|\\.)*)"', re.I)
KEY_SKIP = re.compile(r"(?i)(?:tokens?|secrets?)(?:s|_count|count|type|name|size|limit|budget|field|id|kind|usage|stats?|cost|saved|bucket|stream|line|length)$|"
                      r"public\w*token|(?:max|min|input|output|cache|total|prompt|completion|next|page|paging|continuation|csrf|bpmcsrf|xsrf)[_-]?token|"
                      r"(?:has|is|no|use|with|show|hide|need|requires?|read|can|may)[_-]?(?:password|secret|token|api[_-]?key)|"
                      r"password[_-]?(?:policy|length|min|max|hash|salt|reset|required|field|column|expir\w*|history|complexity|prompt|label)")


def literal(text: str) -> bool:
    """A real-looking secret value: six or more characters, no spaces, not a placeholder, not code."""
    text = text.strip()
    return len(text) >= 6 and " " not in text and not UUID.match(text) and not PLACEHOLDER.match(text) and not CODE.search(text)


def scan(name: str, text: str) -> list[tuple[int, str]]:
    """`(line, kind)` for every credential shape in `text` of the file `name`."""
    loose = Path(name).suffix.lower() in LOOSE or Path(name).name in BARE
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        if len(line) > 4000:  # minified or embedded data, not a configuration line
            continue
        kinds = [kind for kind, shape in SHAPES if shape.search(line)]
        if Path(name).name == "creatio.env.config.json" and any(
            m.group(1) not in ("", "@file") for m in FRAMEWORK_PASSWORD.finditer(line)
        ):
            kinds.append("inline framework password")
        kinds += ["url with a password" for m in URL.finditer(line) if literal(m.group(2))][:1]
        for m in KEY.finditer(line) if not kinds else []:
            value = m.group("quoted") if m.group("q") else m.group("bare")
            if KEY_SKIP.search(m.group("key")) or (not m.group("q") and not loose) or not literal(value or ""):
                continue
            kinds.append(f"value of {m.group('key')}")
            break
        found += [(n, k) for k in dict.fromkeys(kinds)]
    return found


def scannable(path: str) -> bool:
    p = Path(path)
    return (p.suffix.lower() in TEXT or p.name in BARE) and not p.name.startswith("test_") and not any(e in "/" + p.as_posix() for e in EXEMPT)


def files_of(arg: str) -> list[Path]:
    """The file itself, or the files of a folder: for a git work tree the tracked and untracked-not-ignored ones (a gitignored
    local file may hold a real password; it never reaches git), else every file."""
    root = Path(arg)
    if root.is_file():
        return [root]
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True)
    if listed.returncode == 0 and listed.stdout:
        return [root / p for p in listed.stdout.decode("utf-8", "replace").split("\0") if p and (root / p).is_file()
                and not SKIP_DIRS & set(Path(p).parts)]
    return [f for f in root.rglob("*") if f.is_file() and not SKIP_DIRS & set(f.relative_to(root).parts)]


def check(paths: list[str]) -> list[str]:
    """`path:line: kind` for every hit in the text files under `paths`."""
    out = []
    for arg in paths:
        for f in files_of(arg):
            if not scannable(str(f)):
                continue
            try:
                text = f.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            out += [f"{f}:{n}: {kind}" for n, kind in scan(f.name, text)]
    return out


def main(argv: list[str]) -> int:
    found = check(argv or [str(ROOT)])
    print("\n".join(found) if found else "no secrets found")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
