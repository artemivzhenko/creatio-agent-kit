"""A local installation of the platform: its version, and the captions of the base schemas the workspace does not hold.

`project.json` `paths.platform` names it: its root, its `Packages` folder (one `<Package>.gz` archive per package, the delivery form) or a folder of
package folders with `Resources/` (`Terrasoft.Configuration/Pkg` of a file-system install). Read are the strings `Caption`, `Columns.<Name>.Caption`
and `LocalizableStrings.<Name>.Value` of `Resources/<Schema>.Entity` and `<Schema>.ClientUnit`.

An archive is gzip of records: an int32 count of UTF-16 characters, the name (`Resources\\X.Entity\\resource.en-US.xml`), an int32 byte length, the bytes.
"""

from __future__ import annotations

import gzip
import json
import re
import struct
from collections.abc import Callable, Iterator
from pathlib import Path
from xml.sax.saxutils import unescape

_ITEM_RE = re.compile(r'<Item Name="([^"]*)"(?: [A-Za-z]+="[^"]*")*? Value="([^"]*)" />')
_UNESCAPE = {"&quot;": '"', "&apos;": "'", "&#xA;": "\n", "&#xD;": "\r", "&#x9;": "\t"}
_RES_RE = re.compile(r"^Resources[\\/]([^\\/]+)\.(Entity|ClientUnit)[\\/]resource\.([A-Za-z-]+)\.xml$")
_VERSION_RE = re.compile(rb"F\x00i\x00l\x00e\x00V\x00e\x00r\x00s\x00i\x00o\x00n\x00\x00\x00(?:\x00\x00)?((?:[0-9.]\x00)+)")


class Installation:
    """`read`: a text file of the platform, as `infrastructure/files` reads one."""

    def __init__(self, folder: Path, read: Callable[[Path], str]):
        self.folder, self.read = Path(folder), read
        self.place = str(self.folder.resolve())

    def version(self) -> str | None:
        return version_of(self.folder, self.read)

    def captions(self, cultures: set[str]) -> Iterator[tuple[str, str, str, str, str]]:
        return rows(self.folder, cultures, self.read)


def _wanted(key: str, kind: str) -> bool:
    if kind == "Entity":
        return key == "Caption" or (key.startswith("Columns.") and key.endswith(".Caption"))
    return key == "Caption" or (key.startswith("LocalizableStrings.") and key.endswith(".Value"))


def archive(path: Path):
    """(name, bytes) of every record of a package archive."""
    with gzip.open(path) as f:
        while True:
            head = f.read(4)
            if len(head) < 4:
                return
            name = f.read(struct.unpack("<i", head)[0] * 2).decode("utf-16-le")
            yield name, f.read(struct.unpack("<i", f.read(4))[0])


def _source(platform: Path) -> tuple[str, list[Path]]:
    """("gz", archives) or ("folders", package folders) of the install path."""
    for p in (platform, platform / "Packages"):
        gz = sorted(p.glob("*.gz")) if p.is_dir() else []
        if gz:
            return "gz", gz
    folders = sorted(d for d in platform.iterdir() if (d / "Resources").is_dir()) if platform.is_dir() else []
    if not folders:
        raise FileNotFoundError(f"{platform}: no <Package>.gz archives and no package folders with Resources/ (paths.platform in project.json)")
    return "folders", folders


def version_of(platform: Path, read: Callable[[Path], str]) -> str | None:
    """The install's version: `Terrasoft.Core.dll`'s FileVersion found at or above `platform`, else CrtCore's PackageVersion."""
    for d in [platform, *platform.parents][:4]:
        for dll in (d / "Terrasoft.WebApp" / "bin" / "Terrasoft.Core.dll", d / "bin" / "Terrasoft.Core.dll"):
            if dll.is_file():
                m = _VERSION_RE.search(dll.read_bytes())
                if m:
                    return m.group(1).decode("utf-16-le")
    kind, items = _source(platform)
    for item in items:
        if item.name in ("CrtCore", "CrtCore.gz"):
            text = next((b.decode("utf-8-sig") for n, b in archive(item) if n == "descriptor.json"), None) if kind == "gz" \
                else read(item / "descriptor.json")
            return json.loads(text)["Descriptor"].get("PackageVersion") if text else None
    return None


def rows(platform: Path, cultures: set[str], read: Callable[[Path], str]):
    """(package, schema, key, culture, text) of the install's object and client schema strings in `cultures`."""
    kind, items = _source(platform)
    for item in items:
        package = item.name[:-3] if kind == "gz" else item.name
        if kind == "gz":
            entries = ((n, b) for n, b in archive(item))
        else:
            entries = ((p.relative_to(item).as_posix(), p) for p in sorted((item / "Resources").glob("*/resource.*.xml")))
        for name, content in entries:
            m = _RES_RE.match(name)
            if not m or m.group(3) not in cultures:
                continue
            text = content.decode("utf-8-sig", "replace") if isinstance(content, bytes) else read(content)
            for key, value in _ITEM_RE.findall(text):
                if _wanted(key, m.group(2)):
                    yield package, m.group(1), key, m.group(3), unescape(value, _UNESCAPE)


def platform_version(settings: dict, folder: Path, read: Callable[[Path], str]) -> str:
    """`environment.platformVersion` of a project (a short `8.3.2` becomes the full version of the `paths.platformBin` binaries when they
    are that version), else the binaries' version, else ""."""
    wanted = str((settings.get("environment") or {}).get("platformVersion") or "")
    binaries = (settings.get("paths") or {}).get("platformBin")
    if len(wanted.split(".")) >= 4 or not binaries:
        return wanted
    found = version_of(folder.resolve() / binaries, read) or ""
    return found if found and (not wanted or found == wanted or found.startswith(wanted + ".")) else wanted
