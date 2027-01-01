"""The index put together: one call is one refresh and one answer. The actions of the index context import it lazily so the doors load nothing old at start."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from crt_ep.application.index import passes, queries
from crt_ep.application.index.coordinator import Parts, Refreshed, refresh
from crt_ep.infrastructure.files.files import read_text
from crt_ep.infrastructure.files.project import culture_of, installation_of, prefixes_of, read_settings, usable_settings
from crt_ep.infrastructure.files.workspace import Workspace
from crt_ep.infrastructure.index.store import INDEX_DIR, STORE_NAME, SqliteStore
from crt_ep.infrastructure.legacy.kinds import CurrentKinds, site_rows
from crt_ep.infrastructure.site.installation import Installation, platform_version
from crt_ep.infrastructure.site.site_pass import SiteBeyond
from crt_ep.interfaces.text import DEFAULT_LIMIT, Call, Cut, default_call, render, uncut
from crt_ep.interfaces.text import index as text
from crt_ep.shared.errors import QueryError


def index_workspace(path: Path | str, rebuild: bool = False, stats: bool = False, env: str | None = None, project: str | None = None, store_folder: Path | None = None,
                    call: Call = default_call, cut: Cut = uncut) -> str:
    """Refresh every package under `path`; a line for each with what changed. `stats` adds the size of the store. `env`, a clio environment: then what the
    site has beyond the workspace, read-only. `project`, a project.json: its platform version picks the stock objects. `store_folder`: another folder for the store."""
    parts, settings = _parts(Path(path), store_folder)
    version = platform_version(read_settings(Path(project)), Path(project).parent, _text) if project else ""
    installed = installation_of(settings, parts.files.root)
    try:
        said = passes.index(parts, parts.store, rebuild=rebuild, platform=version or None, installation=Installation(installed, _text) if installed else None,
                            site=SiteBeyond(env, site_rows) if env else None, prefixes=prefixes_of(settings), stats=stats)
        return render("index", text.indexed(said, parts.store.place, parts.store.log, call) + (text.statistics(said.statistics, parts.store.place, call) if stats else []), cut)
    finally:
        parts.store.close()


def find_schema(path: Path | str, name: str, limit: int = DEFAULT_LIMIT, offset: int = 0, call: Call = default_call, cut: Cut = uncut) -> str:
    """Where a schema lives and what touches it: package, kind, files, what it refers to, who refers to it, its data bindings."""
    text.page([], call, limit, offset=offset)
    with refreshed(path) as (parts, done, places):
        return _answer("find", done, text.whereabouts(name, queries.find_schema(done.store, parts.files, name), places, limit, offset, call, incomplete=done.is_incomplete, alone=_alone(parts.files)), cut)


def lookups(path: Path | str, limit: int = DEFAULT_LIMIT, offset: int = 0, call: Call = default_call, cut: Cut = uncut) -> str:
    """Every lookup of the workspace with package, caption, own columns, data bindings and how many items refer to it."""
    text.page([], call, limit, offset=offset)
    with refreshed(path) as (parts, done, places):
        return _answer("lookups", done, text.lookups(queries.lookups(done.store, parts.kinds, [state.head for state in done.states]), places, limit, offset, call, incomplete=done.is_incomplete, unseen=bool(done.unseen), alone=_alone(parts.files)), cut)


def find_text(path: Path | str, pattern: str, kind: str = "", context: int = 0, limit: int = DEFAULT_LIMIT, call: Call = default_call, cut: Cut = uncut) -> str:
    """A regex over the lines of every indexed file: `<Package>/<Item> (<kind>) <line>: <text>`."""
    wanted = queries.searched(pattern, context)
    text.page([], call, limit)
    with refreshed(path) as (parts, done, places):
        return _answer("find-text", done, text.hits(pattern, queries.find_text(done.store, parts.files, wanted, kind, context), places, kind, limit, call, incomplete=done.is_incomplete), cut)


def package_lines(path: Path | str, kind: str = "", call: Call = default_call, cut: Cut = uncut) -> str:
    """One line per item of every package under `path`: kind, name, caption, summary. `kind="error"` lists only those of which something could not be read."""
    with refreshed(path) as (parts, done, places):
        return _answer("package", done, [line for package in places for line in text.package(done.store.entries(package), kind)], cut)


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


def _parts(path: Path, store_folder: Path | None = None) -> tuple[Parts, dict]:
    files = Workspace(path)
    settings, own = usable_settings(files.root), files.root / INDEX_DIR
    if store_folder:
        root, left_out, given = (os.path.normcase(os.path.realpath(folder)) + os.sep for folder in (files.root, own, store_folder))
        if given.startswith(root) and not given.startswith(left_out):
            raise QueryError(f"{store_folder}: the store cannot lie in the workspace, for every call would change what the next one looks at; a folder outside, or {own}")
    store = SqliteStore((store_folder or own) / STORE_NAME, files.packages)
    return Parts(files, CurrentKinds(files.root, files.folder), store, lambda: datetime.now().astimezone(), culture_of(settings)), settings


def _alone(files: Workspace) -> str:
    """The package that was asked for by its own path, when others lie beside it."""
    return files.packages[0] if files.is_one and files.all_packages() - set(files.packages) else ""


def _text(path: Path) -> str:
    return read_text(path).text


def _answer(action: str, done: Refreshed, lines: list[str], cut: Cut = uncut) -> str:
    return render(action, [*text.stale(done), *lines], cut)
