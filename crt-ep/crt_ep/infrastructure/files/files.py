"""Text files as Creatio writes them: with or without a BOM, CRLF or LF, and an old C# file in the Windows code page."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

BOM = "\ufeff"


class UnreadableFile(ValueError):
    """A file that cannot be read whole, be it text, JSON, a diff or XML. No model is made of it."""

    def __init__(self, path: Path, reason: str):
        super().__init__(f"{path}: {reason}")
        self.path, self.reason = path, reason


@dataclass(frozen=True)
class TextFile:
    text: str  # with its own line ends, without the BOM
    bom: bool
    encoding: str = "utf-8"  # or cp1251; it is always written as UTF-8


def read_text(path: Path) -> TextFile:
    return decode_text(Path(path).read_bytes(), path)


def decode_text(raw: bytes, path: Path) -> TextFile:
    """`read_text` for bytes already in hand: a search looks at them first and leaves binary files alone."""
    encoding = "utf-8"
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):  # cp1251 would take every byte of it and make letters of the BOM
        raise UnreadableFile(Path(path), "UTF-16; the platform reads UTF-8")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text, encoding = raw.decode("cp1251"), "cp1251"
        except UnicodeDecodeError as error:  # one of the bytes cp1251 leaves undefined
            raise UnreadableFile(Path(path), f"{type(error).__name__}: {error}") from None
    return TextFile(text.removeprefix(BOM), text.startswith(BOM), encoding)


def write_text(path: Path, file: TextFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((BOM if file.bom else "") + file.text, encoding="utf-8", newline="")
