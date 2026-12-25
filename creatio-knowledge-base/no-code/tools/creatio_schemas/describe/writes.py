"""S33-T02: three questions over the workspace's text, answered without grep over `metadata.json`.

    find_in_processes(path, pattern)  - the decoded text of every process: script lines, flow conditions, element filters (a lookup
                                        GUID shown with its caption when the index has it), set values, parameters
    who_sets(path, "Entity.Column [= value]") - the places that write a column: process steps and scripts, C# (Files/cs, source
                                        schemas), client pages, SQL scripts
    who_reads_message(path, "sender") - the publishers (`PostMessage*` naming the sender) and subscribers (`ServerChannel` handlers
                                        with a `Header.Sender` check naming it)

`<Package> / <Process> / <Element> [<type>] / <where>: <text>`; case-blind, a regex when the pattern parses as one. Read-only.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from ..files import read_text
from ..process import ProcessSchema, short_type
from ..process.schema import RECORD_VALUES, USER_TASK_BY_UID
from ..workspace import Workspace
from .core import DEFAULT_LIMIT, QueryError, cut
from .index import UNREADABLE, _unknown_schemas, _unreadable_line, _unreadable_lookups, packages_of

_WORKSPACES: dict = {}  # per call: one Workspace per root, shared by every process opened in it


def _processes(package: Path, skipped: dict | None = None, *, lookup_rows: bool = False) -> list[str]:
    """The process names of a package, from the workspace's descriptor scan (one read per root, cached across calls)."""
    key = str(package.parent)
    if key not in _WORKSPACES:  # not setdefault: its argument would stat every package folder again for every package
        _WORKSPACES[key] = Workspace(package)
    ws = _WORKSPACES[key]
    if skipped is not None:
        skipped.update(_unknown_schemas(ws, [package]))
        if lookup_rows:
            skipped.update(_unreadable_lookups(package))
    return sorted(s["name"] for s in ws.schemas if s["manager"] == "ProcessSchemaManager" and s["dir"].parent.parent.name == package.name)


def process_units(ps: ProcessSchema, skipped: dict | None = None):
    """(element, type, where, text) for every piece of text a process holds."""
    if skipped is None:
        skipped = {}
    item = f"{ps.package.name}/{ps.name}"
    for p in ps.params:
        if p.get("L8"):
            yield "(parameter)", "Parameter", p["A2"], ps.workspace.captioned(ps.describe_value(p["L8"]))
    by_uid = {e["UId"]: e["A2"] for e in ps.elements}
    for e in ps.nodes():
        cls = short_type(e)
        kind = USER_TASK_BY_UID.get(e.get("J6"), e.get("J6", "?")) if cls == "ProcessSchemaUserTask" else cls.replace("ProcessSchema", "")
        values_param = (RECORD_VALUES.get(e.get("J6")) or ("",))[0]
        for p in ps.element_params(e) if cls != "ProcessSchemaSubProcess" else []:
            if not p.get("L8"):
                continue
            if p["A2"] == values_param and (p["L8"] or {}).get("GS2"):
                try:
                    for col, val in ps.record_values(e):
                        yield e["A2"], kind, "set value", f"{col} = {ps.workspace.captioned(val)}"
                    continue
                except UNREADABLE:
                    skipped[item] = "process"
            if p["A2"] == "DataSourceFilters":
                try:
                    text = ps.describe_filter(e) or ""
                    if text.startswith("(unreadable filter:"):
                        skipped[item] = "process"
                    yield e["A2"], kind, "filter", text
                except UNREADABLE:
                    skipped[item] = "process"
                continue
            yield e["A2"], kind, f"parameter {p['A2']}", ps.workspace.captioned(ps.describe_value(p["L8"]))
        if cls == "ProcessSchemaScriptTask":
            for n, line in enumerate((e.get("CH1") or "").splitlines(), 1):
                yield e["A2"], kind, f"script line {n}", line.strip()
        if cls == "ProcessSchemaFormulaTask" and e.get("CH1"):
            yield e["A2"], kind, "formula", ps.expressions.decode(e["CH1"])
    for f in ps.flows():
        if f.get("CI3") not in (None, "null", ""):
            yield f["A2"], "Flow", f"condition {by_uid.get(f.get('CI1'), '?')} -> {by_uid.get(f.get('CI2'), '?')}", ps.expressions.decode(f["CI3"])


def _open(package: Path, name: str) -> ProcessSchema:
    ps = ProcessSchema(package, name)
    ps._workspace = _WORKSPACES[str(package.parent)]  # shared: the lookup rows (every binding of every package) are read once, on the first caption
    return ps


def _regex(pattern: str) -> re.Pattern:
    try:
        return re.compile(pattern, re.I)
    except re.error:
        return re.compile(re.escape(pattern), re.I)


def find_in_processes(path: Path | str, pattern: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    _WORKSPACES.clear()
    if not pattern.strip():
        raise QueryError("give the text or regex to look for")
    rx, hits = _regex(pattern), []
    skipped = {}
    for package in packages_of(path):
        for name in _processes(package, skipped, lookup_rows=True):
            try:
                ps = _open(package, name)
                for element, kind, where, text in process_units(ps, skipped):
                    if rx.search(text) or rx.search(element):
                        hits.append(f"{package.name} / {name} / {element} [{kind}] / {where}: {text[:200]}")
            except UNREADABLE as exc:
                skipped[f"{package.name}/{name}"] = "process"
                if rx.search(name):
                    hits.append(f"{package.name} / {name} (unreadable: {exc})")
    absence = f"/{pattern}/ not found in what could be read" if skipped else f"no process text matches /{pattern}/"
    return "\n".join((cut(hits, limit, offset=offset) if hits else [absence]) + _unreadable_line(skipped=skipped, question="processes"))


# -- who sets a column ----------------------------------------------------------------- #

def _files(package: Path, kinds: tuple[str, ...]):
    for sub, exts in (("Files", (".cs",)), ("Schemas", (".cs", ".js")), ("SqlScripts", (".sql",)), ("Data", ())):
        base = package / sub
        for root, _, names in os.walk(base) if base.is_dir() else []:
            for n in sorted(names):
                ext = Path(n).suffix.lower()
                if ext in exts and (ext, sub) in kinds:
                    yield Path(root) / n


def _lines(path: Path, package: Path, skipped: dict) -> list[str]:
    try:
        return read_text(path)[0].splitlines()
    except UNREADABLE:
        skipped[f"{package.name}/{path.relative_to(package).as_posix()}"] = {".cs": "csharp", ".js": "page", ".sql": "sql"}[path.suffix.lower()]
        return []


def who_sets(path: Path | str, target: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    _WORKSPACES.clear()
    m = re.fullmatch(r"\s*(\w+)\.(\w+)\s*(?:=\s*(.+?))?\s*", target or "")
    if not m:
        raise QueryError('give "<Entity>.<Column>" or "<Entity>.<Column> = <value>"')
    entity, column, value = m.groups()
    word_col, word_ent = re.compile(rf"\b{re.escape(column)}\b"), re.compile(rf"\b{re.escape(entity)}\b")
    setter = re.compile(rf"(?:SetColumnValue|\.Set)\(\s*\"{re.escape(column)}\"|\[\"{re.escape(column)}\"\]\s*=(?!=)")
    client = re.compile(rf"this\.set\(\s*[\"']{re.escape(column)}[\"']|\$context\.{re.escape(column)}\s*=(?!=)|\[[\"']{re.escape(column)}[\"']\]\s*=(?!=)")
    kinds = {(".cs", "Files"): ("C#", setter, True), (".cs", "Schemas"): ("C#", setter, True), (".js", "Schemas"): ("client", client, False),
             (".sql", "SqlScripts"): ("sql", word_col, True)}  # (label, pattern, the entity must be named in the file) by file kind
    hits = []
    skipped = {}
    for package in packages_of(path):
        for name in _processes(package, skipped):
            try:
                ps = _open(package, name)
                for e in ps.nodes():
                    cls = short_type(e)
                    if cls == "ProcessSchemaUserTask" and e.get("J6") in RECORD_VALUES:
                        try:
                            uid = (ps.element_param(e, RECORD_VALUES[e["J6"]][1]).get("L8") or {}).get("GS2")
                            if ps.workspace.name_of(uid) == entity:  # the name alone: the entity's columns are read for a match only
                                for col, val in ps.record_values(e):
                                    if col == column and (value is None or value.lower() in val.lower()):
                                        try:
                                            shown = ps.workspace.captioned(val)
                                        except UNREADABLE:  # the caption is decoration: a broken binding hides no writer
                                            shown = val
                                        hits.append(f"process  {package.name} / {name} / {e['A2']} [{USER_TASK_BY_UID.get(e.get('J6'), '?')}]: {col} = {shown}")
                        except UNREADABLE:
                            skipped[f"{package.name}/{name}"] = "process"
                    elif cls == "ProcessSchemaScriptTask":
                        for n, line in enumerate((e.get("CH1") or "").splitlines(), 1):
                            if setter.search(line) and (value is None or value.lower() in line.lower()):
                                hits.append(f"script   {package.name} / {name} / {e['A2']} line {n}: {line.strip()[:160]}")
            except UNREADABLE:
                skipped[f"{package.name}/{name}"] = "process"
        for f in _files(package, tuple(kinds)):  # one walk per package
            label, pattern, entity_needed = kinds[(f.suffix.lower(), f.relative_to(package).parts[0])]
            lines = _lines(f, package, skipped)
            text = "\n".join(lines)
            if entity_needed and not word_ent.search(text):
                continue
            if label == "sql" and not re.search(r"\b(update|insert)\b", text, re.I):
                continue
            for n, line in enumerate(lines, 1):
                if pattern.search(line) and (value is None or value.lower() in line.lower()):
                    hits.append(f"{label:<8} {package.name} / {f.relative_to(package).as_posix()}:{n}: {line.strip()[:160]}")
    absence = f"{target} writer not found in what could be read" if skipped else f"nothing sets {entity}.{column}" + (f" = {value}" if value else "") + " (processes, C#, pages, SQL scripts)"
    return "\n".join((cut(hits, limit, offset=offset) if hits else [absence]) + _unreadable_line(skipped=skipped, question="writers"))


# -- who reads a message ----------------------------------------------------------------- #

def who_reads_message(path: Path | str, sender: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    sender = (sender or "").strip().strip("\"'")
    if not sender:
        raise QueryError("give the message sender, as the code writes it")
    quoted = re.compile(rf"[\"']{re.escape(sender)}[\"']")
    publish = re.compile(r"PostMessage\w*\s*\(")
    subscribe = re.compile(r"ServerChannel\.on|Header\.Sender|\.Header\b.*Sender", re.I)
    hits = []
    skipped = {}
    for package in packages_of(path):
        for f in _files(package, ((".cs", "Files"), (".cs", "Schemas"), (".js", "Schemas"))):
            lines = _lines(f, package, skipped)
            rel = f"{package.name} / {f.relative_to(package).as_posix()}"
            has_sub = any(subscribe.search(x) for x in lines)
            for n, line in enumerate(lines, 1):
                if f.suffix == ".cs" and publish.search(line) and quoted.search(" ".join(lines[n - 1:n + 3])):
                    hits.append(f"publish   {rel}:{n}: {line.strip()[:160]}")
                elif has_sub and quoted.search(line) and not publish.search(line):
                    hits.append(f"subscribe {rel}:{n}: {line.strip()[:160]}")
    absence = f"{sender} publisher or subscriber not found in what could be read" if skipped else f'no publisher or subscriber of the sender "{sender}"'
    return "\n".join((cut(hits, limit, offset=offset) if hits else [absence]) + _unreadable_line(skipped=skipped))
