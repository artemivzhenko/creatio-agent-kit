"""Sources for recipes, guides and platform facts."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RecipeFile:
    area: str
    folder: str
    path: str
    text: str | None
    error: str = ""


class Knowledge(Protocol):
    def files(self) -> Iterable[RecipeFile]:
        """Yield ordered recipes with per-file read errors. Traversal errors may propagate."""

    def version(self) -> tuple[int, float]:
        """Return the file count and newest modification time. Stat errors propagate."""

    def guide(self, name: str) -> str | None:
        """Return guide text or None if missing or outside the root. Read and decode errors propagate."""

    def records(self) -> list[dict]:
        """Read the ledger afresh. Read, decode and JSON errors propagate."""

    def evidence_path(self, card: str) -> str | None:
        """Return the active or archived kit-relative path or None if absent. Invalid card ids raise ValueError."""

    def evidence_text(self, path: str) -> str:
        """Read a resolved evidence path. Read and decode errors propagate."""

    def place(self) -> str:
        """Return the location for the overview. No file access is needed."""
