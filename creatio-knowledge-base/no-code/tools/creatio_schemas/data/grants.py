"""Roles and the grant bindings a verb or a dev DSL file writes: the platform's stock roles, a role by name, the process-right binding."""

from __future__ import annotations

from pathlib import Path

from ..files import is_uid, new_uid
from . import DataBinding

STOCK_ROLES = {"All employees": "a29a3ba5-4b0d-de11-9a51-005056c00008", "All portal users": "720b771c-e7a7-4f31-9cfb-52cd21c3739f",
               "System administrators": "83a43ebc-f36b-1410-298d-001e8c82bcad"}


def role_id(role: str, env) -> tuple[str, str]:
    """(SysAdminUnit Id, name) of a role given as a GUID, a stock group name or - with an environment - a SysAdminUnit name."""
    for name, uid in STOCK_ROLES.items():
        if role.lower() in (name.lower(), uid):
            return uid, name
    if is_uid(role):
        return role.lower(), role
    if env is None:
        raise ValueError(f"role {role!r}: give its GUID, a stock group ({', '.join(STOCK_ROLES)}) or --env to look it up on the site")
    found = env.sql("select \"Id\", \"Name\" from \"SysAdminUnit\" where \"Name\" = '" + role.replace("'", "''") + "'")
    if len(found) != 1:
        raise ValueError(f"role {role!r}: {len(found)} SysAdminUnit rows on the site")
    return found[0]["Id"].lower(), found[0]["Name"]


def write_process_rights(target: Path, name: str, process_uid: str, roles: list[tuple[str, str]], run: bool) -> DataBinding:
    """The binding `name` (made when absent) with one SysProcessSchemaOperationRight row per (role Id, label); `run` is CanExecute."""
    if (Path(target) / "Data" / name).is_dir():
        binding = DataBinding(target, name)
    else:
        binding = DataBinding.create(target, name, "SysProcessSchemaOperationRight", ["RootProcessSchemaUId", "SysAdminUnit"], [],
                                     columns=["CanExecute", "Position", "Id"], by_uid=True, force_update=True)
    for uid, label in roles:
        binding.add_row({"RootProcessSchemaUId": process_uid, "SysAdminUnit": (uid, label), "Id": new_uid(), "Position": "0", "CanExecute": str(run).lower()})
    binding.save()
    return binding
