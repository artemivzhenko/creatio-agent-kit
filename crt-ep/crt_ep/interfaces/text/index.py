"""The answers of the index as text. `Place` is what only the caller knows of a package: how to show it."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from crt_ep.application.index.coordinator import Refreshed, State
from crt_ep.application.index.passes import Failed, FromInstallation, FromSite, Indexed
from crt_ep.application.index.queries import Found, Hits, Lookup, Lookups, Whereabouts
from crt_ep.application.ports.files import Stats
from crt_ep.application.ports.store import Entry, Statistics
from crt_ep.domain.schema.identity import NodeId, is_uid, key_of
from crt_ep.domain.schema.references import SchemaEdge, is_confirmed
from crt_ep.interfaces.text import DEFAULT_LIMIT, Call
from crt_ep.shared.errors import QueryError

WIDTH = 160
STALE = "(index stale: built from disk - the store cannot be written here: {})"
UNSEEN = "(index stale: {} cannot be looked at, so what it holds is missing, or as an earlier call saw it, and so are references to it: {})"
ALONE = "(asked of {} alone: users and bindings in other packages are not shown; the path of the workspace shows them)"
UNREAD = "(index incomplete: {} could not be read, so references to what they declare may be missing: {})"
_BY_CULTURE = re.compile(r"(.*/)(resource|data)\.[a-z]{2}-[A-Z]{2}\.(xml|json)")


@dataclass(frozen=True)
class Place:
    name: str  # in its descriptor
    folder: str


type Places = dict[str, Place]  # by the name of the folder, in the order of the call


# ---------- what the answers share ----------

def stale(done: Refreshed) -> list[str]:
    """Why an answer is not that of the store, not of today, or not whole: a line for the store, one for each package, one for the files."""
    return ([STALE.format(done.stale)] if done.stale else []) + not_seen(done.unseen, done.unread)


def not_seen(packages: dict[str, str], paths: tuple[str, ...]) -> list[str]:
    return [UNSEEN.format(package, why) for package, why in packages.items()] + (
        [UNREAD.format(f"{len(paths)} file{'s' if len(paths) > 1 else ''}", ", ".join(paths[:3]) + (" ..." if len(paths) > 3 else ""))] if paths else [])


def page(lines: list[str], call: Call, limit: int = DEFAULT_LIMIT, hint: str = "", offset: int = 0, paged: bool = False) -> list[str]:
    """The first `limit` lines (0 = all) and, when something was left out, one tail line saying how much.

    `offset` skips that many lines first (the page after the one a tail left): the tail then also says `next: ...`; `paged` says it
    on the first page too. An offset past the end of a list is one note line, not an empty answer."""
    if limit < 0 or offset < 0:
        raise QueryError("limit and offset must be non-negative integers")
    if offset and offset >= len(lines) > 0:
        return [f"  (offset {offset} is past the end: {len(lines)} lines)"]
    window = lines[offset:]
    if not limit or len(window) <= limit:
        return window
    following = f" next: {call(None, f'offset={offset + limit}')};" if offset or paged else ""
    return window[:limit] + [f"  ... {len(window) - limit} more;{following} add {call(None, 'limit=0')} for all" + (f"; {hint}" if hint else "")]


def _listed(title: str, items: list[str], between: str, limit: int, offset: int, call: Call) -> list[str]:
    """`title` and the items in one line, the tail in a line of its own; nothing without items."""
    if not items:
        return []
    shown = page(items, call, limit, offset=offset, paged=True)
    tail = [shown.pop()] if limit and len(shown) > limit else []
    return [title + between.join(shown), *tail]


def edge_line(edge: SchemaEdge) -> str:
    return f"{edge.to_kind} {edge.to_name}{' (not found)' if is_uid(edge.to_name) else ''}  {edge.via}" + (": " + ", ".join(edge.detail) if edge.detail else "") + ("" if edge.ref == "uid" else f"  [{edge.ref}]")


def _is_partial(skipped: dict[NodeId, str], kind: str = "") -> bool:
    """Could one of the skipped items have changed an answer about this kind? An unrecognised one could change any."""
    return any(other in ("?", None) or kind in ("", "resource") or other == kind for other in skipped.values())


def _skipped_line(skipped: dict[NodeId, str], unreadable: dict[NodeId, str], places: Places, call: Call, kind: str = "", half: Collection[NodeId] = ()) -> list[str]:
    """`unreadable`: those of them that the index itself could not read; a command lists these. `half`: those that are shown, for only a part of them is lacking."""
    if not skipped:
        return []

    def named(nodes: Collection[NodeId]) -> str:
        return ", ".join(sorted(f"{node.package}/{key_of(node)}" for node in nodes)[:5])

    lost = [node for node in skipped if node not in half]
    line = f"{'partial' if _is_partial(skipped, kind) else 'outside scope'}: " + ", ".join(
        ([f"skipped {len(lost)} unreadable items ({named(lost)})"] if lost else []) + ([f"{len(half)} items not read whole ({named(half)})"] if half else []))
    broken = [place.folder.replace("\\", "/") for package, place in places.items() if any(node.package == package for node in unreadable)]
    if not broken:
        return [line]
    where = ", ".join(call("package", f"{folder!r}, kind='error'") for folder in broken[:3]) + (" ..." if len(broken) > 3 else "")
    counts = [f"{count} items {what}" for count, what in ((len(unreadable) - len(half), "unreadable"), (len(half), "not read whole")) if count]
    return [f"{line} - {', '.join(counts)} ({where} lists them)"]


# ---------- one schema ----------

def whereabouts(name: str, said: Whereabouts, places: Places, limit: int, offset: int, call: Call, incomplete: bool = False, alone: str = "") -> list[str]:
    out = [f"skipped {folder}: no descriptor.json" for folder in said.without_descriptor]
    schemas, scripts = ({found.node.name for found in said.found if found.node.collection == collection and "error" not in found.entry} for collection in ("Schemas", "SqlScripts"))
    if schemas and scripts:  # all found by one name, whatever their spelling
        both = sorted(schemas | scripts)
        out.append((f"{both[0]} is both a schema and an SQL script." if len(both) == 1 else f"{' and '.join(both)} are one name, of a schema and an SQL script.")
                   + " Bindings, dependents and users are found by name, so both show the same ones.")
    partial = bool(said.skipped) or incomplete
    for found in said.found:
        out += _found(found, places, partial, limit, offset, call, alone)
    out += [f"{hit.schema.name}  {hit.schema.kind}" + (f" {hit.schema.caption!r}" if hit.schema.caption else "")
            + f"  site: {hit.schema.package} (not in workspace)  ({hit.environment}, {hit.at[:10]})" for hit in said.on_sites]
    if not out:
        out = [f"{name}: not found in what could be read" if partial else f"no schema named {name} in {', '.join(places)}"]
    return _scope(alone) + out + _skipped_line(said.skipped, said.skipped, places, call, half=said.half_read)


def _scope(alone: str) -> list[str]:
    """`alone`: the package that was asked for by its own path, when others lie beside it. The answer has no row of these."""
    return [ALONE.format(alone)] if alone else []


def _elsewhere(other: NodeId, node: NodeId) -> str:
    return "" if other.package == node.package else f", {other.package}"


def _found(found: Found, places: Places, is_partial: bool, limit: int, offset: int, call: Call, alone: str) -> list[str]:
    node, entry, place = found.node, found.entry, places[found.node.package]
    if "error" in entry:  # the one asked for is broken: say so in one line, list nothing of it
        return [f"{key_of(node)}  cannot read, in {place.name}: {entry['error']}"]

    parent, resources = entry.get("parent"), entry.get("resources")
    out = [f"{key_of(node)}  {entry['kind']} in {place.name}  ({place.folder})",
           f"  {entry['summary']}" + (f"; caption {entry['caption']!r}" if entry["caption"] else "") + (f"; builds on {parent}" if parent and parent not in entry["summary"] else "")]
    if resources is not None:
        missing = ", ".join(f"{culture}={count}" for culture, count in resources["missing"].items()) or "none"
        out.append(f"  resources: {', '.join(resources['cultures'])}; {resources['keys']} keys; missing: {missing}")
    out += _listed("  bindings: ", [f"{key_of(binding.node)} ({binding.rows} rows, {binding.node.package})" for binding in found.bindings], ", ", limit, offset, call)
    out += ["  files:", *_file_lines(place.folder, entry["files"])]
    out += _listed("  depends on: ", [edge_line(SchemaEdge.from_dict(edge)) for edge in entry.get("deps", [])], "; ", limit, offset, call)
    out += _listed("  dependents: ", sorted(f"{user.kind} {key_of(user.node)}{_elsewhere(user.node, node)} ({user.edge.via})" for user in found.dependents), "; ", limit, offset, call)
    refs, reasons = entry.get("refs", []), entry.get("reasons", {})
    out += _listed("  refers to: ", [f"{ref} ({reasons[ref]})" for ref in refs if is_confirmed(reasons[ref])], ", ", limit, offset, call)
    out += _listed("  mentions, uncertain: ", [f"{ref} ({reasons[ref]})" for ref in refs if not is_confirmed(reasons[ref])], ", ", limit, offset, call)
    users = _listed("  used by: ", [f"{user.node.name} ({user.kind}{_elsewhere(user.node, node)}, {user.reason})" for user in found.referrers if is_confirmed(user.reason)], ", ", limit, offset, call)
    mentions = _listed("  mentioned by, uncertain: ", [f"{user.node.name} ({user.kind}{_elsewhere(user.node, node)}, {user.reason})" for user in found.referrers if not is_confirmed(user.reason)], ", ", limit, offset, call)
    if users:
        return out + users + mentions
    if is_partial:
        return out + ["  used by: not found in what could be read", *mentions]
    if mentions:
        return out + ["  used by: nothing confirmed", *mentions]
    return out + [f"  used by: nothing in {alone or 'the workspace'}"]


def _file_lines(folder: str, files: Stats) -> list[str]:
    """One line per file, the per-culture files of a folder (resource.*.xml, data.*.json) folded into one."""
    folder, lines, cultures = folder.replace("\\", "/"), [], {}
    for path, (size, _) in files.items():
        if of_culture := _BY_CULTURE.fullmatch(path):
            count = cultures.setdefault("{}{}.*.{}".format(*of_culture.groups()), [0, 0])
            count[0] += 1
            count[1] += size
        else:
            lines.append(f"    {folder}/{path}  ({size} bytes)")
    return lines + [f"    {folder}/{path}  ({number} cultures, {size} bytes)" for path, (number, size) in cultures.items()]


# ---------- the lookups, a text, a package ----------

def lookups(said: Lookups, places: Places, limit: int, offset: int, call: Call, unseen: bool = False, unread: bool = False, alone: str = "") -> list[str]:
    lacks_bindings = unseen or any(node.collection == "Data" for node in said.skipped)  # what a binding that cannot be read fills is not known
    out = [f"{len(said.found)} lookups in {', '.join(places)}", *page([_lookup(found, places, lacks_bindings, unseen or unread or bool(said.skipped)) for found in said.found], call, limit, offset=offset, paged=True)]
    if said.undecided:
        out.append(f"  not decided ({len(said.undecided)}; {f'their chain of parents leaves {alone}' if alone else 'parent outside the workspace'} and the stock list):")
        out += page([f"    {fact.node.name} (parent {parent}, {places[fact.node.package].name})" for fact, parent in said.undecided], call, limit, offset=offset, paged=True)
    return _scope(alone) + out + _skipped_line(said.skipped, said.skipped, places, call, half=said.half_read)


def _lookup(found: Lookup, places: Places, lacks_bindings: bool, lacks_users: bool) -> str:
    bindings = ", ".join(f"{key_of(binding.node)} ({binding.rows} rows{_elsewhere(binding.node, found.fact.node)})" for binding in found.bindings) or ("not found in what could be read" if lacks_bindings else "none")
    mentioned = f", mentioned by {found.mentioned}" if found.mentioned else ""
    return (f"  {found.fact.node.name:<34} {found.fact.caption!r:<30} {places[found.fact.node.package].name:<16} {'replacing' if found.replacing else 'parent'} "
            + " -> ".join([*found.chain, "BaseLookup"]) + (f"  {found.own_columns} own columns" if found.own_columns else "")
            + f"  bindings: {bindings}  used by {found.users}{mentioned}{' in what could be read' if lacks_users else ''}")


def hits(pattern: str, said: Hits, places: Places, kind: str, limit: int, call: Call, incomplete: bool = False) -> list[str]:
    tail = _skipped_line(said.skipped, said.unreadable, places, call, kind)
    if not said.lines:
        return [f"/{pattern}/ not found in what could be read" if _is_partial(said.skipped, kind) or incomplete else f"no line matches /{pattern}/ in {', '.join(places)}", *tail]
    matched = [line for line in said.lines if line.is_hit]
    lines = [f"{places[line.node.package].name}/{key_of(line.node)} ({line.kind}) {line.number}{':' if line.is_hit else '-'} {line.text.strip()[:WIDTH]}" for line in said.lines]
    return [f"{len(matched)} lines match /{pattern}/ in {len({(places[line.node.package].name, line.node.collection, line.node.name) for line in matched})} items", *page(lines, call, limit), *tail]


def package(entries: dict[NodeId, Entry], kind: str = "") -> list[str]:
    """One line per item; `kind="error"` lists only those of which something could not be read. A binding is listed only when it is one."""
    out = []
    for node, entry in entries.items():
        is_binding = node.collection == "Data"
        if "error" in entry:
            if kind in ("", "error") or kind == "schema" and not is_binding:
                out.append(f"  {'data' if is_binding else '?':<9} {key_of(node):<36} {'':<34} cannot read: {entry['error']}")
        elif kind == "error":
            out += [f"  {'data' if is_binding else entry['kind']:<9} {key_of(node):<36} {'':<34} {why}"] if (why := _lost(entry)) else []
        elif not is_binding and kind in ("", entry["kind"]):
            out.append(f"  {entry['kind']:<9} {key_of(node):<36} {entry['caption']!r:<34} {entry['summary']}")
    return out


def _lost(entry: Entry) -> str:
    """What is not known of an item that is read otherwise: its references, or what some of its files say."""
    if entry.get("deps_error"):
        return f"its references: {entry['deps_error']}"
    return f"not read: {', '.join(entry['unread'])}" if entry.get("unread") else ""


# ---------- the command `index` ----------

def indexed(said: Indexed, place: str, log: str, call: Call, alone: str = "") -> list[str]:
    stored, own = said.formats
    rebuilt = f"{alone} rebuilt, another package when it is asked for" if alone else "every package rebuilt"
    out = [f"{place}: store format {stored}, this toolkit writes {own}; {rebuilt}"] if stored and stored != own else []
    out += [f"{place}: not a store this toolkit reads ({said.reset}); rebuilt from disk"] if said.reset else []
    out += not_seen(said.unseen, said.unread)
    for state in said.states:
        out += _changed(state, place, log, call, bool(said.unseen or said.unread))
    for part, words in ((said.installation, _installation), (said.site, _site)):
        if part is not None:
            out += [f"{part.what}: {part.reason}"] if isinstance(part, Failed) else words(part)
    return out


def _changed(state: State, place: str, log: str, call: Call, is_partial: bool) -> list[str]:
    """`is_partial`: this call did not see all; the stored head may not know it, when the store did not take it."""
    changes, bindings = state.changes, sum(node.collection == "Data" for node in state.entries)
    counts = f"; +{len(changes.added)} added, ~{len(changes.changed)} changed, -{len(changes.removed)} removed in {state.head.get('seconds', 0)} s" if changes else (
        "; up to date" if state.head.get("seen") and not state.unsettled and not is_partial else "; not all of it could be checked, so the next call looks again")
    out = [f"{state.package}: {len(state.entries) - bindings} schemas, {bindings} data bindings{counts}  -> {place}"]
    for title, nodes in (("added", changes.added), ("changed", changes.changed), ("removed", changes.removed)):
        if nodes:
            out.append(f"    {title}: {', '.join(map(key_of, nodes[:20]))}" + (f" ... +{len(nodes) - 20}" if len(nodes) > 20 else ""))
    if state.unsettled:
        out.append(f"    not in line with the disk ({len(state.unsettled)}), so the next call looks again: {'; '.join(state.unsettled[:5])}" + (" ..." if len(state.unsettled) > 5 else ""))
    broken = [_named(title, [f"{key_of(node)} - {why[:100]}" for node, entry in state.entries.items() if (why := why_of(entry))], call)
              for title, why_of in (("unreadable", lambda entry: entry.get("error")), ("not read whole", lambda entry: "error" not in entry and _lost(entry)))]
    if any(broken):  # named here, not only counted: the agent reads this answer, not the store
        out.append("    " + "; ".join(filter(None, broken)) + f"; errors.log: {log}")
    return out


def _named(title: str, items: list[str], call: Call) -> str:
    hint = call("package", "<package>, kind='error'")
    more = f" ... +{len(items) - 5} ({hint} lists all)" if len(items) > 5 else ""
    return f"{title} ({len(items)}): " + "; ".join(items[:5]) + more if items else ""


def _installation(said: FromInstallation) -> list[str]:
    if said.seconds is None:
        return [f"platform {said.version}: {said.captions} captions, up to date"]
    return [f"platform {said.version}: {said.captions} captions of {said.packages} packages ({', '.join(said.cultures)}) in {said.seconds:.1f} s"]


def _site(said: FromSite) -> list[str]:
    columns, schemas = [column for column in said.beyond.columns if column.name], said.beyond.schemas
    missing, lost = [column.object for column in said.beyond.columns if not column.name], sum(column.owner is None for column in columns)
    title = f"site {said.environment} ({said.at[:10]}): "
    return [f"{title}{len(columns)} columns beyond the workspace in {len({column.object for column in columns})} objects"
            + (f", {lost} package not found" if lost else "") + (f"; no table on the site: {', '.join(missing)}" if missing else ""),
            f"{title}{len(schemas)} schemas beyond the workspace in {len({schema.package for schema in schemas})} packages (prefixes {', '.join(sorted(said.prefixes)) or 'none'})",
            *(f"  {name} on the site has UId {there}, the workspace {here}" for name, there, here in said.beyond.clashes)]


def statistics(said: Statistics | None, place: str, call: Call) -> list[str]:
    if said is None:
        return [f"{place}: no store yet (the first {call('index', None)} builds it)"]
    return [f"{place}: {said.kilobytes:.0f} KB, format {said.format}"
            + ("" if said.format == said.own_format else f" (this toolkit writes {said.own_format}: the next refresh rebuilds every package)")
            + f", FTS5 {'on' if said.fts5 else 'off (captions is a plain table)'}" + (f", platform {said.platform}" if said.platform else ""),
            "  rows: " + ", ".join(f"{table} {'-' if rows is None else rows}" for table, rows in said.rows.items()),
            *(f"  {name}: built {at}" + (f", {unreadable} unreadable" if unreadable else "") for name, at, unreadable in said.packages)]
