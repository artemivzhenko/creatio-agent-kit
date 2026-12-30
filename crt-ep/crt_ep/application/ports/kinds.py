"""What the index asks of the kinds of schemas: only a reader of a kind can say it.

Who makes one binds it to a workspace. Every answer about one item comes with the inputs it was made from. A reader gets the disk only through what is
recorded there, and never the store: what is worked out from entries is answered when it is asked and is no row. So an item is made again when an input is
another, and nothing follows from that.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from crt_ep.domain.schema.identity import Identity, NodeId
from crt_ep.domain.schema.references import SchemaEdge


@dataclass(frozen=True)
class Item:
    """One schema, SQL script or C# file. What an exception kept a reader from saying has its default."""
    kind: str = "?"
    caption: str = ""
    summary: str = ""
    parent: str | None = None
    manager: str | None = None
    uid: str | None = None  # lower case
    edges: tuple[SchemaEdge, ...] | None = None  # None: the reader failed before them
    captions: dict[str, dict | list] = field(default_factory=dict)  # `columns`, `elements`, `parameters`, `rules`
    error: str = ""  # the item cannot be read: `<file>:<byte>: <type>: <message>`
    edges_error: str = ""  # only the edges are lost
    captions_error: str = ""  # only the captions are lost
    name: str | None = None  # as its descriptor says it


@dataclass(frozen=True)
class Hit:
    """A schema that a look-up found, with all a reader can take from it."""
    path: str  # its folder, `<package>/Schemas/<folder>`
    name: str
    uid: str
    base: str
    manager: str | None


@dataclass(frozen=True)
class Inputs:
    """What one answer was made from; it is computed again when any of this changed. Paths are written from the workspace folder with `/`.

    Not here is what the index gives by itself: the item's own files, the names of the whole workspace, the culture, the platform version. Nor what lies outside
    the folder of packages and the fetched bases: a file of the program is no input, any other makes the item not complete.
    """
    files: frozenset[str]  # opened, or asked for and there
    folders: frozenset[str]  # asked for and there
    absent: frozenset[str]  # asked for, opened or listed, and not there
    failed: frozenset[str]  # there, and did not open or was not there a moment before: to be tried again
    listed: Mapping[tuple[str, str], frozenset[str]]  # (folder, pattern): what was found; the reader gets it sorted
    lookups: Mapping[tuple[str, str | None], tuple[Hit, ...]]  # (name as names are compared or UId in lower case, manager): every copy found; () is a miss
    complete: bool  # False: something was read that cannot be written down here, so any change of the workspace counts


class Kinds(Protocol):
    def names(self) -> tuple[str, ...]:
        """The kinds in the order they are tried: another order can give an item another kind."""
        ...

    def stock_lookups(self, platform: str) -> frozenset[str]:
        """The look-ups among the objects of a platform version; "" is the newest."""
        ...

    def over(self, schemas: Mapping[str, Identity]) -> Readers:
        """`schemas`: those of the whole workspace by their place, `WorkspaceFiles.schemas`. A reader knows no other and looks for none on the disk."""
        ...


class Readers(Protocol):
    def build_item(self, node: NodeId, files: Iterable[str], culture: str, platform: str) -> tuple[Item, Inputs]:
        """The collection of the node decides the reader, never its name: another item can have the same. `files` are the item's own, from the package: an
        error is found again in them. A failure is in the item, never raised."""
        ...

    def object_named(self, name: str, platform: str) -> tuple[tuple[str, str | None], Inputs]:
        """(name, UId) of the object a data binding names; a name nobody knows comes back with None."""
        ...

    def own_columns(self, name: str) -> frozenset[str]:
        """The columns the workspace gives an object, over all its copies, without the inherited ones."""
        ...

