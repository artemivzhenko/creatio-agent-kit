"""The one reader of `project.json`, the settings of a workspace, and what its keys mean."""

from __future__ import annotations

from pathlib import Path

from crt_ep.shared.errors import UnreadableFile
from crt_ep.shared.text import is_text

from .formats import JSON
from .store import read_part


def read_project(folder: Path) -> dict:
    """The settings; {} when the workspace has none."""
    file = Path(folder) / "project.json"
    return read_settings(file) if file.is_file() else {}


def read_settings(file: Path) -> dict:
    settings = read_part(file.parent, file.name, JSON, {})
    if not isinstance(settings, dict):
        raise UnreadableFile(file, "expected an object")
    return settings


def usable_settings(folder: Path) -> dict:
    """For what a broken file must not stop: {} as well when it cannot be read."""
    try:
        return read_project(folder)
    except (OSError, UnreadableFile):
        return {}


def architecture_of(settings: dict, folder: Path) -> Path:
    """Where the levels and the map are: as `paths.architecture` says, from the folder of the project, or beside it."""
    paths = settings.get("paths")
    named = paths.get("architecture") if isinstance(paths, dict) else None
    return Path(folder) / (named if is_text(named) and named else "architecture.json")


def culture_of(settings: dict) -> str | None:
    """The tie-break of the primary culture."""
    value = settings.get("culture")
    return value if is_text(value) and value else None


def prefixes_of(settings: dict) -> set[str]:
    """Those of the names of the workspace, when the project says them; anything but a list of texts counts as not given."""
    value = settings.get("prefixes")
    return set(value) if isinstance(value, list) and all(is_text(prefix) and prefix for prefix in value) else set()


def installation_of(settings: dict, folder: Path) -> Path | None:
    """`paths.platform`, from the folder of the project."""
    paths = settings.get("paths")
    value = paths.get("platform") if isinstance(paths, dict) else None
    return folder / value if isinstance(value, str) and value else None
