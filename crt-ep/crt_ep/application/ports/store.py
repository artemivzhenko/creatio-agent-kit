"""What the index remembers, and the facts it answers from. Who makes a store binds it to a workspace and to the packages of the call."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import NamedTuple, Protocol, TypedDict

from crt_ep.application.ports.files import Stats
from crt_ep.application.ports.site import SiteColumn, SiteSchema
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.references import SchemaEdge


class Resources(TypedDict):
    cultures: list[str]
    keys: int
    missing: dict[str, int]


type MadeFrom = dict[str, dict | list | str]  # its form: `application/index/inputs.py`


class Entry(TypedDict, total=False):
    """What the index knows of one item. An item that cannot be read has `error`; only a part that is lost has its own."""
    kind: str
    caption: str
    summary: str
    parent: str | None
    files: Stats
    refs: list[str]
    types: list[str]  # the C# types a plain file declares, folded
    deps: list[dict]
    deps_error: str
    columns: dict[str, str | None] | list[str]  # the captions of an object; the names of a binding
    elements: list[dict]
    parameters: dict[str, str | None]
    rules: dict[str, str | None]
    captions_error: str
    manager: str | None
    uid: str | None
    resources: Resources
    error: str
    made_from: MadeFrom  # it has a column of its own and is no part of an answer
    schema: str | None  # the object a binding fills
    rows: int
    keys: list[dict]


class Head(TypedDict, total=False):
    """What the index knows of a package."""
    format: int
    registry: str
    package: str
    version: str | None
    platform: str
    depends_on: list[str]
    culture: str
    cultures: dict[str, int]
    built: str
    seconds: float
    touched: list[str]


class Store(Protocol):
    """For the refresh."""
    refusals: tuple[type[Exception], ...]  # what `save` raises when nothing can be written here

    def head(self, package: str) -> Head:
        """{} for a package it does not know, or that an older format holds."""
        ...

    def files(self, package: str) -> dict[NodeId, Stats]: ...

    def entries(self, package: str) -> dict[NodeId, Entry]: ...

    def save(self, package: str, head: Head, entries: dict[NodeId, Entry]) -> None:
        """All of a package at once, or nothing."""
        ...

    def acknowledge(self, package: str, names: frozenset[str]) -> None:
        """Take the names out of the `touched` of a head."""
        ...

    def close(self) -> None:
        """The end of the reader; a question after it fails."""
        ...


class Binding(NamedTuple):
    node: NodeId
    schema: str
    rows: int


class ObjectFact(NamedTuple):
    node: NodeId
    parent: str | None
    caption: str
    summary: str


class Dependent(NamedTuple):
    node: NodeId
    kind: str
    edge: SchemaEdge


class Referrer(NamedTuple):
    node: NodeId
    kind: str


class ItemFiles(NamedTuple):
    node: NodeId
    kind: str
    paths: list[str]


class SiteHit(NamedTuple):
    environment: str
    at: str
    schema: SiteSchema


class Facts(Protocol):
    """For the questions: rows of the packages of the call, in their order. An edge and a reference name their target and not its package, so every
    copy of a schema has the same dependents."""

    def named(self, name: str) -> list[tuple[NodeId, Entry]]:
        """The items of this name, as names are compared, and every C# file, because it answers to more than its path: who asks chooses."""
        ...

    def objects(self) -> list[ObjectFact]: ...

    def bindings(self, of: NodeId | None = None) -> list[Binding]:
        """The readable ones."""
        ...

    def dependents(self, of: NodeId) -> list[Dependent]: ...

    def referrers(self, of: NodeId) -> list[Referrer]: ...

    def referrer_counts(self) -> dict[str, int]:
        """By the name they use, as names are compared. An item that spells one in two ways counts once."""
        ...

    def unreadable(self) -> dict[NodeId, str]:
        """Item -> its kind."""
        ...

    def files_of(self, kind: str = "") -> list[ItemFiles]: ...

    def on_sites(self, name: str) -> list[SiteHit]: ...


class WholeStore(Store, Facts, Protocol):
    """One that is filled and then asked."""


@dataclass(frozen=True)
class Statistics:
    """The size of a store."""
    kilobytes: float
    format: str
    own_format: str
    fts5: bool
    platform: str
    rows: dict[str, int | None]  # table -> rows; None for a table that is not there
    packages: list[tuple[str, str, int]]  # name, time of the refresh, unreadable items


class PassStore(Protocol):
    """For the command `index`: what the two passes write, and what is said about the store."""
    place: str
    log: str  # the file with the errors of every refresh
    reset: str  # why the file was not one of ours and is made anew

    def formats(self) -> tuple[str | None, str]:
        """(that of the file, the one written here)."""
        ...

    def platform(self) -> tuple[dict[str, str], int]:
        """What the last pass over an installation said of itself, and its captions."""
        ...

    def save_platform(self, said: dict[str, str], rows: Iterable[tuple[str, str, str, str, str]]) -> tuple[int, int]:
        """(captions, packages)."""
        ...

    def platform_caption(self, schema: str, key: str, culture: str) -> str | None: ...

    def save_site(self, environment: str, at: str, columns: list[SiteColumn], schemas: list[SiteSchema]) -> None: ...

    def statistics(self) -> Statistics | None: ...
