"""Which name means which item, over all packages of the workspace."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from crt_ep.domain.csharp.type_places import declared_type_names, is_type_place
from crt_ep.domain.schema.identity import Identity, is_uid, logical_uid
from crt_ep.domain.schema.names import folded
from crt_ep.domain.schema.references import surest
from crt_ep.shared.text import mask

from .inputs import Reading

# UIds and Latin names, as the current tree finds them, so an object with a Cyrillic name has no users by text.
TOKEN_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[A-Za-z_][A-Za-z0-9_]{2,}")  # GUID first: one may start with a letter


@dataclass(frozen=True)
class Symbols:
    """`names`: {folded name or UId: item}. `spellings`: {folded name: exact spellings of C# file types declared in one file only}."""
    names: dict[str, str]
    spellings: dict[str, tuple[str, ...]]


def symbols(reading: Reading, schemas: Mapping[str, Identity]) -> Symbols:
    """{name as names are compared, or UId in lower case: item}, with the exact spellings of C# file types declared in one file only.
    Only what the look has is there. Of two the later one wins, but a C# type never takes a name that is there; a file that cannot be read has no types."""
    names: dict[str, str] = {}
    spellings: dict[str, tuple[str, ...]] = {}
    for schema in schemas.values():
        names[folded(schema.name)] = schema.name
        names[schema.uid.lower()] = schema.name
        names[logical_uid(schema)] = schema.name  # a lookup points at the base UId of a replacing schema
    nodes = [node for folder in reading.look.folders for node in reading.look.snapshot(folder)]
    names |= {folded(node.name): node.name for node in nodes if node.collection == "SqlScripts"}
    for node in nodes:
        if node.collection == "Files":  # a plain C# file is referred to by the types it declares
            try:
                file = reading.text(node.package, node.name)
            except OSError:
                continue
            if file.refused:
                continue
            by_key: dict[str, list[str]] = {}
            for raw in declared_type_names(file.text):
                by_key.setdefault(folded(raw), []).append(raw)
            for key, raw_names in by_key.items():
                if key not in names:
                    names[key] = node.name
                    spellings[key] = tuple(raw_names)
                elif key in spellings:  # a second C# file declares the same name: ambiguous, never confirmed as `type`
                    spellings.pop(key)
    return Symbols(names, spellings)


def _by_key(targets: Mapping[str, tuple[set[str], tuple[str, ...]]]) -> tuple[dict[str, list[str]], str]:
    by_key: dict[str, list[str]] = {}
    for target, (keys, _) in targets.items():
        for key in keys:
            by_key.setdefault(key, []).append(target)
    return by_key, "|".join(re.escape(w) for w in sorted(by_key, key=len, reverse=True))


def _classify_in_text(path: str, text: str, targets: Mapping[str, tuple[set[str], tuple[str, ...]]]) -> dict[str, str]:
    """Reason for each already-matched target in one file (`.json` is `literal`, `.cs` is masked, `.js` checks quotes without masking, the rest is `text`)."""
    name = path.rsplit("/", 1)[-1]
    ext = name.rsplit(".", 1)[1].lower() if "." in name else ""
    if ext == "json":
        return dict.fromkeys(targets, "literal")
    if ext == "cs":
        return _code_reasons(text, mask(text), targets)
    if ext == "js":
        return _js_reasons(text, targets)
    return dict.fromkeys(targets, "text")


def _js_reasons(text: str, targets: Mapping[str, tuple[set[str], tuple[str, ...]]]) -> dict[str, str]:
    """In `.js`, a name between two quotes of one kind (`"X"`, `'X'`, `` `X` ``) is `literal`, any other place is `text`
    (not masked: a comment with quotes around the name is also called `literal`, since both are uncertain)."""
    by_key, alt = _by_key(targets)
    found = dict.fromkeys(targets, "text")
    for match in re.finditer(r'(["\'`])(' + alt + r")\1", text, re.ASCII | re.IGNORECASE):
        for target in by_key[match.group(2).lower()]:
            found[target] = "literal"
    return found


def _code_reasons(text: str, masked: str, targets: Mapping[str, tuple[set[str], tuple[str, ...]]]) -> dict[str, str]:
    """In `.cs`, whether each match lies in a string (nearest non-blank char before it in `masked` is a quote; a comment right after a string
    is also called `literal` since both are uncertain) or in a C# type position. Tracks the last non-blank char in one forward pass."""
    by_key, alt = _by_key(targets)
    exact_map = {target: frozenset(exacts) for target, (_, exacts) in targets.items()}
    pattern = re.compile(r"\b(?:" + alt + r")\b", re.ASCII | re.IGNORECASE)
    found = dict.fromkeys(targets, "text")
    last_pos, last_ch = 0, ""
    for match in pattern.finditer(text):
        start, end = match.span()
        token = match.group(0)
        in_code = masked[start:end] == token
        if not in_code:
            chunk = masked[last_pos:start].rstrip(" \t\r\n")
            if chunk:
                last_ch = chunk[-1]
            last_pos = start
        in_lit = (not in_code) and last_ch in ('"', "'", "`")
        for target in by_key[token.lower()]:
            if in_lit:
                found[target] = surest(found[target], "literal")
            elif in_code and found[target] != "type" and token in exact_map[target] and is_type_place(masked, start, end):
                found[target] = "type"
    return found


def mentioned(
    texts: Iterable[tuple[str, str]],
    names: Mapping[str, str],
    spellings: Mapping[str, Iterable[str]],
    own: str,
    deps: Iterable[str] = (),
) -> dict[str, str]:
    """{item: surest reason} named in `texts` (`(path, text)` pairs), itself excluded, also when another item spells its name otherwise.
    Finds names first and inspects only texts that mention a target not already confirmed by `uid` or `metadata`."""
    own_key = folded(own)
    dep_keys = {folded(name) for name in deps}
    reasons: dict[str, str] = {}
    for path, text in texts:
        in_file: dict[str, set[str]] = {}
        for token in set(TOKEN_RE.findall(text)):
            key = folded(token)
            target = names.get(key)
            if not target or folded(target) == own_key:
                continue
            if is_uid(token):
                reasons[target] = "uid"
            else:
                in_file.setdefault(target, set()).add(key)
        pending: dict[str, tuple[set[str], tuple[str, ...]]] = {}
        for target, keys in in_file.items():
            if reasons.get(target) == "uid":
                continue
            if folded(target) in dep_keys:
                reasons[target] = "metadata"
                continue
            exact = tuple(sorted({word for k in keys for word in spellings.get(k, (target,))}))
            pending[target] = (keys, exact)
        if pending:
            for target, reason in _classify_in_text(path, text, pending).items():
                reasons[target] = surest(reasons[target], reason) if target in reasons else reason
    return {name: reasons[name] for name in sorted(reasons)}
