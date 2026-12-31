"""The tables of the store, and an entry as their rows.

    <workspace>/.creatio-index/crt-ep.sqlite       (next to the package when it is not in a clio workspace)

    meta      (key, value)                              format of the store
    packages  (name, uid, version, depends_on, culture, cultures, refreshed_at, unreadable, head)
    nodes     (package, collection, name, kind, uid, caption, summary, parent, entry, made_from)   one per item; a binding is `Data/<name>`,
                                                                           its object the parent
    files     (package, collection, node, path, size, mtime)
    edges     (package, collection, node, to_kind, to_name, to_uid, via, ref, detail, to_key)  the typed deps of an entry
    refs      (package, collection, node, to_name, to_key, reason)  the names an entry's text refers to and why; a binding refers to its object (`metadata`)
    captions  FTS5 (package, collection, node, kind, key, culture, text)               what `resolve` searches: the schema's own
              caption, its columns', elements', parameters', rules' captions, a binding's lookup values (key = the value)

The tables the S31 passes fill (S26-T03; the rows are theirs, a package refresh never touches them):

    platform_captions (package, schema, key, culture, text)   the captions of the local platform install (S31-T09);
                                                              `meta.platform_version` is that install's version
    site_columns (env, at, package_of_object, object, name, type, package, caption, missing)
                                                              columns the site's table has and the workspace does not
                                                              define (S31-T10); a table missing on the site is one row
                                                              with `missing` = 1 and no name
    site_schemas (env, at, name, uid, kind, package, caption) schemas of the workspace's prefixes on the site that no
                                                              workspace package defines (S31-T11)

`at` is the ISO time of the pass: a pass replaces the rows of its env.

`entry` is the entry as JSON, unchanged; `head` the head of the package; the other columns are taken from them when it is saved, for the questions.
Without FTS5 `captions` is a plain table.

`to_key` is `to_name` in the form names are compared in (`folded`), for the index over it: the rows of the packages are made anew when the format rises,
so it is never that of an older rule. The rows of the passes are not, so their names are compared by the function `folded` when a question is asked, and so
are names among rows that are walked anyway.

Three columns say who an item is, in every table of a package: `columns_of` and `node_of` are the only way in and out.
"""

from __future__ import annotations

import json

from crt_ep.application.ports.store import Entry
from crt_ep.domain.schema.identity import NodeId, key_of
from crt_ep.domain.schema.names import folded
from crt_ep.domain.schema.references import surest

STORE_FORMAT = "14"  # a new table, column, entry key or head key bumps it, a change of `folded`, or of what an entry means while `INDEX_FORMAT` is that of the current tree: every package is made anew
# Another format drops the tables of the packages, which the disk gives back, and every index. The tables of the passes keep their rows and their shape: a
# change of one is a step of its own.
OF_ITEMS = ("nodes", "files", "edges", "refs", "captions")
OF_PACKAGES = ("packages", *OF_ITEMS)
OF_PASSES = ("platform_captions", "site_columns", "site_schemas")
DDL = (
    "create table if not exists meta (key text primary key, value text)",
    "create table if not exists packages (name text primary key, uid text, version text, depends_on text, culture text, "
    "cultures text, refreshed_at text, unreadable integer, head text)",
    "create table if not exists nodes (package text, collection text, name text, kind text, uid text, caption text, "
    "summary text, parent text, entry text, made_from text, primary key (package, collection, name))",
    "create table if not exists files (package text, collection text, node text, path text, size integer, mtime integer, "
    "primary key (package, path))",
    "create table if not exists edges (package text, collection text, node text, to_kind text, to_name text, to_uid text, "
    "via text, ref text, detail text, to_key text)",
    "create index if not exists edges_to_key on edges (to_key)",
    "create index if not exists edges_to_uid on edges (to_uid)",
    "create table if not exists refs (package text, collection text, node text, to_name text, to_key text, reason text, "
    "primary key (package, collection, node, to_name))",
    "create index if not exists refs_to_key on refs (to_key)",
    "create table if not exists platform_captions (package text, schema text, key text, culture text, text text)",
    "create index if not exists platform_captions_key on platform_captions (key)",
    "create table if not exists site_columns (env text, at text, package_of_object text, object text, name text, type text, "
    "package text, caption text, missing integer)",
    "create index if not exists site_columns_object on site_columns (env, object)",
    "create table if not exists site_schemas (env text, at text, name text, uid text, kind text, package text, caption text)",
    "create index if not exists site_schemas_name on site_schemas (env, name)",
)
CAPTIONS_FTS = "create virtual table if not exists captions using fts5(package, collection unindexed, node, kind, key, culture, text, tokenize='unicode61')"
CAPTIONS_PLAIN = "create table if not exists captions (package text, collection text, node text, kind text, key text, culture text, text text)"
CAPTION_GROUPS = (("columns", "column"), ("elements", "element"), ("parameters", "parameter"), ("rules", "rule"))
CAPTION_KINDS = frozenset({"object", "page", "process", "dcm", "user-task", "rules", "classic"})  # the kinds `resolve` finds by their own caption


def columns_of(node: NodeId) -> tuple[str, str, str]:
    """`package`, `collection`, and `name`, which is `node` in the other tables."""
    return node.package, node.collection, key_of(node)


def node_of(package: str, collection: str, name: str) -> NodeId:
    """The way back."""
    return NodeId(package, collection, name.removeprefix("Data/") if collection == "Data" else name)


def kind_of(node: NodeId, entry: Entry) -> str:
    """As the store and its log name it: the entry of a binding does not say one."""
    return "data" if node.collection == "Data" else entry.get("kind", "?")


def _ref_rows(item: tuple[str, str, str], kind: str, parent: str | None, entry: Entry) -> list[tuple]:
    reasons = entry.get("reasons") or {}
    bound = parent if kind == "data" and parent else None
    targets = sorted(set(entry.get("refs") or []) | ({bound} if bound else set()))
    return [(*item, to, folded(to), (surest(reasons[to], "metadata") if to in reasons else "metadata") if to == bound else reasons[to]) for to in targets]


def rows_of(culture: str, entries: dict[NodeId, Entry]):
    """The rows of nodes, files, edges, captions and refs."""
    nodes, files, edges, captions, refs = [], [], [], [], []
    for node, e in entries.items():
        item, kind = columns_of(node), kind_of(node, e)
        parent = e.get("schema") if kind == "data" else e.get("parent")  # a binding builds on its object
        nodes.append((*item, kind, e.get("uid"), e.get("caption"), e.get("summary"), parent, json.dumps({key: value for key, value in e.items() if key != "made_from"}, ensure_ascii=False),
                      json.dumps(e["made_from"]) if "made_from" in e else None))
        refs += _ref_rows(item, kind, parent, e)
        files += [(*item, rel, st[0], st[1]) for rel, st in (e.get("files") or {}).items()]
        edges += [(*item, d.get("kind"), d.get("name"), d.get("uid"), d.get("via"), d.get("ref"),
                   json.dumps(d["detail"], ensure_ascii=False) if d.get("detail") else None, folded(d["name"])) for d in e.get("deps") or []]
        if "error" in e:
            continue
        if kind in CAPTION_KINDS:  # the rows `resolve` searches, in its order; a row without a caption is found by its name
            captions.append((*item, kind, "", culture, e.get("caption") or ""))
        for group, ckind in CAPTION_GROUPS:
            values = e.get(group)
            if isinstance(values, dict):
                captions += [(*item, ckind, key, culture, text if isinstance(text, str) else "") for key, text in values.items()]
            elif group == "elements":  # of a page: [{"name", "caption"}]; the columns of a binding are a list of names without a caption
                captions += [(*item, ckind, el["name"], culture, el.get("caption") or "") for el in values or () if isinstance(el, dict)]
        if kind == "data":
            captions += [(*item, "lookup", str(k.get("value")), culture, k.get("caption") or "") for k in e.get("keys") or [] if isinstance(k, dict)]
    return nodes, files, edges, captions, refs
