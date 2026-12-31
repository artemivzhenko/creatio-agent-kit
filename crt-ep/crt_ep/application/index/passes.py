"""The command `index`: a refresh, then the two passes that bring in what lies outside the workspace."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import timezone

from crt_ep.application.ports.site import Beyond, Installation, Site
from crt_ep.application.ports.store import PassStore, Statistics
from crt_ep.domain.schema.identity import logical_uid
from crt_ep.domain.schema.names import folded

from .coordinator import Parts, Refreshed, State, refresh

_PREFIX_RE = re.compile(r"^([a-z][a-z0-9]*|[A-Z][a-z0-9]+)(?=[A-Z])")


@dataclass(frozen=True)
class FromInstallation:
    version: str | None
    captions: int
    packages: int = 0
    cultures: tuple[str, ...] = ()
    seconds: float | None = None  # None: nothing was read, it is up to date


@dataclass(frozen=True)
class FromSite:
    environment: str
    at: str
    prefixes: set[str]
    beyond: Beyond


@dataclass(frozen=True)
class Failed:
    """A pass that did not come to its end; the index stands."""
    what: str
    reason: str


@dataclass(frozen=True)
class Indexed:
    states: list[State]
    formats: tuple[str | None, str]
    reset: str
    installation: FromInstallation | Failed | None = None
    site: FromSite | Failed | None = None
    statistics: Statistics | None = None
    unseen: dict[str, str] = field(default_factory=dict)  # of the refresh, as the next
    unread: tuple[str, ...] = ()


def index(parts: Parts, store: PassStore, *, rebuild: bool = False, platform: str | None = None, installation: Installation | None = None,
          site: Site | None = None, prefixes: set[str] = frozenset(), stats: bool = False) -> Indexed:
    """`prefixes`: those the project names."""
    formats = store.formats()
    done = refresh(parts, rebuild=rebuild, platform=platform, whole=True)
    from_installation = from_site = None
    if installation:
        try:
            from_installation = _installed(parts, store, installation, {"en-US"} | {state.head.get("culture") or "en-US" for state in done.states})
        except (OSError, ValueError, KeyError) as error:
            from_installation = Failed("platform", str(error))
    if site:
        try:
            from_site = _on_site(parts, store, site, done, prefixes)
        except (RuntimeError, ValueError, KeyError, OSError) as error:
            from_site = Failed(f"site {site.environment}", str(error))
    return Indexed(done.states, formats, store.reset, from_installation, from_site, store.statistics() if stats else None, done.unseen, done.unread)


def _installed(parts: Parts, store: PassStore, installation: Installation, cultures: set[str]) -> FromInstallation:
    """Once for a path, a version and the cultures."""
    version = installation.version()
    said = {"platform_path": installation.place, "platform_version": version or "", "platform_cultures": ",".join(sorted(cultures))}
    before, captions = store.platform()
    if captions and all(before.get(key) == value for key, value in said.items()):
        return FromInstallation(version, captions)
    began = parts.now()
    captions, packages = store.save_platform(said, installation.captions(cultures))
    return FromInstallation(version, captions, packages, tuple(sorted(cultures)), (parts.now() - began).total_seconds())


def _on_site(parts: Parts, store: PassStore, site: Site, done: Refreshed, prefixes: set[str]) -> FromSite:
    """Every object of the index with the columns the workspace gives it, every schema name with its base UId."""
    at = parts.now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    look, states = parts.files.look(), done.states
    table, unread = parts.files.schemas(look)
    if lost := sorted({*done.unseen, *look.unseen, *done.unread, *unread}):  # what is there and was not seen would be said to be on the site only, and saved
        raise ValueError(f"not compared, for {', '.join(lost[:3])} could not be read: what the workspace has is not known")
    schemas, readers = list(table.values()), parts.kinds.over(table)
    # A layer that spells the name otherwise is the same object: the site knows it as the one that brings it does, else as the first layer.
    spelled = {folded(schema.name): schema.name for schema in reversed(schemas) if schema.manager == "EntitySchemaManager" and schema.uid.lower() == logical_uid(schema)}
    objects: dict[str, tuple[str, frozenset[str]]] = {}
    for state in states:
        for node, entry in state.entries.items():
            if entry.get("kind") == "object" and (name := spelled.setdefault(folded(node.name), node.name)) not in objects:
                objects[name] = state.package, readers.own_columns(name)
    prefixes = prefixes or shared_prefixes([schema.name for schema in schemas if schema.uid.lower() == logical_uid(schema)])
    culture = next((state.head["culture"] for state in states if state.head.get("culture")), "en-US")
    beyond = site.beyond(objects, {schema.name: logical_uid(schema) for schema in schemas}, prefixes, lambda name, key: store.platform_caption(name, key, culture))
    store.save_site(site.environment, at, beyond.columns, beyond.schemas)
    return FromSite(site.environment, at, prefixes, beyond)


def shared_prefixes(names: list[str]) -> set[str]:
    """The prefixes two or more of the names share (`Usr`, `Abc`)."""
    counts = Counter(found.group(1) for name in names if (found := _PREFIX_RE.match(name)))
    return {prefix for prefix, times in counts.items() if times >= 2}
