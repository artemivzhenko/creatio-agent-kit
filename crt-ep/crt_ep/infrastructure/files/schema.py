"""The files of a schema: Schemas/<Name>/{descriptor, metadata, properties}.json and Resources/<Name>.<suffix>/resource.<culture>.xml.

A kind gives the suffix of its resource folder (`Entity`, `Process`, `ClientUnit` ...). One with a file of its own adds a part to these.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path

from crt_ep.domain.schema.captions import Captions
from crt_ep.domain.schema.model import Schema

from .files import TextFile, read_text
from .formats import CAPTIONS, DIFF, JSON
from .store import Part, Stored, read_own_descriptor, read_part, read_root


def schema_files(schema: Schema, suffix: str) -> dict[str, Part]:
    folder = f"Schemas/{schema.name}"
    parts = {f"{folder}/metadata.json": Part(JSON if isinstance(schema.metadata, dict) else DIFF, schema.metadata),
             f"{folder}/descriptor.json": Part(JSON, {"Descriptor": schema.descriptor}, bom=True)}
    if schema.properties is not None:
        parts[f"{folder}/properties.json"] = Part(JSON, {"Properties": schema.properties}, bom=True)
    parts |= {_resource(schema.name, suffix, name): Part(CAPTIONS, culture, bom=True) for name, culture in schema.captions.cultures.items()}
    return parts


def stored_schema(package: Path, schema: Schema, suffix: str, sources: dict[str, TextFile] | None = None) -> Stored:
    """A schema ready to be saved; without sources it is a new one."""
    return Stored(Path(package), f"Schemas/{schema.name}", schema, partial(schema_files, suffix=suffix), sources or {})


def read_schema(package: Path, name: str, suffix: str) -> Stored:
    package, folder, sources = Path(package), f"Schemas/{name}", {}
    if not (package / folder / "metadata.json").is_file():
        raise FileNotFoundError(f"no schema {name} in {package}")
    is_whole = read_text(package / folder / "metadata.json").text.lstrip().startswith("{")
    schema = Schema(name, read_own_descriptor(package, f"{folder}/descriptor.json", "Descriptor", sources),
                    read_part(package, f"{folder}/metadata.json", JSON if is_whole else DIFF, sources),
                    read_captions(package, name, suffix, sources))
    if (package / folder / "properties.json").is_file():
        schema.properties = read_root(package, f"{folder}/properties.json", "Properties", sources)
    return stored_schema(package, schema, suffix, sources)


def read_descriptor(package: Path, name: str) -> dict:
    """The descriptor alone, for a search over many schemas."""
    return read_own_descriptor(Path(package), f"Schemas/{name}/descriptor.json", "Descriptor", {})


def read_captions(package: Path, name: str, suffix: str, sources: dict[str, TextFile] | None = None) -> Captions:
    sources = {} if sources is None else sources
    cultures = [path.name.removeprefix("resource.").removesuffix(".xml")
                for path in sorted((Path(package) / "Resources" / f"{name}.{suffix}").glob("resource.*.xml"))]
    return Captions({culture: read_part(Path(package), _resource(name, suffix, culture), CAPTIONS, sources) for culture in cultures})


def resource_folders(package: Path) -> dict[str, str]:
    """{schema name: suffix} of every resource folder of a package."""
    folder = Path(package) / "Resources"
    named = [path.name.rpartition(".") for path in sorted(folder.iterdir()) if path.is_dir()] if folder.is_dir() else []
    return {name: suffix for name, _, suffix in named if name}


def _resource(name: str, suffix: str, culture: str) -> str:
    return f"Resources/{name}.{suffix}/resource.{culture}.xml"
