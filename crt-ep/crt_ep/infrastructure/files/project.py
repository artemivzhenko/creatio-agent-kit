"""The one reader of `project.json`, the settings of a workspace."""

from __future__ import annotations

from pathlib import Path

from .files import UnreadableFile
from .formats import JSON
from .store import read_part


def read_project(folder: Path) -> dict:
    """The settings; {} when the workspace has none."""
    folder = Path(folder)
    if not (folder / "project.json").is_file():
        return {}
    settings = read_part(folder, "project.json", JSON, {})
    if not isinstance(settings, dict):
        raise UnreadableFile(folder / "project.json", "expected an object")
    return settings
