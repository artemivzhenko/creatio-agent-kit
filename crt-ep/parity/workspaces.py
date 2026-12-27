"""Workspaces to index, made of the fixtures of the toolkits, for the parity cases and the tests of the index."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from run import TREES

TOOLS = TREES["current"]
FIXTURE_PACKAGES = 18
BROKEN_AT = 1_800_000_000  # the time of every damaged file: two copies are compared with their times


def fixture_workspace(target: Path, *only: str) -> Path:
    """Every package among the fixtures, one folder each; the kinds use one package name many times. `only`: these folders, for what needs no more."""
    packages = [path.parent for path in sorted(TOOLS.glob("*/tests/fixtures/*/descriptor.json"))]
    assert len(packages) >= FIXTURE_PACKAGES, f"{len(packages)} fixture packages, expected at least {FIXTURE_PACKAGES}"
    folders = {f"{package.parents[2].name}_{package.name}": package for package in packages}
    for name in only or folders:
        shutil.copytree(folders[name], target / "packages" / name, ignore=shutil.ignore_patterns(".creatio-index"))
    return target


def break_files(workspace: Path) -> list[str]:
    """Damage one file in each way an index meets; the paths from the folder of packages."""
    packages, broken = workspace / "packages", []

    def damage(pattern: str, change, number: int = 0) -> None:
        path = sorted(packages.glob(pattern))[number]
        content = change(path.read_bytes())
        if content is None:
            path.unlink()
        else:
            path.write_bytes(content)
            os.utime(path, (BROKEN_AT, BROKEN_AT))
        broken.append(path.relative_to(packages).as_posix())

    damage("objects_UsrPkg/Schemas/*/descriptor.json", lambda raw: None)
    damage("process_UsrPkg/Schemas/*/metadata.json", lambda raw: None)
    damage("process_UsrPkg/Schemas/*/metadata.json", lambda raw: raw[:400])
    damage("rules_UsrPkg/Schemas/*/metadata.json", lambda raw: b"\x98\xff" + raw)  # neither UTF-8 nor cp1251
    damage("dcm_UsrPkg/Schemas/*/descriptor.json", lambda raw: raw.replace(b"ManagerName", b"NoName"))
    damage("describe_UsrPkg/Files/cs/*.cs", lambda raw: raw + "// \u041f\u0440\u0438\u0432\u0435\u0442".encode("cp1251"))
    damage("describe_UsrPkg/Files/cs/*.cs", lambda raw: b"\x98\xff" + raw, 1)
    damage("pages_UsrPkg/Schemas/*/*.js", lambda raw: None)
    damage("pages_UsrDetailProbe/Resources/*/resource.en-US.xml", lambda raw: b"\x98\xff" + raw)
    damage("data_UsrPkg/Data/*/data.json", lambda raw: b"  ")
    damage("data_UsrPkg/Data/*/data.json", lambda raw: b'{"PackageData": [1,}', 1)
    damage("data_UsrPkg/Data/*/descriptor.json", lambda raw: None, 2)
    return broken
