"""The rules of names: what the platform accepts as the name of a schema, a script, a binding, and when two names are the same one."""

from __future__ import annotations

import re

_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def is_name(text: str) -> bool:
    return bool(_NAME.fullmatch(text))


def folded(name: str) -> str:
    """The form two names are compared in, in any script. Only for that: it is not shown, and who an item is stays exact (`NodeId`).
    The store keeps names in this form: a change of the rule raises its `STORE_FORMAT`."""
    return name.lower()


def check_name(text: str, what: str = "schema") -> str:
    """The name itself, or a ValueError that says what it should have named."""
    if not is_name(text):
        raise ValueError(f"{text!r} is not a valid {what} name")
    return text
