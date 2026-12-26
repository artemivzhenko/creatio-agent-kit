"""Opening may raise FileNotFoundError or UnreadableFile. Diff and save propagate RefusedSave or FileExistsError."""

from datetime import datetime
from typing import Protocol


class Opened[Model](Protocol):
    model: Model

    def diff(self, now: datetime) -> str: ...

    def save(self, now: datetime) -> list[str]:
        """Paths written relative to the package, separated with /."""
        ...


class Repository[Model](Protocol):
    def open(self, name: str) -> Opened[Model]: ...

    def new(self, model: Model) -> Opened[Model]: ...
