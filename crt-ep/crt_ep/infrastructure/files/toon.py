"""A dev DSL file from disk; what it says is read in `shared/toon.py`."""

from __future__ import annotations

from pathlib import Path

from crt_ep.shared.errors import UnreadableFile
from crt_ep.shared.toon import ToonError, read_blocks


def read_file(path: Path | str) -> list[list[list[str]]]:
    try:
        return read_blocks(Path(path).read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, ToonError) as error:
        raise UnreadableFile(Path(path), str(error)) from None
