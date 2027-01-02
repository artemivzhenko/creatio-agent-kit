"""The state of what nobody can replay yet, a page or rules, and of what has no copies, a process or a binding: its files as they are, one copy after the other.

Such a schema is equal when nothing but its place has changed. Put together it is another one, and that is right: who cannot be replayed cannot be proven.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence, Set

from .model import MODIFIED_ON
from .state import Reason, State, leaf, over

_OWNER = re.compile(rb'([AB][56](?<=[".](?:A5|B6))(?:"\s*:)?\s*")([0-9a-fA-F-]{36})(?=")')  # the two keys that say in which package something is. The UId of a package stands under no other one


def content_of(path: str, raw: bytes, packages: Set[str]) -> bytes:
    """What counts of a file of a schema, a script or a binding. Its own descriptor and metadata without the package they lie in and the day they were saved; every other file byte by byte. `path`: in the folder of the item.
    `packages`: the UIds of all that are here, before and then."""
    if path == "metadata.json":
        return _OWNER.sub(lambda found: found[1] if found[2].decode().lower() in packages else found[0], raw)
    if path == "descriptor.json":
        try:
            said = json.loads(raw.decode("utf-8-sig"))
            return json.dumps({part: {key: value for key, value in inside.items() if key != MODIFIED_ON} for part, inside in said.items()}, sort_keys=True).encode()
        except (ValueError, AttributeError, RecursionError):  # no JSON: then as it stands
            pass
    return raw


def descriptor_of(raw: bytes) -> State:
    """Of a package: every field but what it needs, which is in what its views see, and the day it was saved. ValueError or AttributeError when it is none."""
    said = json.loads(raw.decode("utf-8-sig"))
    return State({"descriptor": {part: {key: leaf(value) for key, value in inside.items() if key not in (MODIFIED_ON, "DependsOn")} if part == "Descriptor" else leaf(inside) for part, inside in said.items()}})


def state_of(copies: Sequence[Mapping[str, str]], texts: Iterable[Mapping[str, Mapping[str, str]]], why: Iterable[Reason] = ()) -> State:
    """`copies`: of each one its files and their digests."""
    return State({"copies": {str(number): dict(files) for number, files in enumerate(copies, 1)}, "texts": over(texts)}, tuple(why))
