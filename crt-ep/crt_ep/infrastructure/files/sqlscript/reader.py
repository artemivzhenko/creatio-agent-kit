"""The files of a SQL script: SqlScripts/<Name>/{descriptor.json, <Name>.sql}. The body is UTF-8 without a BOM."""

from __future__ import annotations

from pathlib import Path

from crt_ep.domain.schema.identity import resolve
from crt_ep.domain.schema.model import identity_of
from crt_ep.domain.sqlscript.model import SqlScript
from crt_ep.infrastructure.files.files import TextFile
from crt_ep.infrastructure.files.formats import JSON, TEXT
from crt_ep.infrastructure.files.store import FileRepository, Part, Stored, read_own_descriptor, read_part


def script_files(script: SqlScript) -> dict[str, Part]:
    folder = _folder(script.name)
    return {f"{folder}/descriptor.json": Part(JSON, {"SqlScript": script.descriptor}, bom=True), f"{folder}/{script.name}.sql": Part(TEXT, script.body)}


def stored_script(package: Path, script: SqlScript, sources: dict[str, TextFile] | None = None) -> Stored[SqlScript]:
    """A script ready to be saved; without sources it is a new one. One read without its .sql file gets it with its first body."""
    sources = sources or {}
    is_new, body = not sources, f"{_folder(script.name)}/{script.name}.sql"

    def files(script: SqlScript) -> dict[str, Part]:
        return {path: part for path, part in script_files(script).items() if is_new or path != body or script.body or body in sources}

    return Stored(Path(package), _folder(script.name), script, files, sources)


def read_script(package: Path, name: str) -> Stored[SqlScript]:
    package, folder, sources = Path(package), _folder(name), {}
    if not (package / folder / "descriptor.json").is_file():
        raise FileNotFoundError(f"no SQL script {name} in {package}")
    descriptor = read_own_descriptor(package, f"{folder}/descriptor.json", "SqlScript", sources)
    body = read_part(package, f"{folder}/{name}.sql", TEXT, sources) if (package / folder / f"{name}.sql").is_file() else ""
    return stored_script(package, SqlScript(name, descriptor, body), sources)


def scripts(package: Path) -> FileRepository[SqlScript]:
    return FileRepository(package, read_script, stored_script)


def read_scripts(package: Path) -> list[Stored]:
    return [read_script(package, path.parent.name) for path in sorted((Path(package) / "SqlScripts").glob("*/descriptor.json"))]


def script_uids(packages: Path, name: str) -> list[str]:
    """All logical UIds for a script name across packages, in sorted order."""
    relative = f"{_folder(name)}/descriptor.json"
    return resolve(name, (identity_of(read_own_descriptor(path.parents[2], relative, "SqlScript", {}))
                          for path in Path(packages).glob(f"*/{relative}")))


def _folder(name: str) -> str:
    return f"SqlScripts/{name}"
