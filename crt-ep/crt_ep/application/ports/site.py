"""What the index takes from outside the workspace: the captions of an installation, and what a site has beyond the packages."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import NamedTuple, Protocol


class Installation(Protocol):
    place: str

    def version(self) -> str | None: ...

    def captions(self, cultures: set[str]) -> Iterator[tuple[str, str, str, str, str]]:
        """(package, schema, key, culture, text)."""
        ...


class SiteColumn(NamedTuple):
    """A column the table has and the workspace does not define; without a name, an object without a table."""
    package: str  # the package of the object
    object: str
    name: str | None = None
    type: str | None = None
    owner: str | None = None  # the package on the site that defines it
    caption: str | None = None


class SiteSchema(NamedTuple):
    name: str
    uid: str | None
    kind: str
    package: str
    caption: str | None


class Beyond(NamedTuple):
    columns: list[SiteColumn]
    schemas: list[SiteSchema]
    clashes: list[tuple[str, str, str]]  # name, UId on the site, UId in the workspace, or all of them when several schemas have the name


class Site(Protocol):
    environment: str

    def beyond(self, objects: dict[str, tuple[str, frozenset[str]]], schemas: dict[str, str], prefixes: set[str],
               caption: Callable[[str, str], str | None]) -> Beyond:
        """`objects`: name -> (package, the columns the workspace gives it); `schemas`: name -> UId; `caption(object, key)`: what an installation says."""
        ...
