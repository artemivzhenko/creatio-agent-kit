"""Does the site hold what the package installs beyond its schemas (S67-T06): SQL scripts, indexes, rights bindings. Read-only.

    script <Name>: same | differs (body|install type[, site older]) | not on site | site-only
    index <Name> on <Table>: present | missing | differs (columns: site <a>, package <b>) | site-only
    rights <Subject> (<Table>): same | site has N rows the package does not (<roles>) | package has N rows the site does not (<roles>)

A script is compared by the md5 of `SysPackageSqlScript.Body` against `<Name>.sql` (CRLF/LF and a BOM forgiven). An index is
declared by an object schema of the package (`D6`) or by a `create index` of a package script; an index on the package's tables
that neither declares and whose name is not the platform's (`PK...`, `I` + a generated hash) is `site-only` - hand-run SQL.
Rights: the rows of the package's `SysEntitySchemaOperationRight_*`, `SysEntitySchemaRecordDefRight_*`,
`SysEntitySchemaColumnRight_*` and `SysAdminOperationGrantee_*` bindings against the live rows of the same subject; for an object the
package owns, rows on the site with no binding are counted too. Record rights (`Sys<Object>Right`) are data, not package files:
not compared.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .records import quote

SCRIPTS_SQL = ('select s."Name"::text "name", s."InstallType" "install", md5(s."Body")::text "md5", '
               "to_char(s.\"ModifiedOn\", 'YYYY-MM-DD HH24:MI:SS') \"at\" "
               'from "SysPackageSqlScript" s join "SysPackage" p on p."Id" = s."SysPackageId" where p."Name" = {package}')
INDEXES_SQL = 'select tablename::text "table", indexname::text "name", indexdef::text "def" from pg_indexes where tablename in ({tables})'
CREATE_INDEX = re.compile(r'create\s+(?:unique\s+)?index\s+(?:concurrently\s+)?(?:if\s+not\s+exists\s+)?"?(\w+)"?\s+on\s+(?:only\s+)?'
                          r'(?:"?public"?\.)?"?(\w+)"?\s*(?:using\s+\w+\s*)?\(((?:[^()]|\([^()]*\))*)\)', re.I)
# shortcut: a platform index is told by its name - PK or I, then a 24-28 character hash with a digit and never the table's name
# (8.3.2: `I55YvZ9yv1fiJ2GHpcCVqtFClBRI`); a hand-made index named like that passes as the platform's, a hash without a digit is site-only
PLATFORM_INDEX = re.compile(r"(PK|I)(?=[0-9A-Za-z]*\d)[0-9A-Za-z]{24,28}")


def _platform(name: str, table: str) -> bool:
    return bool(PLATFORM_INDEX.fullmatch(name)) and table.lower() not in name.lower()
# the binding table -> its subject column, then the columns that make one right; a lookup column is `<Name>Id` in the table
RIGHTS = {
    "SysEntitySchemaOperationRight": ("SubjectSchemaUId", ("SysAdminUnit", "CanRead", "CanAppend", "CanEdit", "CanDelete")),
    "SysEntitySchemaRecordDefRight": ("SubjectSchemaUId", ("AuthorSysAdminUnit", "GranteeSysAdminUnit", "Operation", "RightLevel")),
    "SysEntitySchemaColumnRight": ("SubjectSchemaUId", ("SubjectColumnUId", "SysAdminUnit", "RightLevel")),
    "SysAdminOperationGrantee": ("SysAdminOperation", ("SysAdminUnit", "CanExecute")),
}
LOOKUPS = {"SysAdminUnit", "AuthorSysAdminUnit", "GranteeSysAdminUnit", "SysAdminOperation"}
GOOD = ("same", "present")


def _db(column: str) -> str:
    return column + "Id" if column in LOOKUPS else column


def _value(v) -> str:
    return ("true" if v else "false") if isinstance(v, bool) else str(v if v is not None else "").lower()


def _descriptor(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return next(iter(data.values())) if len(data) == 1 else data


def _ms(literal) -> datetime | None:
    m = re.search(r"Date\((\d+)", str(literal or ""))
    return datetime.fromtimestamp(int(m.group(1)) / 1000, timezone.utc).replace(tzinfo=None) if m else None


def _columns(text: str) -> str:
    """An index's column list compared loosely: quotes, `public.`, `NULLS FIRST/LAST`, `ASC` and blanks dropped, lower case."""
    text = re.sub(r"\s+nulls\s+(first|last)|\s+asc\b|::text", "", text, flags=re.I)
    return re.sub(r'["\s]', "", text).lower()


def _same_body(site_md5: str, data: bytes) -> bool:
    from .verify import _compare
    return any(_compare(site_md5, d) in (None, "line endings") for d in {data, data.removeprefix(b"\xef\xbb\xbf")})


def scripts(package: Path, rows_of) -> list[str]:
    """One line per SQL script of the package, then `site-only` for the package's scripts on the site with no folder here."""
    from .workspace import Package
    site = {r["name"]: r for r in rows_of(SCRIPTS_SQL.format(package=quote(Package(package).name)))}
    out = []
    for desc in sorted(package.glob("SqlScripts/*/descriptor.json")):
        name = desc.parent.name
        row, data = site.pop(name, None), (desc.parent / f"{name}.sql").read_bytes() if (desc.parent / f"{name}.sql").is_file() else b""
        if row is None:
            out.append(f"script {name}: not on site")
            continue
        d = _descriptor(desc)
        what = [w for w, bad in (("body", not _same_body(str(row.get("md5") or ""), data)),
                                 ("install type", str(row.get("install")) != str(d.get("InstallType")))) if bad]
        mine, at = _ms(d.get("ModifiedOnUtc")), str(row.get("at") or "")
        older = bool(what and mine and at and datetime.fromisoformat(at) < mine.replace(microsecond=0))
        out.append(f"script {name}: " + (f"differs ({', '.join(what)}{', site older' if older else ''})" if what else "same"))
    return out + [f"script {name}: site-only" for name in sorted(site)]


def _schema_indexes(package: Path) -> list[tuple[str, str, str | None]]:
    """(name, table, columns or None) of every index the package's object schemas declare (`D6`)."""
    from .entity.schema import EntitySchema
    from .push import _schemas
    out = []
    for folder in _schemas(package, "EntitySchemaManager"):
        schema = EntitySchema(package, folder.name)
        eff = schema.effective
        items = (eff or {}).get("D6") or ([] if schema.full or schema.delta is None else schema.delta.added_items("MetaData.Schema.D6"))
        names = {c["UId"]: c["A2"] + ("Id" if c.get("S2") in _lookup_types() else "") for c in schema.columns()}
        for idx in items or []:
            cols = [names.get(c.get("G1")) for c in idx.get("F4") or []]
            out.append((idx["A2"], folder.name, ",".join(cols).lower() if cols and all(cols) else None))
    return out


def _lookup_types() -> set[str]:
    from .data.binding import LOOKUP_TYPES
    return LOOKUP_TYPES


def indexes(package: Path, rows_of) -> list[str]:
    """One line per declared index (schemas, then scripts), then `site-only` for the other non-platform indexes on the package's tables."""
    from .push import _schemas
    declared = _schema_indexes(package)
    for body in sorted(package.glob("SqlScripts/*/*.sql")):
        text = body.read_text(encoding="utf-8-sig", errors="replace")
        declared += [(m.group(1), m.group(2), _columns(m.group(3))) for m in CREATE_INDEX.finditer(re.sub(r"--[^\n]*", "", text))]
    tables = sorted({t for _, t, _ in declared} | {f.name for f in _schemas(package, "EntitySchemaManager")})
    if not tables:
        return []
    site = {}
    for r in rows_of(INDEXES_SQL.format(tables=", ".join(quote(t) for t in tables))):
        definition = str(r.get("def") or "")
        cols = definition[definition.find("(", definition.find(" USING ")) + 1:definition.rfind(")")] if " USING " in definition else ""
        site[(str(r["table"]), str(r["name"]))] = _columns(cols)
    out, seen = [], set()
    for name, table, cols in declared:
        if (name, table) in seen:
            continue
        seen.add((name, table))
        got = site.get((table, name))
        if got is None:
            out.append(f"index {name} on {table}: missing")
        elif cols is not None and got != cols:
            out.append(f"index {name} on {table}: differs (columns: site {got}, package {cols})")
        else:
            out.append(f"index {name} on {table}: present")
    out += [f"index {name} on {table}: site-only" for table, name in sorted(site)
            if (name, table) not in seen and not _platform(name, table)]
    return out


def rights(package: Path, rows_of) -> list[str]:
    """One line per rights subject (object or system operation) of each rights table the package binds or owns."""
    from .data.binding import DataBinding
    from .push import _schemas
    own = {}
    for folder in _schemas(package, "EntitySchemaManager"):
        d = _descriptor(folder / "descriptor.json")
        if not d.get("ExtendParent"):
            own[str(d.get("UId", "")).lower()] = folder.name
    wanted: dict[str, dict[str, set]] = {}  # table -> subject -> the package's rows
    for b in DataBinding.all(package):
        if b.schema_name not in RIGHTS:
            continue
        subject_col, cols = RIGHTS[b.schema_name]
        for row in b.rows():
            subject = _value(row.get(subject_col))
            wanted.setdefault(b.schema_name, {}).setdefault(subject, set()).add(tuple(_value(row.get(c)) for c in cols))
    for table in ("SysEntitySchemaOperationRight", "SysEntitySchemaRecordDefRight", "SysEntitySchemaColumnRight"):
        for uid in own:
            wanted.setdefault(table, {}).setdefault(uid, set())
    out, units, labels = [], set(), {}
    found: dict[str, dict[str, set]] = {}
    for table, subjects in wanted.items():
        subject_col, cols = RIGHTS[table]
        select = ", ".join(f'"{_db(c)}"::text "{c}"' for c in (subject_col, *cols))
        rows = rows_of(f'select {select} from "{table}" where "{_db(subject_col)}" in ({", ".join(quote(s) for s in subjects)})')
        found[table] = {}
        for r in rows:
            found[table].setdefault(_value(r.get(subject_col)), set()).add(tuple(_value(r.get(c)) for c in cols))
    diffs = []
    for table, subjects in wanted.items():
        _, cols = RIGHTS[table]
        unit_at = [i for i, c in enumerate(cols) if c.endswith("SysAdminUnit")]
        for subject, mine in subjects.items():
            theirs = found[table].get(subject, set())
            if not mine and not theirs:
                continue  # an owned object with no rights rows anywhere
            extra = theirs - mine if subject in own else set()  # another package's object or operation: its own rows only
            missing = mine - theirs
            units |= {r[i] for r in extra | missing for i in unit_at}
            diffs.append((table, subject, extra, missing, unit_at))
    if units:
        labels.update({_value(r["id"]): str(r["name"]) for r in rows_of(
            'select "Id"::text "id", "Name"::text "name" from "SysAdminUnit" where "Id" in (' + ", ".join(quote(u) for u in sorted(units)) + ")")})
    names = dict(own)
    schema_ids = sorted({s for t, s, *_ in diffs if t != "SysAdminOperationGrantee" and s not in names})
    if schema_ids:
        names.update({_value(r["uid"]): str(r["name"]) for r in rows_of(
            'select distinct "UId"::text "uid", "Name"::text "name" from "SysSchema" where "UId" in (' + ", ".join(quote(u) for u in schema_ids) + ")")})
    ops = sorted({s for t, s, *_ in diffs if t == "SysAdminOperationGrantee"})
    if ops:
        names.update({_value(r["id"]): str(r["code"]) for r in rows_of(
            'select "Id"::text "id", "Code"::text "code" from "SysAdminOperation" where "Id" in (' + ", ".join(quote(o) for o in ops) + ")")})

    def roles(rows, unit_at):
        return ", ".join(sorted({labels.get(r[i], r[i]) for r in rows for i in unit_at})) or "-"
    for table, subject, extra, missing, unit_at in sorted(diffs, key=lambda d: (names.get(d[1], d[1]), d[0])):
        parts = ([f"site has {len(extra)} rows the package does not ({roles(extra, unit_at)})"] if extra else []) + \
                ([f"package has {len(missing)} rows the site does not ({roles(missing, unit_at)})"] if missing else [])
        out.append(f"rights {names.get(subject, subject)} ({table}): " + ("; ".join(parts) or "same"))
    return out


def site_match(package: Path, rows_of) -> list[str]:
    """Every line of the three kinds, in that order."""
    package = Path(package)
    return scripts(package, rows_of) + indexes(package, rows_of) + rights(package, rows_of)


def counts(lines: list[str]) -> str:
    """`scripts a/b, indexes c/d, rights e/f`: the good lines of each kind over all of them."""
    out = []
    for kind, word in (("scripts", "script "), ("indexes", "index "), ("rights", "rights ")):
        mine = [line for line in lines if line.startswith(word)]
        out.append(f"{kind} {sum(line.rsplit(': ', 1)[-1] in GOOD for line in mine)}/{len(mine)}")
    return ", ".join(out)


def site_only(lines: list[str]) -> list[str]:
    """The lines a hand-run change on the site explains: site-only scripts and indexes, rights the site has beyond the package."""
    return [line for line in lines if line.endswith(": site-only") or "site has " in line]
