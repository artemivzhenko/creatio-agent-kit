"""A site, as far as the index asks one."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class Site(Protocol):
    def site_rows(self, environment: str) -> Callable[[str], list[dict]]:
        """A function that takes a SQL text and gives its rows. Read-only. An environment nobody knows raises here, a failed statement in the call."""
        ...
