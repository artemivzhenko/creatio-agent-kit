"""The index put together: one call is one refresh and one answer. It reads the schemas through the bridge, so no action of the server uses it yet."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from crt_ep.application.index import passes, queries
from crt_ep.application.index.coordinator import Parts, Refreshed, refresh
from crt_ep.infrastructure.files.files import read_text
from crt_ep.infrastructure.files.project import culture_of, installation_of, read_settings, usable_settings
from crt_ep.infrastructure.files.workspace import Workspace
from crt_ep.infrastructure.index.store import INDEX_DIR, STORE_NAME, SqliteStore
from crt_ep.infrastructure.legacy.kinds import CurrentKinds, site_rows
from crt_ep.infrastructure.site.installation import Installation, platform_version
from crt_ep.infrastructure.site.site_pass import SiteBeyond
from crt_ep.interfaces.text import index as text
from crt_ep.interfaces.text.index import DEFAULT_LIMIT


def index_workspace(path: Path | str, rebuild: bool = False, stats: bool = False, env: str | None = None, project: str | None = None, db: Path | None = None) -> str:
    """Refresh every package under `path`; a line for each with what changed. `stats` adds the size of the store. `env`, a clio environment: then what the
    site has beyond the workspace, read-only. `project`, a project.json: its platform version picks the stock objects. `db`: another file for the store."""
    parts, settings = _parts(Path(path), db)
    version = platform_version(read_settings(Path(project)), Path(project).parent, _text) if project else ""
    installed = installation_of(settings, parts.files.root)
    try:
        said = passes.index(parts, parts.store, rebuild=rebuild, platform=version or None, installation=Installation(installed, _text) if installed else None,
                            site=SiteBeyond(env, site_rows) if env else None, prefixes=set(settings.get("prefixes") or ()), stats=stats)
        return "\n".join(text.indexed(said, parts.store.place, parts.store.log) + (text.statistics(said.statistics, parts.store.place) if stats else []))
    finally:
        parts.store.close()


def find_schema(path: Path | str, name: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Where a schema lives and what touches it: package, kind, files, what it refers to, who refers to it, its data bindings."""
    text.cut([], limit, offset=offset)
    with refreshed(path) as (parts, done, places):
        return _answer(done, text.whereabouts(name, queries.find_schema(done.store, parts.files, name), places, limit, offset))


def lookups(path: Path | str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Every lookup of the workspace with package, caption, own columns, data bindings and how many items refer to it."""
    text.cut([], limit, offset=offset)
    with refreshed(path) as (parts, done, places):
        return _answer(done, text.lookups(queries.lookups(done.store, parts.kinds, [state.head for state in done.states]), places, limit, offset))


def find_text(path: Path | str, pattern: str, kind: str = "", context: int = 0, limit: int = DEFAULT_LIMIT) -> str:
    """A regex over the lines of every indexed file: `<Package>/<Item> (<kind>) <line>: <text>`."""
    wanted = queries.searched(pattern, context)
    text.cut([], limit)
    with refreshed(path) as (parts, done, places):
        return _answer(done, text.hits(pattern, queries.find_text(done.store, parts.files, wanted, kind, context), places, kind, limit))


def package_lines(path: Path | str, kind: str = "") -> str:
    """One line per item of every package under `path`: kind, name, caption, summary. `kind="error"` lists only the unreadable ones."""
    with refreshed(path) as (parts, done, places):
        return _answer(done, [line for package in places for line in text.package(done.store.entries(package), kind)])


@contextmanager
def refreshed(path: Path | str) -> Iterator[tuple[Parts, Refreshed, text.Places]]:
    """The index of a call in line with the disk. Where the store cannot be written, one for this call takes its place. All that is asked of it is of one state."""
    parts, _ = _parts(Path(path))
    done = None
    try:
        done = refresh(parts, spare=lambda: SqliteStore.throwaway(parts.files.packages))
        with done.store.reading():  # its state begins with the first head
            done = replace(done, states=[replace(state, head=done.store.head(state.package)) for state in done.states])
            yield parts, done, {state.package: text.Place(state.head.get("package", state.package), str(parts.files.folder / state.package)) for state in done.states}
    finally:
        parts.store.close()
        if done and done.store is not parts.store:
            done.store.close()


def _parts(path: Path, db: Path | None = None) -> tuple[Parts, dict]:
    files = Workspace(path)
    settings = usable_settings(files.root)
    store = SqliteStore(db or files.root / INDEX_DIR / STORE_NAME, files.packages)
    return Parts(files, CurrentKinds(files.root, files.folder), store, lambda: datetime.now().astimezone(), culture_of(settings)), settings


def _text(path: Path) -> str:
    return read_text(path).text


def _answer(done: Refreshed, lines: list[str]) -> str:
    return "\n".join([*text.stale(done), *lines])
