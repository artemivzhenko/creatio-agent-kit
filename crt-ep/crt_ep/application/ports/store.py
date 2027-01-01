"""What the index remembers, and the facts it answers from. Who makes a store binds it to a workspace and to the packages of the call."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import NamedTuple, Protocol, TypedDict

from crt_ep.application.ports.files import Stats
from crt_ep.application.ports.site import SiteColumn, SiteSchema
from crt_ep.domain.package.model import Package
from crt_ep.domain.schema.identity import NodeId
from crt_ep.domain.schema.layers import Layer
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
    reasons: dict[str, str]
    deps: list[dict]
    deps_error: str
    unread: list[str]  # the files that did not open for it
    columns: dict[str, str | None] | list[str]  # the captions of an object; the names of a binding
    elements: list[dict]
    parameters: dict[str, str | None]
    rules: dict[str, str | None]
    captions_error: str
    manager: str | None
    uid: str | None
    identity: list[str]  # of a schema and a script: its UId in lower case ("": none) and its name, as its descriptor says them
    layer: list[str | None]  # of a schema: the fields of `Layer` behind its node
    traits: list[str]  # of an object and a process: the words of their `traits.py`
    lookups: list[list[str]]  # of an object: [a column, by its name or its UId; the UId of the object it looks up]
    defaults: list[list[str]]  # of an object, UIds: [the object a column looks up, or ""; the record it has as a default]
    records: list[str]  # of a binding, the UIds of those it brings
    resources: Resources
    error: str
    made_from: MadeFrom  # it has a column of its own and is no part of an answer
    schema: str | None  # the object a binding fills
    rows: int
    keys: list[dict]


# What a head promises of the rows it was saved or confirmed with. The refresh writes the first three, and nobody but the refresh reads them:
#   strings  the digest of the resource files, those of no item as well: while it is the same, `cultures` need not be counted again. "": one of them did not open
#   names    the digest of the table of names every text was matched with: with another one they are matched again
#   seen     the digest of the look every item is in line with. A look with this digest leaves nothing to do. It promises the items and what the descriptor says; `culture`
#            hangs on the project as well, which the look does not have, and is asked for beside it. "": ask each item
#   save     the store's own: no two saves have the same, so `confirm` knows whether the rows are still those the head was read with. A new head has none

class Head(TypedDict, total=False):
    """What the index knows of a package."""
    # of its descriptor
    package: str
    version: str | None
    depends_on: list[str]
    uid: str
    depends_on_uids: list[str]  # of the same packages in the same order
    descriptor: list[int]  # its size and time in the look
    unseen: str  # only in the store of one call: why it could not be looked at, or "". What is here is then of an earlier call. Only `inventory` asks for it and leaves the package out: a plan may not be made of it. The other questions answer from it, and their answer begins with `Refreshed.unseen`
    # how it was built
    registry: str
    platform: str
    culture: str
    cultures: dict[str, int]
    built: str
    seconds: float
    # the promise
    strings: str
    names: str
    seen: str
    save: str


class Store(Protocol):
    """For the refresh."""
    refusals: tuple[type[Exception], ...]  # what `save` and `reading` raise when the store cannot be used here

    def head(self, package: str) -> Head:
        """{} for a package it does not know, or that an older format holds."""
        ...

    def files(self, package: str) -> dict[NodeId, Stats]: ...

    def entries(self, package: str) -> dict[NodeId, Entry]: ...

    def save(self, package: str, head: Head, entries: dict[NodeId, Entry]) -> None:
        """All of a package at once, or nothing."""
        ...

    def made_from(self, package: str) -> dict[NodeId, MadeFrom]: ...

    def reading(self) -> AbstractContextManager[None]:
        """What is asked in it is answered from one state of the store, whoever saves meanwhile; a store that is not there is an empty one to its end, and one
        that does not answer is a refusal. No `save` in it."""
        ...

    def confirm(self, heads: dict[str, Head]) -> None:
        """New heads for packages whose rows stand. Rows that were saved since the head was read keep theirs. A refusal is no matter: the next call looks again."""
        ...

    def packages(self) -> set[str]:
        """All it has, those of the call and others."""
        ...

    def forget(self, packages: set[str]) -> None:
        """Their rows and their heads, at once. A refusal is no matter: the next call does it."""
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
    reason: str


class ItemFiles(NamedTuple):
    node: NodeId
    kind: str
    paths: list[str]


class SiteHit(NamedTuple):
    environment: str
    at: str
    schema: SiteSchema


ALL, REFERENCES = "all", "its references"  # what is missing of an item


class ItemFact(NamedTuple):
    node: NodeId
    kind: str
    uid: str  # of a schema and a script, in lower case: what an edge names. "": it does not say, or nobody knows in this call
    name: str  # of the same, as the descriptor says it: what a schema is mentioned by. A script and a C# file are mentioned by the name of the node
    traits: tuple[str, ...]
    lookups: tuple[tuple[str, str], ...]  # of an object
    defaults: tuple[tuple[str, str], ...]
    records: tuple[str, ...]  # of a binding, those somebody has as a default
    layer: Layer | None  # of a schema; None when it does not say whose it is or nobody knows in this call, and for every other item
    missing: str  # "", or one of the two above


class Mention(NamedTuple):
    """One item refers to another one by name; `is_confirmed` says whether the reason is a sure one."""
    node: NodeId
    name: str
    reason: str


class Inventory(NamedTuple):
    """All there is, for who asks about everything at once."""
    packages: dict[str, Package]  # by their folders, with what the index knows of a descriptor: who it is and what it needs
    items: list[ItemFact]
    edges: list[Dependent]
    mentions: list[Mention]
    withheld: tuple[str, ...]  # packages that were asked for and cannot be given: not looked at in this call, or not in the store. Nothing above is of them


class Facts(Protocol):
    """For the questions: rows of the packages of the call, in their order. A question about one name has its own method, and takes its rows by an index; one about everything is `inventory`: what it has to say more is a key of `Entry` and a field of its rows, no second method and no fifth list. An edge and a reference name their target and not its package, so every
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

    def referrer_counts(self) -> dict[str, tuple[int, int]]:
        """By the name they use, as names are compared: `(confirmed, uncertain)`. An item that spells one in two ways counts once, by its surest reason."""
        ...

    def unreadable(self) -> dict[NodeId, str]:
        """Item -> its kind."""
        ...

    def half_read(self) -> dict[NodeId, str]:
        """Item -> its kind, of the readable ones whose references may be more than they say: the edges could not be taken, or a file did not open."""
        ...

    def files_of(self, kind: str = "") -> list[ItemFiles]: ...

    def on_sites(self, name: str) -> list[SiteHit]: ...

    def inventory(self) -> Inventory:
        """A fixed number of statements. Asked inside `reading` it is of one state, with whatever else is asked there."""
        ...


class WholeStore(Store, Facts, Protocol):
    """One that is filled and then asked."""


@dataclass(frozen=True)
class Statistics:
    """The size of a store."""
    kilobytes: float
    format: str
    fts5: bool
    platform: str
    rows: dict[str, int | None]  # table -> rows; None for a table that is not there
    packages: list[tuple[str, str, int]]  # name, time of the refresh, unreadable items


class PassStore(Protocol):
    """For the command `index`: what the two passes write, and what is said about the store."""
    place: str
    log: str  # the file with the errors of every refresh
    reset: str  # why the file was not one of ours and is made anew

    def platform(self) -> tuple[dict[str, str], int]:
        """What the last pass over an installation said of itself, and its captions."""
        ...

    def save_platform(self, said: dict[str, str], rows: Iterable[tuple[str, str, str, str, str]]) -> tuple[int, int]:
        """(captions, packages)."""
        ...

    def platform_caption(self, schema: str, key: str, culture: str) -> str | None: ...

    def save_site(self, environment: str, at: str, columns: list[SiteColumn], schemas: list[SiteSchema]) -> None: ...

    def statistics(self) -> Statistics | None: ...
