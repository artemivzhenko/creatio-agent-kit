"""A C# file in words."""

from __future__ import annotations

from collections import Counter

from crt_ep.domain.csharp.outline import Outline, Type, members, operations


def summary(source: Outline) -> str:
    if not source.text.strip():
        return "empty file"
    roles = Counter(t.role for t in source.types)
    methods = sum(1 for m in members(source) if m.kind in ("method", "constructor"))
    parts = [f"{n} {role}" if n > 1 else role for role, n in roles.items()]
    return f"{', '.join(parts) or 'no types'}; {methods} methods, {source.text.count(chr(10)) + 1} lines"


def summary_of_unreadable(reason: str) -> str:
    return f"unreadable: {reason}"


def describe(name: str, source: Outline, caption: str | None = None) -> str:
    """`caption` for a source code schema; a plain file has none."""
    regions = source.regions
    lines = [_head(name, summary(source), caption), f"  namespace {', '.join(source.namespaces) or '(none)'}; usings: {len(source.usings)}"
             + (f"; regions: {len(regions)}" if regions else "")]
    for t in source.types:
        lines.append("  " + type_line(t))
        if t.kind == "enum":
            lines.append("      values: " + ", ".join(m.name for m in t.members))
            continue
        lines += [f"      {m.kind:<11} {_attributes(m.attributes)}{m.signature}  ({m.line})" for m in t.members]
    if labels := sorted({label for _, label, _ in operations(source)}):
        lines.append("  operations: " + ", ".join(labels) + "  (ask 'operations' for lines)")
    return "\n".join(lines)


def describe_unreadable(name: str, reason: str, caption: str | None = None) -> str:
    return _head(name, summary_of_unreadable(reason), caption) + "\n  namespace (none); usings: 0"


def type_line(t: Type) -> str:
    bases = f" : {', '.join(t.bases)}" if t.bases else ""
    modifiers = " ".join([*t.modifiers, ""])
    return f"{'  ' * t.depth}{_attributes(t.attributes)}{modifiers}{t.kind} {t.name}{bases}  - {t.role}, {len(t.members)} members, lines {t.line}-{t.end}"


def _head(name: str, words: str, caption: str | None) -> str:
    return f"{name}: " + ("C# file" if caption is None else f"{caption!r}  source code schema") + f", {words}"


def _attributes(names: list[str]) -> str:
    return "".join(f"[{name}] " for name in names)
