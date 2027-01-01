"""The store of the index: one SQLite file for a workspace, `application/ports/store.py` made real. Every SQL text over it is here.

It is a cache of the files: delete it and the next call makes it again. WAL and a 5 s busy timeout let two sessions share a workspace: a second
writer waits, a reader sees the last committed package. Every connection has the function `folded`, the rule names are compared by: that of SQLite knows
ASCII only. `tables.py` says where it is asked and where its result is stored.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from crt_ep.application.ports.files import OWN_FOLDER, Stats
from crt_ep.application.ports.site import SiteColumn, SiteSchema
from crt_ep.application.ports.store import ALL, REFERENCES, Binding, Dependent, Entry, Head, Inventory, ItemFact, ItemFiles, MadeFrom, Mention, ObjectFact, Referrer, SiteHit, Statistics
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import NodeId, Reference, key_of
from crt_ep.domain.schema.layers import Layer
from crt_ep.domain.schema.names import folded
from crt_ep.domain.schema.references import CONFIRMED, REASONS, SchemaEdge

from .tables import CAPTIONS_FTS, CAPTIONS_PLAIN, DDL, OF_ITEMS, OF_PACKAGES, OF_PASSES, STORE_FORMAT, columns_of, kind_of, node_of, rows_of

INDEX_DIR = OWN_FOLDER
# A program of another format has a file of its own, as the current tree has: two that write one file would rebuild it for each other for ever, and take rows from each other in the middle of a call.
# shortcut: the file of an older format stays, for a program that still runs may be reading it; one file a format, and the whole folder can be deleted at any time.
STORE_NAME = f"crt-ep-{STORE_FORMAT}.sqlite"
LOG_NAME = "crt-ep-errors.log"
WAIT = 5  # seconds for another process
NODE = "n.package, n.collection, n.name"  # what `node_of` takes
ITEM = "n.package = {0}.package and n.collection = {0}.collection and n.name = {0}.node"  # the item a row of another table belongs to


EDGES_IN_ORDER = "order by n.kind = 'data', n.name, n.collection, e.via, e.ref, e.to_kind, e.to_name, e.to_uid, e.detail"


def _dependent(row: tuple, node_of: Callable[[str, str, str], NodeId] = node_of) -> Dependent:
    *node, kind, to_kind, name, uid, via, ref, detail = row
    return Dependent(node_of(*node), kind, SchemaEdge(to_kind, name, uid, via, ref or "uid", tuple(json.loads(detail)) if detail else ()))


def has_fts5() -> bool:
    """Whether this Python's SQLite was compiled with FTS5."""
    con = sqlite3.connect(":memory:")
    try:
        con.execute("create virtual table t using fts5(x)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        con.close()


FTS5 = has_fts5()


def connect(path: Path, write: bool = True) -> sqlite3.Connection:
    """The store at `path`, a 5 s busy timeout; for a writer also WAL and the tables, created when missing (a reader
    writes nothing: a missing table is the caller's OperationalError)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:  # a junction or link whose target is gone answers FileExistsError / FileNotFoundError on mkdir
        raise OSError(f"{path.parent}: the index folder cannot be opened ({e.strerror or e}); a junction or symlink whose target "
                      f"no longer exists? create the target or remove the link, then index again") from None
    try:
        con = sqlite3.connect(path, timeout=WAIT)
    except sqlite3.OperationalError as e:
        raise OSError(f"{path}: the index store cannot be opened ({e})") from None
    con.execute(f"pragma busy_timeout = {WAIT * 1000}")
    con.create_function("folded", 1, lambda name: name and folded(name), deterministic=True)  # a binding can name no object
    if not write:
        return con
    con.execute("pragma busy_timeout = 100")  # so that no single try outlasts the wait
    until = time.monotonic() + WAIT
    while True:  # two that make one store: this statement is refused at once, whatever the timeout is
        try:
            con.execute("pragma journal_mode = wal")
            break
        except sqlite3.OperationalError as error:
            if "locked" not in str(error) or time.monotonic() > until:
                raise
            time.sleep(0.02)
    con.execute(f"pragma busy_timeout = {WAIT * 1000}")
    _make_tables(con)
    return con


def _make_tables(con: sqlite3.Connection) -> None:
    """In one transaction, or another program finds a store with half of its tables."""
    with con:
        con.execute("begin immediate")
        for statement in DDL + ((CAPTIONS_FTS if FTS5 else CAPTIONS_PLAIN),):
            con.execute(statement)
        con.execute("insert or ignore into meta (key, value) values ('fts5', ?)", ("1" if FTS5 else "0",))


class SqliteStore:
    """`packages`: those of the call, in their order; a question sees no other. One reader for the whole call, opened by the first question."""

    refusals = (sqlite3.OperationalError, PermissionError)

    def __init__(self, path: Path, packages: Iterable[str]):
        self.path, self.place, self.reset = Path(path), str(path), ""
        self.log = str(self.path.with_name(LOG_NAME))
        self.rank = {package: at for at, package in enumerate(packages)}
        self.con: sqlite3.Connection | None = None
        self.is_absent = False  # while a reading lasts that began without a store
        self.folder: tempfile.TemporaryDirectory | None = None

    @classmethod
    def throwaway(cls, packages: Iterable[str]) -> SqliteStore:
        """For one call, in a folder of its own that goes with it."""
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        store = cls(Path(folder.name) / STORE_NAME, packages)
        store.folder = folder
        return store

    def close(self) -> None:
        if self.con is not None:
            self.con.close()
        if self.folder is not None:
            self.folder.cleanup()

    def _reader(self) -> sqlite3.Connection | None:
        """None when there is no store yet."""
        if self.con is None and not self.is_absent and self.path.is_file():
            self.con = connect(self.path, write=False)
        return self.con

    def _ask(self, sql: str, **given) -> list[tuple]:
        """`{pkgs}` is the filter on the packages of the call."""
        con = self._reader()
        if con is None:
            return []
        if "{pkgs}" in sql:
            sql, given = sql.replace("{pkgs}", "package in (select value from json_each(:pkgs))"), given | {"pkgs": json.dumps(list(self.rank))}
        return con.execute(sql, given).fetchall()

    def _ask_first(self, sql: str, **given) -> list[tuple]:
        """What is asked before anything is trusted. A file that is no store of ours, or a damaged one, is deleted: every package is made anew."""
        try:
            return self._ask(sql, **given)
        except sqlite3.OperationalError as error:  # locked, or a store with no tables yet (created by a writer that has not committed)
            if self.con and self.con.in_transaction and not str(error).startswith("no such table"):
                raise  # in a reading a package that could not be asked for is not one that is not there
            return []
        except sqlite3.DatabaseError as error:
            self.con.close()  # an open file cannot be deleted
            self.con, self.reset = None, str(error)
            self.path.unlink(missing_ok=True)
            return []

    def _ranked(self, sql: str, **given) -> list[tuple]:
        """A statement whose first column is the package: in the order of the packages, its own order inside one."""
        return sorted(self._ask(sql, **given), key=lambda row: self.rank[row[0]])  # stable

    # ---------- the refresh ----------

    @contextmanager
    def reading(self) -> Iterator[None]:
        if self.con is None:
            try:
                self.path.stat()
            except (FileNotFoundError, NotADirectoryError):  # any other error does not say that there is none
                self.is_absent = True
        con = self._reader()
        if con is None and not self.is_absent:  # it is there, and does not let us ask
            raise PermissionError(f"{self.path} is closed to us")
        if con:
            con.execute("begin")
        try:
            yield
        finally:
            self.is_absent = False
            if con and con is self.con:  # else it was a damaged one, and is closed
                con.execute("commit")

    def head(self, package: str) -> Head:
        found = self._ask_first("select head from packages where name = :p", p=package)
        return json.loads(found[0][0]) if found else {}

    def files(self, package: str) -> dict[NodeId, Stats]:
        nodes: dict[tuple[str, str, str], Stats] = {node: {} for node in self._ask("select package, collection, name from nodes where package = :p order by rowid", p=package)}
        for *node, path, size, mtime in self._ask("select package, collection, node, path, size, mtime from files where package = :p order by rowid", p=package):
            nodes.setdefault(tuple(node), {})[path] = [size, mtime]  # a `NodeId` for every file would cost more than the reading
        return {node_of(*node): files for node, files in nodes.items()}

    def entries(self, package: str) -> dict[NodeId, Entry]:
        found = self._ask(f"select {NODE}, n.entry, n.made_from from nodes n where n.package = :p order by n.kind = 'data', n.name, n.collection", p=package)
        return {node_of(*node): json.loads(entry) | ({"made_from": json.loads(inputs)} if inputs else {}) for *node, entry, inputs in found}

    def made_from(self, package: str) -> dict[NodeId, MadeFrom]:
        return {node_of(*node): json.loads(inputs) for *node, inputs in self._ask("select package, collection, name, made_from from nodes where package = :p", p=package)}

    def save(self, package: str, head: Head, entries: dict[NodeId, Entry]) -> None:
        """Replace one package's rows in one transaction, then write its errors to the log beside the store."""
        nodes, files, edges, captions, refs = rows_of(head.get("culture") or "", entries)
        con = connect(self.path)
        try:
            with con:  # one transaction: a reader sees the old package or the new one, never half
                for table in OF_ITEMS:
                    con.execute(f"delete from {table} where package = ?", (package,))
                con.execute("insert or replace into packages values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (package, None, head.get("version"), json.dumps(head.get("depends_on") or []), head.get("culture"),
                             json.dumps(head.get("cultures") or {}), head.get("built"), sum("error" in e for e in entries.values()),
                             json.dumps({**head, "save": uuid.uuid4().hex}, ensure_ascii=False)))
                con.executemany("insert into nodes values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", nodes)
                con.executemany("insert into files values (?, ?, ?, ?, ?, ?)", files)
                con.executemany("insert into edges values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", edges)
                con.executemany("insert into captions values (?, ?, ?, ?, ?, ?, ?)", captions)
                con.executemany("insert into refs values (?, ?, ?, ?, ?, ?)", refs)
        finally:
            con.close()
        self._write_down(package, head, entries)

    def _write_down(self, package: str, head: Head, entries: dict[NodeId, Entry]) -> None:
        """`<built>\t<package>\t<kind>\t<item>\t<error>` a line: the file a person reads to see what the parsers choke on."""
        lines = []
        for node, entry in entries.items():
            lines += [f"{head['built']}\t{package}\t{what}\t{key_of(node)}\t{', '.join(entry[field]) if field == 'unread' else entry[field]}"
                      for field, what in (("error", kind_of(node, entry)), ("deps_error", "deps"), ("captions_error", "captions"), ("unread", "unread")) if entry.get(field)]
        if lines:
            try:
                with open(self.log, "a", encoding="utf-8") as file:
                    file.write("\n".join(lines) + "\n")
            except OSError:  # a read-only checkout: the entries still carry the errors
                pass

    def confirm(self, heads: dict[str, Head]) -> None:
        self._write_if_possible("update packages set head = ? where name = ? and json_extract(head, '$.save') = ?",
                                [(json.dumps(head, ensure_ascii=False), package, head["save"]) for package, head in heads.items()])

    def packages(self) -> set[str]:
        return {name for (name,) in self._ask_first("select name from packages")}

    def forget(self, packages: set[str]) -> None:
        """One statement a table for all of them: each one reads `edges` and `captions` whole."""
        if not packages:
            return
        gone = [(json.dumps(sorted(packages)),)]
        self._write_if_possible(*(part for table, column in (*((table, "package") for table in OF_ITEMS), ("packages", "name"))
                                  for part in (f"delete from {table} where {column} in (select value from json_each(?))", gone)))

    def _write_if_possible(self, *statements: str | list[tuple]) -> None:
        """Statement and rows in turn, in one transaction. What a refusal leaves undone, the next call does."""
        try:
            con = connect(self.path)
        except (OSError, sqlite3.OperationalError):
            return
        try:
            with con:
                for sql, rows in zip(statements[::2], statements[1::2]):
                    con.executemany(sql, rows)
        except sqlite3.OperationalError:
            pass
        finally:
            con.close()

    # ---------- the questions ----------

    def named(self, name: str) -> list[tuple[NodeId, Entry]]:
        found = self._ranked(f"select {NODE}, n.entry from nodes n where n.{{pkgs}} and n.kind != 'data' and (folded(n.name) = :n or n.kind = 'csharp') "
                             "order by n.name, n.collection", n=folded(name))
        return [(node_of(*node), json.loads(entry)) for *node, entry in found]

    def objects(self) -> list[ObjectFact]:
        found = self._ranked(f"select {NODE}, n.parent, n.caption, n.summary from nodes n where n.{{pkgs}} and n.kind = 'object' order by n.name")
        return [ObjectFact(node_of(*node), parent, caption or "", summary or "") for *node, parent, caption, summary in found]

    def bindings(self, of: NodeId | None = None) -> list[Binding]:
        found = self._ranked(f"select {NODE}, n.parent, json_extract(n.entry, '$.rows') from nodes n where n.{{pkgs}} and n.kind = 'data' "
                             "and (:s is null or folded(n.parent) = :s) and json_extract(n.entry, '$.error') is null order by n.name", s=of and folded(key_of(of)))
        return [Binding(node_of(*node), schema, rows) for *node, schema, rows in found]

    def dependents(self, of: NodeId) -> list[Dependent]:
        found = self._ranked(f"select {NODE}, n.kind, e.to_kind, e.to_name, e.to_uid, e.via, e.ref, e.detail from edges e "
                             f"join nodes n on {ITEM.format('e')} where e.{{pkgs}} and e.to_key = :n "
                             f"{EDGES_IN_ORDER}", n=folded(key_of(of)))
        return [_dependent(row) for row in found]

    def referrers(self, of: NodeId) -> list[Referrer]:
        rank = " ".join(f"when '{reason}' then {at}" for at, reason in enumerate(REASONS))
        found = self._ranked(f"select {NODE}, n.kind, min(case r.reason {rank} else {len(REASONS) - 1} end) from refs r join nodes n on {ITEM.format('r')} "
                             f"where r.{{pkgs}} and r.to_key = :n group by {NODE}, n.kind order by n.kind = 'data', n.name, n.collection", n=folded(key_of(of)))
        return [Referrer(node_of(*node), kind, REASONS[best]) for *node, kind, best in found]

    def referrer_counts(self) -> dict[str, tuple[int, int]]:
        confirmed = ", ".join(f"'{reason}'" for reason in sorted(CONFIRMED))
        found = self._ask("select to_key, sum(confirmed), sum(1 - confirmed) from ("
                          f"select package, collection, node, to_key, max(reason in ({confirmed})) as confirmed "
                          "from refs where {pkgs} group by package, collection, node, to_key) group by to_key")
        return {key: (confirmed, uncertain) for key, confirmed, uncertain in found}

    def unreadable(self) -> dict[NodeId, str]:
        found = self._ranked(f"select {NODE}, n.kind from nodes n where n.{{pkgs}} and json_extract(n.entry, '$.error') is not null order by n.name, n.collection")
        return {node_of(*node): kind for *node, kind in found}

    def half_read(self) -> dict[NodeId, str]:
        found = self._ranked(f"select {NODE}, n.kind from nodes n where n.{{pkgs}} and json_extract(n.entry, '$.error') is null "
                             "and coalesce(json_extract(n.entry, '$.deps_error'), json_extract(n.entry, '$.unread')) is not null order by n.name, n.collection")
        return {node_of(*node): kind for *node, kind in found}

    def files_of(self, kind: str = "") -> list[ItemFiles]:
        found = self._ranked(f"select {NODE}, n.kind, json_extract(n.entry, '$.files') from nodes n where n.{{pkgs}} and (:kind = '' or n.kind = :kind) order by n.kind = 'data', n.name, n.collection", kind=kind)
        return [ItemFiles(node_of(*node), item_kind, list(json.loads(files))) for *node, item_kind, files in found]

    def on_sites(self, name: str) -> list[SiteHit]:
        found = self._ask("select env, at, name, uid, kind, package, caption from site_schemas where folded(name) = :n order by env, package, name, uid, kind, caption, at", n=folded(name))
        return [SiteHit(environment, at, SiteSchema(*schema)) for environment, at, *schema in found]

    def inventory(self) -> Inventory:
        heads = {folder: json.loads(head) for folder, head in self._ranked("select package, head from (select name as package, head from packages) where {pkgs}")}
        heads = {folder: head for folder, head in heads.items() if not head.get("unseen")}

        def given(sql: str) -> list[tuple]:
            return [row for row in self._ranked(sql) if row[0] in heads]

        items = given(f"select {NODE}, n.kind, coalesce(json_extract(n.entry, '$.identity[0]'), ''), coalesce(json_extract(n.entry, '$.identity[1]'), ''), json_extract(n.entry, '$.traits'), json_extract(n.entry, '$.lookups'), json_extract(n.entry, '$.defaults'), json_extract(n.entry, '$.layer'), case when json_extract(n.entry, '$.error') is not null then '{ALL}' "
                             f"when coalesce(json_extract(n.entry, '$.deps_error'), json_extract(n.entry, '$.unread')) is not null then '{REFERENCES}' else '' end "
                             "from nodes n where n.{pkgs} order by n.kind = 'data', n.name, n.collection")
        edges = given(f"select {NODE}, n.kind, e.to_kind, e.to_name, e.to_uid, e.via, e.ref, e.detail from edges e join nodes n on {ITEM.format('e')} where e.{{pkgs}} {EDGES_IN_ORDER}")
        mentions = given("select r.package, r.collection, r.node, r.to_name, r.reason from refs r where r.{pkgs} order by r.collection = 'Data', r.node, r.collection, r.to_name")
        named, brought = {record for *_, defaults, _, _ in items for _, record in json.loads(defaults or "[]")}, {}
        for *place, record in self._ask(f"select {NODE}, r.value from nodes n, json_each(n.entry, '$.records') r where n.{{pkgs}} and n.kind = 'data' and r.value in (select value from json_each(:named))", named=json.dumps(sorted(named))):
            brought.setdefault(tuple(place), []).append(record)
        node = lru_cache(maxsize=None)(node_of)  # an item stands in many rows; it is made once for this answer
        return Inventory({folder: Package.of(head["uid"], head["package"], head["version"], map(Reference, head["depends_on_uids"], head["depends_on"])) for folder, head in heads.items()},
                         [ItemFact(node(*place), kind, uid, name, tuple(json.loads(traits)) if traits else (), *(tuple(map(tuple, json.loads(said))) if said else () for said in (lookups, defaults)), tuple(sorted(brought.get(tuple(place), ()))), Layer(node(*place), *json.loads(layer)) if layer else None, missing) for *place, kind, uid, name, traits, lookups, defaults, layer, missing in items],
                         [_dependent(row, node) for row in edges], [Mention(node(*place), name, reason) for *place, name, reason in mentions], tuple(folder for folder in self.rank if folder not in heads))

    # ---------- the command `index` ----------

    def platform(self) -> tuple[dict[str, str], int]:
        return dict(self._ask("select key, value from meta where key like 'platform%'")), self._ask("select count(*) from platform_captions")[0][0]

    def save_platform(self, said: dict[str, str], rows: Iterable[tuple[str, str, str, str, str]]) -> tuple[int, int]:
        con = connect(self.path)
        try:
            con.execute("delete from platform_captions")
            con.executemany("insert into platform_captions (package, schema, key, culture, text) values (?, ?, ?, ?, ?)", rows)
            con.executemany("insert or replace into meta (key, value) values (?, ?)", said.items())
            con.commit()
            return con.execute("select count(*), count(distinct package) from platform_captions").fetchone()
        finally:
            con.close()

    def platform_caption(self, schema: str, key: str, culture: str) -> str | None:
        """In `culture`, else en-US."""
        found = self._ask("select text from platform_captions where folded(schema) = :s and key = :k and culture in (:c, 'en-US') "
                          "and text != '' order by culture = :c desc, package, schema, text limit 1", s=folded(schema), k=key, c=culture)
        return found[0][0] if found else None

    def save_site(self, environment: str, at: str, columns: list[SiteColumn], schemas: list[SiteSchema]) -> None:
        """Replace the rows of the environment."""
        con = connect(self.path)
        try:
            con.execute("delete from site_columns where env = ?", (environment,))
            con.execute("delete from site_schemas where env = ?", (environment,))
            con.executemany("insert into site_columns (env, at, package_of_object, object, name, type, package, caption, missing) "
                            "values (?, ?, ?, ?, ?, ?, ?, ?, ?)", [(environment, at, *column, int(column.name is None)) for column in columns])
            con.executemany("insert into site_schemas (env, at, name, uid, kind, package, caption) values (?, ?, ?, ?, ?, ?, ?)",
                            [(environment, at, *schema) for schema in schemas])
            if not columns and not schemas:  # the pass is the row with its date: an empty pass keeps one (no object, matches no query)
                con.execute("insert into site_columns (env, at, missing) values (?, ?, 0)", (environment, at))
            con.commit()
        finally:
            con.close()

    def statistics(self) -> Statistics | None:
        if self._reader() is None:
            return None
        meta = dict(self._ask("select key, value from meta"))
        size = self.path.stat().st_size + sum(file.stat().st_size for file in self.path.parent.glob(self.path.name + "-wal"))
        have = {name for (name,) in self._ask("select name from sqlite_master where type in ('table', 'view')")}
        return Statistics(size / 1024, STORE_FORMAT, meta.get("fts5") == "1", meta.get("platform_version") or "",
                          {table: self._ask(f"select count(*) from {table}")[0][0] if table in have else None for table in OF_PACKAGES + OF_PASSES},
                          self._ask("select name, refreshed_at, unreadable from packages order by name"))
