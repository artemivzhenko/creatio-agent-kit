"""One item of a package becomes its entry. It knows neither the store nor what an entry looked like before."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from crt_ep.application.ports.files import Stats, Text, WorkspaceFiles
from crt_ep.application.ports.kinds import Kinds
from crt_ep.application.ports.store import Entry, Resources
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.references import SchemaEdge

from .symbols import mentioned

_SEARCHED = re.compile(r".*[^/]\.(?:json|cs|js|sql|less|css)", re.I | re.S)  # resource XML is captions, not references
_ITEM_RE = re.compile(r'<Item Name="([^"]*)"(?: [A-Za-z]+="[^"]*")*? Value="[^"]*" />')
MOST_KEYS = 40


def matched_again(files: WorkspaceFiles, node: NodeId, entry: Entry, names: dict[str, str]) -> Entry:
    """The entry of an item that did not change, after the names did: only what its texts refer to is found anew."""
    texts = _texts(files, node, filter(_SEARCHED.fullmatch, entry["files"]))
    return {**entry, "refs": mentioned((text.text for text in texts.values()), names, node.name)}


def build(files: WorkspaceFiles, kinds: Kinds, node: NodeId, stats: Stats, names: dict[str, str], culture: str, platform: str, declared: list[str] | None = None) -> Entry:
    """An item that cannot be read is an entry with its error; it never stops the build."""
    if node.collection == "Data":
        return _binding(files, kinds, node, stats, names, culture, platform)
    return _schema(files, kinds, node, stats, names, culture, platform, declared)


def _texts(files: WorkspaceFiles, node: NodeId, paths: Iterable[str]) -> dict[str, Text]:
    found = {}
    for path in paths:
        try:
            found[path] = files.text(node.package, path)
        except OSError:  # gone since the snapshot, or closed to us
            continue
    return found


def _schema(files: WorkspaceFiles, kinds: Kinds, node: NodeId, stats: Stats, names: dict[str, str], culture: str, platform: str, declared: list[str] | None = None) -> Entry:
    texts = _texts(files, node, filter(_SEARCHED.fullmatch, stats))
    entry: Entry = {"kind": "?", "caption": "", "summary": "", "parent": None, "files": stats, "refs": mentioned((text.text for text in texts.values()), names, node.name)}
    if node.collection == "Files":
        entry["types"] = list(declared or ())
    strings = files.resources(node)
    texts |= _texts(files, node, (path for _, path in strings or ()))
    item, _ = kinds.build_item(node, stats, culture, platform)
    entry |= {"kind": item.kind, "caption": item.caption, "summary": item.summary, "parent": item.parent}
    if item.summary.startswith("unreadable: "):  # a reader that answers instead of raising
        entry["error"] = item.summary[len("unreadable: "):]
    if not item.error and any(text.cp1251 for text in texts.values()):
        entry["summary"] += " (cp1251)"
    if item.edges is not None:
        entry["deps"] = [edge.as_dict() for edge in item.edges]
    if item.edges_error:
        entry["deps_error"] = item.edges_error
    entry |= item.captions
    if item.captions_error:
        entry["captions_error"] = item.captions_error
    if item.error:
        entry["error"] = item.error
        return _refuse(entry, stats, texts)
    entry["manager"] = item.manager
    try:
        if f"Schemas/{node.name}/descriptor.json" in stats and not item.manager:  # a schema needs one to be recognised
            entry["kind"] = "?"
            raise ValueError("descriptor.json: missing ManagerName")
        entry["uid"] = item.uid
        if strings is not None:
            entry["resources"] = _resources([(name, _readable(texts.get(path) or files.text(node.package, path))) for name, path in strings])
    except (ValueError, OSError) as error:
        entry["error"] = _said(error)
    return _refuse(entry, stats, texts)


def _resources(strings: list[tuple[str, str]]) -> Resources:
    cultures: dict[str, set[str]] = {}
    for culture, text in strings:
        cultures.setdefault(culture, set()).update(_ITEM_RE.findall(text))
    base = cultures.get("en-US", set())
    return {"cultures": sorted(cultures), "keys": len(base), "missing": {culture: len(base - keys) for culture, keys in cultures.items() if culture != "en-US"}}


def _refuse(entry: Entry, stats: Stats, texts: dict[str, Text]) -> Entry:
    """An item with a file the platform refuses is an error, whatever a reader made of it: the readers behind the bridge take UTF-16 for
    cp1251. When the reader stopped at the same bytes, its own words stay."""
    file = next((texts[path] for path in stats if path in texts and texts[path].refused), None)
    if file and file.refused not in entry.get("error", ""):
        entry["error"] = _refusal(file)
    return entry


def _binding(files: WorkspaceFiles, kinds: Kinds, node: NodeId, stats: Stats, names: dict[str, str], culture: str, platform: str) -> Entry:
    try:
        entry = _rows(files, kinds, node, culture, platform)
    except Exception as error:  # noqa: BLE001 - an empty data.json, a folder without its descriptor, a shape the reader did not expect
        return {"error": _said(error), "files": stats, "refs": []}
    deps = entry.pop("deps")
    texts = _texts(files, node, filter(_SEARCHED.fullmatch, stats))
    entry |= {"files": stats, "refs": mentioned((text.text for text in texts.values()), names, node.name), "deps": deps}
    return _refuse(entry, stats, texts)


class _Refused(ValueError):
    """A file the platform does not read; it says which and where."""


def _readable(file: Text) -> str:
    if file.refused:
        raise _Refused(_refusal(file))
    return file.text


def _refusal(file: Text) -> str:
    return f"{file.where}: {file.refused}"


def _json(files: WorkspaceFiles, node: NodeId, path: str):
    """The error names the file (an empty data.json, a missing descriptor)."""
    try:
        file = files.text(node.package, path)
    except FileNotFoundError:
        raise ValueError(f"{path}: missing") from None
    text = _readable(file)
    if not text.strip():
        raise ValueError(f"{path}: empty file")
    try:
        return json.loads(text)
    except ValueError as error:
        raise ValueError(f"{path}: not JSON ({error})") from None


def _rows(files: WorkspaceFiles, kinds: Kinds, node: NodeId, culture: str, platform: str) -> Entry:
    descriptor = _json(files, node, f"Data/{node.name}/descriptor.json")["Descriptor"]
    columns = descriptor.get("Columns", [])
    by_uid = {str(c.get("ColumnUId", "")).lower(): c.get("ColumnName") for c in columns}
    key_name = next((candidate for candidate in ("Code", "Name") if any(c.get("ColumnName") == candidate for c in columns)), None)
    key_columns = [c["ColumnName"] for c in columns if c.get("IsKey")]

    def values(row):
        return {(cell.get("ColumnName") or by_uid.get(str(cell.get("SchemaColumnUId", "")).lower())): cell.get("Value") for cell in row["Row"]}

    def key_in(data):
        return tuple(str(data[column]).lower() for column in key_columns) if key_columns and all(column in data for column in key_columns) else None

    with_rows, translated = files.rows_of(node)
    localized, captions = {}, {}
    if key_columns and key_name:
        for path in translated:
            for row in _json(files, node, path).get("PackageData") or []:  # `null` or no key: a binding without rows
                data = values(row)
                if (own := key_in(data)) is not None and key_name in data:
                    localized.setdefault(own, data[key_name])
                    if path.endswith(f"/data.{culture}.json"):
                        captions[own] = data.get("Name", data[key_name])
    rows, keys = 0, []
    for path in with_rows:
        data_rows = _json(files, node, path).get("PackageData") or []
        rows += len(data_rows)
        for row in data_rows:
            data = values(row)
            own, value = key_in(data), data.get(key_name)
            if value is None and own is not None:
                value = localized.get(own)
            if value is not None and len(keys) < MOST_KEYS:
                keys.append({"value": value, "caption": captions.get(own) or data.get("Name") or value})
    schema, deps = descriptor.get("Schema", {}).get("Name"), []
    if schema:
        (target, uid), _ = kinds.object_named(schema, platform)
        deps = [SchemaEdge("object", target, uid, "binds", "name", tuple(c["ColumnName"] for c in columns)).as_dict()]
    return {"schema": schema, "columns": [c["ColumnName"] for c in columns], "rows": rows, "keys": keys, "deps": deps}


def _said(error: Exception) -> str:
    """`<Type>: <message> (raised at <file>:<line>)`, for an error of the index itself; the readers' own come located through the bridge."""
    if isinstance(error, _Refused):
        return str(error)
    step = error.__traceback__
    while step.tb_next:
        step = step.tb_next
    return f"{type(error).__name__}: {error} (raised at {re.split(r'[/\\]', step.tb_frame.f_code.co_filename)[-1]}:{step.tb_lineno})"
