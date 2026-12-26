"""A SQL script the platform runs while it installs the package. The only module that knows the keys of the script's descriptor.

    descriptor  {UId, Name, DBEngineType, InstallType, ModifiedOnUtc, BackwardCompatibilityConfirmed, DependsOn}
    DependsOn   [{"UId", "Name"}] of other scripts (any package) that must run first

InstallType says at which point of the installation it runs, DBEngineType on which database engine (a script for another engine is skipped).
Values from the 8.x configuration designer: DBEngineType MSSql 0, Oracle 1, PostgreSql 2; InstallType BeforePackage 0, AfterPackage 1
(default), AfterSchemaData 2, UninstallApp 3.
"""

from __future__ import annotations

from dataclasses import dataclass

from crt_ep.domain.schema.identity import Identity, Reference
from crt_ep.domain.schema.model import MODIFIED_ON, identity_of
from crt_ep.domain.schema.names import check_name
from crt_ep.shared.text import plain_lines

ENGINES = {"mssql": 0, "oracle": 1, "postgresql": 2}
INSTALL_TYPES = {"before-package": 0, "after-package": 1, "after-data": 2, "uninstall-app": 3}


@dataclass
class SqlScript:
    name: str
    descriptor: dict
    body: str

    @property
    def identity(self) -> Identity:
        return identity_of(self.descriptor)

    @property
    def uid(self) -> str:
        return self.identity.uid

    @property
    def engine(self) -> str:
        """`postgresql`; a value nobody knows is given back as it stands."""
        return _word(ENGINES, self.descriptor.get("DBEngineType"))

    @property
    def install_type(self) -> str:
        return _word(INSTALL_TYPES, self.descriptor.get("InstallType"))

    @property
    def backward_compatible(self) -> bool | None:
        return self.descriptor.get("BackwardCompatibilityConfirmed")

    @property
    def depends_on(self) -> tuple[Reference, ...]:
        return tuple(Reference(item.get("UId") or "", item.get("Name") or "") for item in self.descriptor.get("DependsOn") or [])


def _word(words: dict[str, int], code) -> str:
    return next((word for word, known in words.items() if known == code), repr(code))


# ---------- changing ----------

def new_script(name: str, uid: str, body: str, engine: str = "postgresql", install: str = "after-package",
               backward_compatible: bool = False) -> SqlScript:
    """As the configuration designer writes it, its keys in the platform's order. The save fills in the date."""
    script = SqlScript(check_name(name, "script"), {"UId": uid, "Name": name, "DBEngineType": None, "InstallType": None, MODIFIED_ON: "",
                                                    "BackwardCompatibilityConfirmed": bool(backward_compatible), "DependsOn": []}, "")
    set_engine(script, engine)
    set_install_type(script, install)
    set_body(script, body)
    return script


def set_body(script: SqlScript, text: str) -> None:
    script.body = plain_lines(text)


def set_engine(script: SqlScript, engine: str) -> None:
    script.descriptor["DBEngineType"] = _code(ENGINES, engine, "engine")


def set_install_type(script: SqlScript, install: str) -> None:
    script.descriptor["InstallType"] = _code(INSTALL_TYPES, install, "install type")


def set_backward_compatible(script: SqlScript, on: bool) -> None:
    script.descriptor["BackwardCompatibilityConfirmed"] = bool(on)


def add_dependency(script: SqlScript, name: str, uid: str) -> None:
    """The same name again replaces the entry, and it goes last."""
    script.descriptor["DependsOn"] = [item for item in script.descriptor.get("DependsOn") or [] if item.get("Name") != name] + [{"UId": uid, "Name": name}]


def remove_dependency(script: SqlScript, name: str) -> None:
    if name not in [needed.name for needed in script.depends_on]:
        raise KeyError(f"{script.name} does not depend on {name}")
    script.descriptor["DependsOn"] = [item for item in script.descriptor["DependsOn"] if item.get("Name") != name]


def _code(words: dict[str, int], word: str, what: str) -> int:
    if word not in words:
        raise ValueError(f"unknown {what} {word}; one of {sorted(words)}")
    return words[word]
