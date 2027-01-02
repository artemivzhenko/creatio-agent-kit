"""The plan of a merge put together: one call reads the workspace through its index, and nothing is written but that index."""

from __future__ import annotations

from pathlib import Path

from crt_ep.application.merge.making import loose_files, plan, things_of
from crt_ep.application.merge.plan import UNREADABLE, Plan
from crt_ep.domain.package.architecture import levels_of
from crt_ep.infrastructure.files.changes import interrupted, root_of
from crt_ep.infrastructure.files.csproj import inputs_of, references_of
from crt_ep.infrastructure.files.project import architecture_of, read_settings, usable_settings
from crt_ep.infrastructure.files.workspace import Workspace
from crt_ep.interfaces.index import refreshed
from crt_ep.interfaces.text import DEFAULT_LIMIT, Call, Cut, default_call, render, uncut
from crt_ep.interfaces.text import merge as text
from crt_ep.interfaces.text.applying import told_of
from crt_ep.interfaces.text.index import page
from crt_ep.shared.errors import QueryError, UnreadableFile


def show_plan(path: Path | str, section: str = "", of: str = "", limit: int = DEFAULT_LIMIT, offset: int = 0, map: str = "", call: Call = default_call, cut: Cut = uncut) -> str:
    """What would happen when the packages of a workspace are put together as `architecture.json` says: a page, or a `section` of it, `of` a package or a schema. `map`: another file."""
    page([], call, limit, offset=offset)
    if (offset or limit != DEFAULT_LIMIT) and not (section or of):
        raise QueryError(f"limit and offset are for a section, and the page has one length; the sections are {', '.join(text.SECTIONS)}")
    if broken_off := interrupted(root_of(path)):  # before the packages are looked for: there can be none just now
        raise QueryError("\n".join(told_of(broken_off)))
    files = Workspace(path)
    if files.is_one:
        raise QueryError(f"{path} is one package: a plan is made of a whole workspace, {files.root}")
    where = Path(map) if map else architecture_of(usable_settings(files.root), files.root)
    try:
        said = read_settings(where) if where.is_file() else None
    except UnreadableFile as error:
        raise QueryError(text.wrong_map(str(where), [error.reason])) from error
    if said is None:
        raise QueryError(text.no_map(str(where)))
    with refreshed(path) as (parts, done, _):
        found = done.store.inventory()
        look = parts.files.look()
        if look.digest != done.looked:
            raise QueryError(text.CHANGED)
        loose = loose_files(look, found.packages)
        try:
            levels = levels_of(said, things_of(found, loose).keys(), {folder: package.name for folder, package in found.packages.items()})
        except ValueError as error:
            raise QueryError(text.wrong_map(str(where), str(error).splitlines())) from error
        written = {(package, file): parts.files.text(package, file).text for package, names in loose.items() for file in names if file.lower().endswith(".csproj")}
        made = plan(found, loose, levels, {project: references_of(xml) for project, xml in written.items()}, {project: inputs_of(xml) for project, xml in written.items()})
        known = text.Known({item.node: item.kind for item in found.items}, _reasons(made, done.store))
        lines = text.section(made, done, known, section, of, limit, offset, call) if section or of else text.overview(made, done, known, call)
    return render("plan", lines, cut)


def _reasons(made: Plan, store) -> dict:
    """Why an item cannot be read, of those that cannot, as the index says it."""
    lost = {finding.about[0] for finding in made.findings if finding.what == UNREADABLE}
    return {node: entry["error"] for package in {node.package for node in lost} for node, entry in store.entries(package).items() if node in lost and entry.get("error")}
