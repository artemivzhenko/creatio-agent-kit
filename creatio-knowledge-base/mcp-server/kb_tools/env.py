"""The records, record and roles families, with env_sql, describe_table, env_call, set_feature and sys_setting: a site read."""

from __future__ import annotations

from pathlib import Path
import re

from creatio_schemas.describe import DEFAULT_LIMIT

import server


def env_sql(env: str, sql: str, limit: int = DEFAULT_LIMIT, out: str = "", write: bool = False, detail: bool = False) -> str:
    """SQL query: run - execute statements and return rows.
    Run SQL on a Creatio environment through clio and return the rows as JSON (one object per row). Several
    statements (`;` at a line end) run one by one and each answers under `-- statement k` with its own rows, or
    `affected: N` when it has none. A statement that is not select / with / show / explain is refused unless
    `write=true`; with it the answer ends with `affected: N`. `out=<file.csv>` writes every row of the last statement
    that returned rows (UTF-8 with BOM, `;`) and answers `N rows -> file` and the first five. Table and column names:
    `describe_table` first, not a guess. A GUID column `<X>Id` is answered as `<X>: <Name>` when table `<X>` can be read
    (`CreatedBy`, `ModifiedBy`, `Owner` read `Contact`), else it stays; `detail=true` keeps every GUID. An `[ERR]` from the database
    comes back as `error: ...` and a last line `try: ...`. `env`: a clio name or a project.json path."""
    import csv
    import json
    import re
    from creatio_schemas.describe import cut
    from creatio_schemas.environment import split_statements
    statements = split_statements(sql)
    bare = [re.sub(r"--[^\n]*|/\*.*?\*/", " ", st, flags=re.S).strip().lower() for st in statements]
    if not write and any(not re.match(r"(select|with|show|explain)\b", b) for b in bare):
        return "error: a writing statement needs write=true\n" + f"try: {server._call('env_sql', 'env, sql, write=true')}"
    answers, last_rows, affected = [], [], 0
    try:
        db = server._site(env)
        for k, st in enumerate(statements, 1):
            counts = []
            rows = db.sql(st, counts=counts)
            if rows:
                last_rows = rows
            elif counts and isinstance(counts[0], int):
                affected += counts[0]
            answers.append((k, rows, counts[0] if counts else None))
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}\n" + "try: " + server._call("env_sql", 'env, "select ... limit 20"')
    lines = []
    all_rows = []
    for k, rows, n in answers:
        shown_rows = rows if detail or (out and rows is last_rows) else _name_ids(db, rows)  # the CSV keeps the GUIDs
        body = [json.dumps(r, ensure_ascii=False, default=str) for r in shown_rows]
        all_rows.extend(body)
        if out and rows is last_rows:
            columns = list(dict.fromkeys(c for r in rows for c in r))
            path = Path(out)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, delimiter=";", lineterminator="\n")
                w.writerow(columns)
                w.writerows([("" if r.get(c) is None else r.get(c)) for c in columns] for r in rows)
            body = [f"{len(rows)} rows -> {path}"] + body[:5]
        shown = cut(body, limit, "rows") if not (out and rows is last_rows) else body
        if len(answers) > 1:
            lines.append(f"-- statement {k}")
        lines += shown or [f"affected: {n}" if isinstance(n, int) else "(no rows)"]
    if write and affected:
        lines.append(f"affected: {affected}")
    preview = "\n".join(lines) or "(no rows)"
    return server._with_details("\n".join(all_rows), server.ENV_SQL_CAP, "env_sql", preview=preview)


def describe_table(env: str, table: str) -> str:
    """Column metadata: describe - inspect a database table on a site.
    The real shape of a database table on a site, so no column name is guessed: one line per column
    (`name type[(length)] [null]`), then `primary key: ...` and `foreign key: <column> -> <table>.<column>`.
    Creatio table names are the object names (`UsrOrder`); a column of a lookup is `<Column>Id`. Read-only. `env`: a clio name or a project.json path."""
    import re
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table or ""):
        return "error: give a table name (letters, digits, underscore)"
    from creatio_schemas.integrity import table_lines
    try:
        db = server._site(env)
        lines = table_lines(db, table)
        if not lines:
            return f"no table {table} on the site (information_schema.columns is empty)"
        keys = db.sql('select kcu.column_name::text as "column", tc.constraint_type::text as "kind", ccu.table_name::text as "target", '
                      'ccu.column_name::text as "target_column" from information_schema.table_constraints tc '
                      'join information_schema.key_column_usage kcu on kcu.constraint_name = tc.constraint_name and kcu.table_schema = tc.table_schema '
                      'left join information_schema.constraint_column_usage ccu on ccu.constraint_name = tc.constraint_name and ccu.table_schema = tc.table_schema '
                      f"where tc.table_schema = current_schema() and tc.table_name = '{table}' and tc.constraint_type in ('PRIMARY KEY', 'FOREIGN KEY') order by 1")
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    out = [l.split(" ", 3)[3] for l in lines]  # `table T column <name> <type>...` -> `<name> <type>...`
    pk = [k["column"] for k in keys if k["kind"] == "PRIMARY KEY"]
    if pk:
        out.append("primary key: " + ", ".join(pk))
    out += [f"foreign key: {k['column']} -> {k['target']}.{k['target_column']}" for k in keys if k["kind"] == "FOREIGN KEY"]
    return "\n".join(out)


def env_call(env: str, method: str, path: str, body: str = "") -> str:
    """Site service: call - send an authenticated HTTP request to an endpoint.
    Call a site path with login and CSRF: `rest/<Svc>/<Method>`, `ServiceModel/<Svc>.svc/<Method>`,
    `odata/<Entity>`, `ServiceModel/ProcessEngineService.svc/RunProcess`. `method` GET/POST/PATCH/DELETE, `body` a JSON
    text. Returns `status: N` and the JSON answer (a JSON string inside an XML answer is unwrapped), or
    `error: <status>: <reason>` with the reason taken from the WCF fault page. Writes whatever the call writes. `env`: a clio name or a project.json path."""
    import http.client
    import json
    try:
        r = server._site(env).request(method.upper(), path.lstrip("/"), json.loads(body) if body.strip() else None)
    except (OSError, KeyError, ValueError, RuntimeError, http.client.HTTPException) as e:
        return f"error: {e.args[0] if e.args else e}"
    if not r.ok:
        return f"error: {r.error}"
    answer = r.json()
    return f"status: {r.status}\n" + (json.dumps(answer, ensure_ascii=False, indent=2) if answer is not None else r.text.strip())


def env_odata(env: str, entity: str, select: str = "", filter: str = "", top: int = 20) -> str:
    """OData records: read - select, filter, and limit rows.
    Read records of an object through OData 4: `select` comma-separated columns (a lookup is `<Column>Id`),
    `filter` an OData expression (`Name eq 'x'`; a lookup is compared as `UsrContact eq <guid>` and sent as the path
    `UsrContact/Id eq <guid>`, the form the platform wants in a filter), at most `top` rows, as JSON - one object per line. `env`: a clio name or a project.json path."""
    import json
    try:
        rows = server._site(env).odata(entity, [c.strip() for c in select.split(",") if c.strip()] or None, filter or None, top)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) or "(no rows)"


_NOT_NAMED = {"CreatedBy": "Contact", "ModifiedBy": "Contact", "Owner": "Contact"}  # `<X>Id` columns whose table is not `<X>`


def _name_ids(db, rows: list[dict]) -> list[dict]:
    """Contract rule 1 for `env_sql`: a `<X>Id` GUID reads as `<X>: <Name>` when table `<X>` has that row; any other stays as it is."""
    table = lambda column: _NOT_NAMED.get(column[:-2], column[:-2])
    wanted: dict[str, set[str]] = {}
    for row in rows:
        for column, value in row.items():
            if column.endswith("Id") and column != "Id" and isinstance(value, str) and re.fullmatch(server._GUID, value) and re.fullmatch(r"[A-Za-z_]\w*", table(column)):
                wanted.setdefault(table(column), set()).add(value)
    names: dict[str, dict[str, str]] = {}
    for name, ids in wanted.items():
        listed = ", ".join(f"'{i}'" for i in sorted(ids)[:200])  # shortcut: 200 ids per table, the rest stay GUIDs; upgrade when a page needs more
        try:
            names[name] = {str(r["Id"]).lower(): r["Name"] for r in db.sql(f'select "Id", "Name" from "{name}" where "Id" in ({listed})') if r.get("Name")}
        except (OSError, KeyError, ValueError, RuntimeError):
            pass  # no such table, or no Name column: the GUIDs stay
    out = []
    for row in rows:
        new = {}
        for column, value in row.items():
            name = names.get(table(column), {}).get(str(value).lower()) if column.endswith("Id") and column != "Id" else None
            new[column[:-2] if name and column[:-2] not in row else column] = name or value
        out.append(new)
    return out


def find_record(env: str, id: str, objects: str = "", everywhere: bool = False, time_zone: str = "", detail: bool = False) -> str:
    """Record ID: find - identify the table holding a row.
    Which table holds this Id? Scans the base tables that have a uuid `Id` (`objects`, comma-separated names, first;
    the workspace's objects are the usual hint) in unions of 50 and stops at the first batch that holds it unless
    `everywhere`. Answers the table, the record's caption (Name, Caption, Title...), and the dates and authors of its
    creation and last change in UTC and `time_zone` (`+03:00` or an IANA name). `detail=true` lifts the 6000-character cap. Read-only."""
    from creatio_schemas.records import find_record as _find, render_hits
    return server._answer(env, lambda e: render_hits(_find(e, id, [o.strip() for o in objects.split(",") if o.strip()], everywhere, time_zone or None)),
                   details="find_record", detail=detail, limit=0)


def record_context(env: str, entity: str, id: str, columns: str = "", depth: int = 1, time_zone: str = "", limit: int = DEFAULT_LIMIT,
                   detail: bool = False) -> str:
    """Record context: read - show column values and lookup names.
    One record as the database holds it: its columns with every lookup named (`Name` of the referenced row, found
    through the foreign keys), then the tables that have a row pointing at it with the count and the first 20 rows.
    `columns` is a comma list with `*` wildcards (default: every column with a value); `depth` 0 the record only,
    1 + the rows pointing at it, 2 + their lookups named. A lookup reads as its Name and the record's `Id` is the last line of the
    record; `detail=true` prints every GUID where the library puts it. Read-only."""
    from creatio_schemas.records import record_context as _context, render_context
    shape = (lambda text: text) if detail else server._ids_last
    return server._answer(env, lambda e: shape(render_context(_context(e, entity, id, columns, max(0, min(depth, 2)), time_zone or None))), limit,
                   details="record_context", detail=detail, args="env, entity, id")


def record_history(env: str, record: str, column: str = "", clusters: int = 0, time_zone: str = "", limit: int = DEFAULT_LIMIT,
                   detail: bool = False) -> str:
    """Record history: read - show changes, timestamps, and users.
    The change log of one record (`record=UsrOrder:<id>`) from the object's `Sys<Entity>Log`: per change when, who and per
    column `was -> became` (an insert lists the columns that have a value; a lookup is logged by its text). `column` keeps the
    changes of one column. `clusters` (milliseconds) adds, for each change, the other records of the entity the same user changed
    within that many milliseconds - "closing one order closed the user's other orders in the same millisecond". An object with no
    log table answers `change tracking is off for <Entity>`. `detail=true` prints every GUID and lifts the 6000-character cap. Read-only."""
    from creatio_schemas.records import record_history as _history, render_history

    def work(e):
        answer = _history(e, record.strip(), column.strip(), max(0, clusters), time_zone or None)
        answer["column"] = column.strip()
        text = render_history(answer)
        return text if detail else server._NAMED_ID.sub("", text)

    return server._answer(env, work, limit, details="record_history", detail=detail, args="env, record")


def column_transitions(env: str, column: str, from_: str = "", to: str = "", since: str = "", out: str = "", time_zone: str = "",
                       limit: int = DEFAULT_LIMIT) -> str:
    """Column transitions: trace - list value changes across records.
    Every change of one column over all records of an object, from its change log: `column=UsrOrder.UsrStatus`, each line the time,
    the record, `from -> to` and who. `from_` / `to` (case-blind) keep matching transitions, `since` (`YYYY-MM-DD` or `YYYY-MM-DDTHH:MM`, UTC)
    the later ones. `out` writes every transition to a CSV (UTF-8 with a BOM, `;`) and the answer names the file. An insert is a transition
    from empty; a lookup reads as the log has it (its text). Reads at most 50000 log rows. Read-only."""
    from creatio_schemas.records import column_transitions as _transitions, render_transitions, transitions_csv

    def work(e):
        answer = _transitions(e, column.strip(), from_ if from_ != "" else None, to if to != "" else None, since.strip() or None, time_zone or None)
        text = render_transitions(answer, limit or len(answer["rows"]) or 1)
        return text + (f"\n{len(answer['rows'])} rows -> {transitions_csv(answer, out)}" if out.strip() else "")

    return server._answer(env, work, 0)


def lookup_values(env: str, lookup: str, limit: int = DEFAULT_LIMIT, offset: int = 0, detail: bool = False) -> str:
    """Lookup values: list - read rows and captions from a site.
    What a lookup holds on the site, instead of a `select` on a guessed table: `<lookup>: N rows`, then one line per row
    `Name  [Code]  [Description cut to 60]  Id <guid>` ordered by Name (`detail=true`: the Id first, as the library prints it), a page of `limit`
    (0 = all) from `offset` with a `showing N of M; next: ...` tail. A missing table says so (and names `Usr<lookup>` when that one exists). Read-only. `env`: a clio name or a project.json path."""
    from creatio_schemas.testdata import lookup_values as _values
    def work(e):
        text = _values(e, lookup.strip(), max(limit, 0), max(offset, 0))
        return text if detail else re.sub(rf"^({server._GUID})  (.+)$", r"\2  Id \1", text, flags=re.M)

    return server._answer(env, work, 0, details="lookup_values", detail=detail, args="env, lookup")


def sample_records(env: str, entity: str, filter: str = "", n: int = 3, columns: str = "", limit: int = DEFAULT_LIMIT, detail: bool = False) -> str:
    """Record samples: read - show a filtered sample of object rows.
    `n` records of an object (at most 50; the newest by CreatedOn when `filter` is empty), one block each:
    `Column (type) = value`, every lookup as the referenced row's Name (`<id> (no row)` when the row is gone) and the record's `Id` once, as the
    last line of the block; `detail=true` prints every GUID where the library puts it.
    `filter` is a SQL `where` fragment (`"UsrAmount" > 10`) - one fragment, no `;`, no writing word. The system columns
    (CreatedOn, ModifiedBy, ProcessListeners...) show only when `columns` names them. Read the values; never copy them
    into a case - `make_fixture` makes the case's record. Read-only. `env`: a clio name or a project.json path."""
    from creatio_schemas.testdata import sample_records as _sample
    shape = (lambda text: text) if detail else server._ids_last
    return server._answer(env, lambda e: shape(_sample(e, entity.strip(), filter, n, columns)), limit, details="sample_records", detail=detail, args="env, entity")


def make_fixture(env: str, entity: str, alias: str = "A", columns: str = "", workspace: str = "", from_record: bool = False) -> str:
    """Record fixture: generate - produce a synthetic insert block for a backend case.
    A synthetic record of the object's shape as a DSL block for a backend case (`insert <Entity> as <alias> set ...`):
    the required columns (NOT NULL without a default, and with `workspace` - the clio workspace or package path, `package.workspace` of project.json - the ones the object's metadata marks required; name the others in `columns`), text `<Column> <alias>`, numbers 1,
    dates today, booleans false; a lookup takes its first row by Name (the Id, its Name in a `#` line above); a reference
    to another object gets its own `insert` above, bound as `$<Column>`, one level deep (deeper: a `# set by hand` line);
    then the `delete` lines for the case's end, newest first. Ends with `columns: K required (workspace|database), L lookups resolved, M references
    inserted`; a lookup with no rows is a `no rows - insert one first` line. A column the site requires beyond that (an insert failing with
    "<column> field must be filled in") goes into `columns`. Writes nothing: paste the inserts at the top of the case, the deletes at its end. With `from_record=True`, mask the latest OData record for the insert. Read-only. `env`: a clio name or a project.json path."""
    if from_record:
        from env.live_record import record_fixture
        return server._answer(env, lambda e: record_fixture(e, entity.strip(), alias.strip() or "A"), 0)
    from creatio_schemas.testdata import make_fixture as _fixture
    return server._answer(env, lambda e: _fixture(e, entity.strip(), alias.strip() or "A", columns, workspace.strip() or None), 0)


def set_feature(env: str, feature: str, state: str, project: str) -> str:
    """Feature toggle: set - switch a feature on or off for all users.
    Switch a feature for all users on a dev site: `clio set-feature <feature> 1|0` (`state` on / off). WRITES, and is refused
    (`refused: <env> is not a dev environment`) unless `project` (a project.json path) marks the environment `"kind": "dev"`
    with a `clioName` equal to `env` - the guard of `fire_timer`. A platform refusal comes back as `error: ...`."""
    server._tools_path()
    from creatio_schemas import manifest
    try:
        return manifest.set_feature(env.strip(), feature.strip(), state, project.strip() or None)
    except PermissionError as refusal:
        return str(refusal.args[0])
    except (OSError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"


def role_members(env: str, role: str, units: bool = False, detail: bool = False) -> str:
    """Role membership: list - show direct and inherited users.
    The users a role reaches through `SysAdminUnitInRole` - the closure, nested roles and the org structure included,
    not only the direct members `SysUserInRole` lists - each with the unit the membership came through. `units` adds
    organization units and roles. Names only; `detail=true` adds the line `ids: <role>=<Id>`. Read-only."""
    from creatio_schemas.access import _unit, render_members, role_members as _members
    return server._answer(env, lambda e: render_members(_members(e, role, units)) + (f"\nids: {role}={_unit(e, role)['Id']}" if detail else ""),
                   details="role_members", detail=detail, limit=0)


def user_roles(env: str, user: str, detail: bool = False) -> str:
    """User roles: list - show direct and inherited memberships.
    The roles of a user (login or contact name) through `SysAdminUnitInRole`, each direct or through another unit. Names only; `detail=true` adds the line `ids: <user>=<Id>`. Read-only."""
    from creatio_schemas.access import find_user, render_roles, user_roles as _roles
    return server._answer(env, lambda e: render_roles(_roles(e, user)) + (f"\nids: {user}={find_user(e, user)['Id']}" if detail else ""),
                   details="user_roles", detail=detail, limit=0)


def role_diff(env: str, role: str, users: str, detail: bool = False) -> str:
    """Role membership: compare - show which users are in or out.
    Which of these users (comma-separated logins or contact names) are not in the role: `in <role>: ...` and
    `not in <role>: ...`, then `exit code 1` when anyone is missing. Names only; `detail=true` adds the line `ids: <name>=<Id>, ...` of the role and the users. Read-only."""
    from creatio_schemas.access import _unit, find_user, role_diff as _diff
    missing = []

    def work(e):
        result = _diff(e, [u.strip() for u in users.split(",") if u.strip()], role)
        missing.extend(result["missing"])
        text = f"in {role}: {', '.join(result['present']) or '-'}\nnot in {role}: {', '.join(result['missing']) or '-'}"
        if detail:
            names = [(role, _unit(e, role))] + [(u, find_user(e, u)) for u in (u.strip() for u in users.split(",")) if u]
            text += "\nids: " + ", ".join(n + "=" + str(r["Id"]) for n, r in names)
        return text

    text = server._answer(env, work, details="role_diff", detail=detail, limit=0)
    return text if text.startswith("error:") else text + f"\nexit code {1 if missing else 0}"


def sys_setting(code: str, envs: str, workspace: str = "", time_zone: str = "") -> str:
    """Site setting: compare - read a setting's values across environments.
    A system setting's value on each clio environment of the comma list `envs` - per value row who it is for, the value
    (a lookup by name), the date and the author - and, with `workspace` (a folder with `packages/`), every data binding of
    the workspace that sets it and the value a push would write. Read-only."""
    from creatio_schemas.access import render_setting, sys_setting as _setting
    from creatio_schemas.environment import Environment
    server._tools_path()
    try:
        answer = _setting(code, {n.strip(): Environment.from_clio(n.strip()) for n in envs.split(",") if n.strip()}, workspace or None, time_zone or None)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {e.args[0] if e.args else e}"
    return render_setting(answer)
