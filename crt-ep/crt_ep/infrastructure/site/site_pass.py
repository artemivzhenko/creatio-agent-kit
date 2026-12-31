"""What a site has beyond the workspace: columns of its tables and schemas of its prefixes (S31-T10, T11). Three read-only statements:

    columns   information_schema.columns of every object's table of the index, one statement for all of them
    owners    SysLocalizableValue keys `Columns.<Name>.Caption` of those objects' SysSchema copies: the package that captions a
              column is the layer that defines it (an own copy before a replacing one); the caption in the site's PrimaryCulture
    schemas   SysSchema rows whose name starts with a prefix of the workspace and that no workspace package defines

A column of the table that the workspace does not define (a lookup `XId` is the workspace's `X`) is beyond it; one with no caption key anywhere has
no owner (a physical column from a SQL script, a designer leftover).
"""

from __future__ import annotations

from collections.abc import Callable

from crt_ep.application.ports.site import Beyond, SiteColumn, SiteSchema
from crt_ep.domain.schema.names import folded

MANAGER_KINDS = {"EntitySchemaManager": "object", "ClientUnitSchemaManager": "client", "ProcessSchemaManager": "process",
                 "SourceCodeSchemaManager": "source", "ProcessUserTaskSchemaManager": "user-task", "DcmSchemaManager": "dcm",
                 "AddonSchemaManager": "addon", "CampaignSchemaManager": "campaign"}


class SiteBeyond:
    """`connect` opens the site when the pass begins: an environment nobody knows is an error of the pass, not of the refresh."""

    def __init__(self, environment: str, connect: Callable[[str], Callable[[str], list[dict]]]):
        self.environment, self.connect = environment, connect

    def beyond(self, objects: dict[str, tuple[str, frozenset[str]]], schemas: dict[str, str], prefixes: set[str],
               caption: Callable[[str, str], str | None]) -> Beyond:
        sql = self.connect(self.environment)
        tables: dict[str, list[dict]] = {}
        for row in sql(columns_sql(objects)) if objects else []:
            tables.setdefault(row["object"], []).append(row)
        owners = _owners(sql(owners_sql(objects)) if objects else [])
        columns = [column for name, (package, known) in sorted(objects.items()) for column in _columns(package, name, known, tables.get(name), owners, caption)]
        here: dict[str, set[str]] = {}  # two schemas can differ by the case of the name alone; "" says no UId
        for name, uid in schemas.items():
            here.setdefault(folded(name), set()).add(uid)
        only_there, clashes = [], []
        for row in sql(schemas_sql(prefixes)) if prefixes else []:
            uid, name = str(row["uid"]).lower(), row["name"]
            if folded(name) not in here:
                only_there.append(SiteSchema(name, uid, MANAGER_KINDS.get(row["manager"], row["manager"]), row["package"], row["caption"] or None))
            elif (known := here[folded(name)] - {""}) and uid not in known:
                clashes.append((name, uid, ", ".join(sorted(known))))
        return Beyond(columns, only_there, sorted(clashes))


def _owners(rows: list[dict]) -> dict[tuple[str, str], tuple[str, str | None]]:
    """{(object as names are compared, column): (the package that defines it, its caption)}. The definer is an own schema before a replacing copy, the deepest one
    first (the parent that adds it); the caption is that of the shallowest one (the layer the user sees last)."""
    owners: dict[tuple[str, str], tuple[str, str | None]] = {}

    def key(row: dict) -> tuple[str, str]:
        return folded(row["object"]), row["key"][len("Columns."):-len(".Caption")]

    for row in sorted(rows, key=lambda r: (str(r["replacing"]).lower() == "true", -int(r["depth"] or 0), r["package"])):
        owners.setdefault(key(row), (row["package"], None))
    for row in sorted(rows, key=lambda r: (int(r["depth"] or 0), r["package"], r.get("caption") or "")):
        if row.get("caption") and owners[key(row)][1] is None:
            owners[key(row)] = (owners[key(row)][0], row["caption"])
    return owners


def _columns(package: str, name: str, known: frozenset[str], table: list[dict] | None, owners: dict, caption: Callable[[str, str], str | None]) -> list[SiteColumn]:
    if not table:
        return [SiteColumn(package, name)]
    found = []
    for row in table:
        column = row["column"]
        lookup = row["type"] == "uuid" and column.endswith("Id") and column != "Id"
        said = column[:-2] if lookup else column
        if said in known or column in known:
            continue
        owner, text = owners.get((folded(name), said), (None, None))
        found.append(SiteColumn(package, name, said, _type(row, lookup), owner, caption(name, f"Columns.{said}.Caption") if text is None else text))
    return found


def _type(row: dict, lookup: bool) -> str:
    if lookup:
        return "Lookup"
    return row["type"] + (f"({row['length']})" if row.get("length") not in (None, "") else "")


def quote(text) -> str:
    """A text as a SQL string literal."""
    return "'" + str(text).replace("'", "''") + "'"


def _in(names) -> str:
    return ", ".join(quote(n) for n in sorted(names)) or "''"


def columns_sql(objects) -> str:
    return ('select table_name::text "object", column_name::text "column", data_type::text "type", character_maximum_length::text "length" '
            f"from information_schema.columns where table_schema = current_schema() and table_name in ({_in(objects)}) order by 1, 2")


def owners_sql(objects) -> str:
    """The caption keys of every copy of the objects and of their parents (`ParentId` up: a lookup's `Name` is BaseLookup's), with
    the depth of that schema below the object."""
    return f"""with recursive chain (object, id, parent, depth) as (
  select s."Name", s."Id", s."ParentId", 0 from "SysSchema" s where s."ManagerName" = 'EntitySchemaManager' and s."Name" in ({_in(objects)})
  union
  select c.object, p."Id", p."ParentId", c.depth + 1 from chain c join "SysSchema" p on p."Id" = c.parent where c.depth < 30)
select c.object::text "object", l."Key"::text "key", p."Name"::text "package", s."ExtendParent"::text "replacing", max(c.depth)::text "depth",
  max(case when l."SysCultureId" = (select v."GuidValue" from "SysSettingsValue" v join "SysSettings" ss on ss."Id" = v."SysSettingsId"
    where ss."Code" = 'PrimaryCulture' limit 1) then l."Value" end)::text "caption"
from chain c
join "SysSchema" s on s."Id" = c.id
join "SysLocalizableValue" l on l."SysSchemaId" = s."Id"
join "SysPackage" p on p."Id" = l."SysPackageId"
where l."Key" like 'Columns.%.Caption'
group by 1, 2, 3, 4"""


def schemas_sql(prefixes) -> str:
    like = " or ".join(f's."Name" like {quote(p + "%")}' for p in sorted(prefixes)) or "false"
    return f"""select s."Name"::text "name", s."UId"::text "uid", s."ManagerName"::text "manager", p."Name"::text "package",
  coalesce(s."Caption", '')::text "caption"
from "SysSchema" s join "SysPackage" p on p."Id" = s."SysPackageId"
where not s."ExtendParent" and ({like})
order by 1"""
