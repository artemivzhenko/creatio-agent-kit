"""Shared rendering callbacks and helpers for both doors."""

from collections.abc import Callable

# call(action, None) gives the action name alone for use in prose, call(None, args) the arguments alone.
Call = Callable[[str | None, str | None], str]
Cut = Callable[[str, str], str]

DEFAULT_LIMIT = 40


def uncut(action: str, text: str) -> str:
    return text


def render(action: str, lines: list[str], cut: Cut = uncut) -> str:
    """Join lines and pass the answer through the door's `cut`."""
    return cut(action, "\n".join(lines))


def default_call(name: str | None, args: str | None) -> str:
    if name is None:
        return args or ""
    return f"{name}({args})" if args else name
