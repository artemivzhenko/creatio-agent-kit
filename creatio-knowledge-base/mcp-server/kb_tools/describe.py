"""The describe, find and uses families, with index_workspace, schema_impact and page_audit: the workspace read from files."""

from __future__ import annotations

import json

from creatio_schemas.describe import DEFAULT_LIMIT

import server


def describe_package(package: str, kind: str = "", limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Package contents: describe - list schemas and filter by kind.
    What a Creatio package holds, one line per schema and SQL script: kind, name,
    caption, counts (columns, elements, rules, page elements) and the parent or the
    replaced base. Call this BEFORE reading any file of a package.

    package: the package folder, e.g. C:/work/packages/UsrPkg (a clio workspace package).
    kind:    optional filter - object, process, rules, page, sql, client, addon, source, csharp, dcm, user-task,
             data (the Data/<Name> bindings with the table they seed and their row counts; listed only when asked).
             C# files under Files/cs are listed as `csharp` by signatures (roles, method count); source code schemas as `source`.
    offset:  skip this many lines first - the tail `... N more; next: offset=<k>` of a cut answer says what to pass.
    """
    server._tools_path()
    from creatio_schemas.describe import describe_package as _dp
    try:
        return _dp(package, kind, limit, offset)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"


def describe_brief(package: str, project: str = "", limit: int = DEFAULT_LIMIT, detail: bool = False) -> str:
    """Package briefing: describe - one read of a package before a plan.
    The first read of a package, instead of a chain of describe / find / uses / recipe calls: the package line (assembly or
    plain, its architecture level, what it depends on in the workspace), schema counts, the objects (parent, own columns,
    lookups, copies in other packages), the processes (start timer / signal / none, a script, a custom user task), the pages
    (Freedom or Classic, the object, the rules), up to ten platform facts for its kinds and the project's version, the next calls.

    package: the package folder of a clio workspace.
    project: project.json - `environment.platformVersion` filters the facts, `paths.architecture` gives the level.
    limit:   object, process and page items to show (default 40, 0 = all); a cut answer ends with `showing N of M` and `next:`.
    detail:  also each object's own columns, and no size cap.
    """
    server._tools_path()
    from creatio_schemas.describe.brief import brief
    try:
        text = brief(package, project.strip() or None, limit, detail, server._call)
    except (OSError, KeyError, ValueError) as e:
        return f"error: {e.args[0] if e.args else e}\ntry: {server._call('describe_brief', json.dumps('<package folder>') + ', project=' + json.dumps('<project.json>'))}"
    return text if detail else server._with_details(text, server.CAPS["describe_brief"], "describe_brief")


def describe_schema(package: str, schema: str, limit: int = DEFAULT_LIMIT, offset: int = 0, env: str = "") -> str:
    """Schema structure: describe - summarize fields, elements, and properties.
    The summary of one schema - columns and flags of an object, elements, parameters
    and flows of a process, rules of a rule addon, elements and data sources of a
    Freedom UI page, engine and dependencies of a SQL script. 6x-40x fewer tokens than
    the schema's files. At most `limit` lines (0 = all); when cut, the last line says
    how many more there are - ask describe_item for the one part you need instead of
    raising the limit. `env=<clio name>` on a process names the lookup rows of its filters and set values that
    no data binding of the workspace holds (`UsrStatus = Done (0042909f-...)`), from the site: one read-only select
    per lookup table; `describe_item` takes the same `env=<name>` inside its query.
    """
    server._tools_path()
    from creatio_schemas.describe import describe_schema as _ds
    try:
        return _ds(package, schema, limit, offset, env.strip() or None)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"


# the query grammar of describe_item, answered by describe_item(package, schema, "help") - moved out of the tool description
# (S41-T03): a description is read on every search, the grammar once per task
DESCRIBE_ITEM_HELP = """One part of a schema, chosen by a query "<topic> [<name>] [key=value ...]";
"topics" lists what the schema can answer. Examples:
  object : "columns type=Lookup", "column UsrAmount", "flags", "base", "map" (columns by type with captions)
  process: "elements kind=FormulaTask", "element ReadOrders", "params", "flows from=Start",
           "script Calc" (the C# body of a script task, decoded - not the escaped CH1 in metadata.json); filters print a lookup
           row as its name when the workspace's bindings hold it, and with `env=<clio name>` (e.g. "elements env=dev") also the
           rows of base packages and hand-made ones, read from the site
  rules  : "rules", "rule <name>"
  dcm    : "stages", "stage Stage1", "steps stage=Stage1", "step DcmElement1", "moves from=Stage1", "filter"
  user task: "params", "param RecordId", "methods", "method InternalExecute", "source"
  data   : (a Data/<Name> binding) "columns", "rows limit=20 culture=en-US", "row <key>"
  classic: (a 7.x client schema) "diff op=insert", "element UsrTotal", "methods", "method onSaved", "messages",
           "attributes", "details", "find UsrTotal", "where UsrTotal" (caption, control, column with its caption, the
           parentName chain, the layout cell, the layer; a detail with its filter column), "where" alone (opens from / shown on),
           "map tab=UsrInfoTab" (the inserts as a captioned tree), "method init" (in every layer of the workspace, first to
           last, callParent marked; "method init env=dev" over the site's layers), "callers onSaveClick" (file:line across the
           workspace's client schemas), "outline" (attributes, messages, methods with lines)
  C#     : (schema name, or "Files/cs/X.cs" / "X.cs" / "X") "classes", "members UsrService kind=method visibility=public",
           "member UsrService.GetLabel" (one body), "usings", "regions", "operations" (ESQ, raw SQL, SysSettings,
           process start, HTTP ... with line numbers), "find GetTypedColumnValue"
  page   : "sections", "elements parent=SideAreaProfileContainer", "element UsrName",
           "attributes bound=true", "data-sources", "handlers", "handler crt.SaveRecordRequest",
           "validators", "converters", "containers", "find <text>", "map tab=GeneralInfoTab" (the page as a captioned tree), "about UsrStatus" (where + lookup target, rules, handlers
           with line numbers, validators, converters, the framework's cases), "where UsrName" (caption, type, control ->
           attribute -> column with its caption, the parent chain, the layer; culture=uk-UA, format=json),
           "where" alone (opens from: the section, the object, the record type or the default page, from the SysModuleEdit
           bindings; "where env=<clio name>" from the site's tables)
  any    : "files", "resources culture=uk-UA", "resource Caption", "missing culture=ru-RU from=en-US"
Nothing is returned that was not asked for: a page is a database, this is the query.
A list is cut at `limit` lines; `offset` (or `offset=40` in the query) continues after the lines already read: the tail of a page after
the first says `... N more; next: offset=<k>`. A body (handler, member, method, script) takes `lines=10-40` or `around=<text> [n=8]`
for a window with the body's line numbers; a body over 120 lines starts with a line that names those keys.
"""


def describe_item(package: str, schema: str, query: str = "topics", limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Schema item: describe - query topics, fields, elements, and properties.
    One part of a schema, chosen by a query "<topic> [<name>] [key=value ...]"; "topics" lists what the schema can answer.
    The forms a task uses most: object "columns type=Lookup" / "column UsrAmount" / "map"; process "elements" / "element X" /
    "params" / "script Calc" (the decoded C# body); page "elements" / "handler crt.SaveRecordRequest" / "about UsrStatus" /
    "where UsrName"; classic "diff op=insert" / "method onSaved" / "callers X"; C# "members X" / "member X.Y"; any "resources",
    "files". A list is cut at `limit`; `offset` continues it (the tail says `next: offset=<k>`); a body takes `lines=10-40` or
    `around=<text>`. **`describe_item(package, schema, "help")` lists every form** (dcm, user task, data bindings, rules,
    the page and classic "where" / "map" variants, cultures): read it once per task, not the file.
    """
    if query.strip().lower() == "help":
        return DESCRIBE_ITEM_HELP
    server._tools_path()
    from creatio_schemas.describe import QueryError, describe_item as _di, parse_query
    try:
        if "limit" not in parse_query(query)[2]:
            query = f"{query} limit={limit}"
        if offset and "offset" not in parse_query(query)[2]:
            query = f"{query} offset={offset}"
        return _di(package, schema, query)
    except (FileNotFoundError, KeyError, ValueError, QueryError) as e:
        return f"error: {e.args[0] if e.args else e}"


def index_workspace(path: str, rebuild: bool = False, stats: bool = False, env: str = "", project: str = "") -> str:
    """Workspace index: build - index schemas and dependencies; stats - report coverage.
    Build or refresh the package index (`<workspace>/.creatio-index/index.sqlite`, one store for every package): per schema
    its kind, caption, summary, files and references. `path`: a clio workspace root, a packages folder or one package.
    The index checks itself against the disk on every describe_* / find_schema call: run this after a `clio pull-pkg`,
    or with `rebuild=True`. `stats=True` adds the store's size and rows. `env=<clio environment>` (read-only SQL) adds the
    site's columns the workspace does not define and the site's schemas of the workspace's prefixes no package holds -
    run it first in a task that adds columns or objects. `project=<project.json>` picks the stock catalogue of its
    `environment.platformVersion` (stored in the index).
    """
    server._tools_path()
    from creatio_schemas.describe import index_workspace as _iw
    try:
        return server._site_line(project) + _iw(path, rebuild, stats, env or None, project or None)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"


def list_lookups(path: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Lookup columns: list - show lookup references in a workspace.
    Which lookup holds this status or type, with its values: every lookup object of a workspace or
    package - an object whose parent chain reaches
    BaseLookup, through the workspace's own objects or the stock ones - one line each:
    package, caption, parent chain, own columns, data bindings with the rows they bind,
    how many schemas refer to it. The starting list for de-duplication, binding-value
    checks and lookup clean-ups. `path` is a clio workspace root, a packages folder or one
    package. Objects whose parent is outside both the workspace and the stock list are
    reported separately as not decided. `offset` skips lines of each of the two lists.
    """
    server._tools_path()
    from creatio_schemas.describe import lookups as _lk
    try:
        return _lk(path, limit, offset)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"


def resolve_caption(path: str, text: str, kind: str = "", culture: str = "", limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Schema caption: resolve - find names by localized caption.
    The workspace by what the users call things: a caption (or a `Usr` name) in, the objects, pages, columns, page elements,
    process parameters and lookup values that carry it out, one line each, best match first (the whole caption, then a whole
    word, then a part; at equal match: object, page, column, element, parameter, lookup value). Call this FIRST on a task text
    that names things in business words ('Cash flow request', 'Date of request', the status 'Rejected'), then `describe_item` /
    `where` on the hit. `kind` narrows (object, page, column, element, parameter, lookup, process, rule); `culture` is another
    culture or `all` (default: each package's primary culture); lookup values are searched in the primary culture only (the index
    keeps each binding's first 40). No hit: `no caption holds "<text>"; closest: ...`. `path` is a workspace root or a package.
    """
    server._tools_path()
    from creatio_schemas.describe import QueryError
    from creatio_schemas.describe.caption_search import resolve_caption as _resolve
    try:
        return _resolve(path, text, kind, culture, limit, offset)
    except (FileNotFoundError, KeyError, ValueError, QueryError) as e:
        return f"error: {e}"


def find_schema(path: str, schema: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Schema location: find - list copies across workspace packages.
    Where a schema lives and what touches it, without searching: the package, kind,
    summary, every file with its absolute path, the schemas it refers to and the schemas
    and data bindings that refer to it (across the workspace). Call this before reading
    or changing a schema: it gives the files to open and the impact of the change.
    `path` is a clio workspace root, a packages folder or one package. `offset` skips lines of each list.
    """
    server._tools_path()
    from creatio_schemas.describe import find_schema as _fs
    try:
        return _fs(path, schema, limit, offset)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"


def find_text(path: str, pattern: str, kind: str = "", context: int = 0, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Workspace source: search - find text in schema files.
    A regex over the lines of every file the package index knows - the answer to "where is this text" without a Grep
    over raw schema files: one line per hit, `<Package>/<Item> (<kind>) <line>: <text>`, `context` lines around each.
    `kind` keeps one kind (object, page, rules, sql, csharp, data, ...); `kind="resource"` searches the resource XML the
    others skip; **`kind="process"` searches the DECODED text of every process** (script task lines, flow conditions,
    formulas, filters with lookup captions, Add/Modify values; lines `Package / Process / Element [type] / where: text`,
    `offset` continues) - use it before a grep over metadata.json. `path`: a clio workspace root, a packages folder or
    one package. Then describe_item on the schema it names.
    """
    server._tools_path()
    from creatio_schemas.describe import QueryError
    from creatio_schemas.describe.index import find_text as _ft
    from creatio_schemas.describe.writes import find_in_processes as _processes
    try:
        if kind.strip().lower() == "process":
            return _processes(path, pattern, limit, offset)
        return _ft(path, pattern, kind, context, limit)
    except (FileNotFoundError, KeyError, ValueError, QueryError) as e:
        return f"error: {e.args[0] if e.args else e}"


def schema_deps(path: str, schema: str, direction: str = "both", kind: str = "", via: str = "", limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Schema dependencies: trace - list incoming and outgoing references.
    The typed dependency graph around one schema, from the workspace index: `depends on` (its
    parent, lookup columns, data sources, signals, sub-processes, details, mixins, bindings) and
    `dependents` (every object, process, page, DCM, rule, binding or C# listener of the workspace
    that builds on it). One line per edge: `<kind> <name>  <via>: <columns>  [ref]` - no `[ref]`
    means the metadata stores the UId; `[name]` means a name resolved in a context that names the
    object (a page's data source), and a column ending with `?` could not be shown on that object.
    Call it before changing an object or page to see the impact, and instead of grepping for who
    uses a schema. `direction` both | out | in; `kind` and `via` filter the edges (kind: object,
    process, page, dcm, rules, data, csharp; via: lookup, signal, data-source, detail, ...).
    `path` is a clio workspace root, a packages folder or one package. `offset` skips lines of each of the two lists.
    """
    server._tools_path()
    from creatio_schemas.describe.deps import dependencies
    try:
        return dependencies(path, schema, direction, kind, via, limit, offset)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"


def schema_impact(path: str, schemas: str, tasks: str = "", current: str = "", md: bool = False, limit: int = DEFAULT_LIMIT, kind: str = "") -> str:
    """Schema change impact: trace - find dependents and active task locks.
    What a change to these schemas touches: every typed dependent (pages, processes, rules, DCM,
    bindings, listeners) of each schema, and - with `tasks` (the loop's tasks folder from
    project.json paths.tasks) - the other active task folders that change or depend on them, from
    their schemas.json. The author runs it while writing plan.md: `md=True` returns the `## Impact`
    table to paste and the `affects:` line for schemas.json; a `CONFLICT` means another active task
    changes a schema of this plan or one of its dependents - stop and ask the human. The tester
    reads `## Impact` to pick what to regression-test. `schemas` comma-separated; `current` this
    task's folder name (left out of the lock check). Ends with the counts.
    `kind` keeps only dependents of that kind (page, process, rules ...) when a lookup has too many.
    """
    server._tools_path()
    from creatio_schemas.describe.deps import impact
    names = [s.strip() for s in schemas.split(",") if s.strip()]
    if not names:
        return "error: name at least one schema"
    try:
        text, conflicts = impact(path, names, tasks or None, current or None, md, limit, kind)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"
    return text + f"\nexit code {1 if conflicts else 0}"


def shell_source(env: str, pattern: str, context: int = 2, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Site client source: search - find platform symbols and surrounding code.
    How the platform's CLIENT side does something on this exact site version - a stock component's preprocessor, a request
    handler, how a crt.* control loads its list: a regex over the Freedom UI shell's code (its bundles and webpack chunks).
    The first call for a site version downloads them once into ~/.creatio-kit/shell/<host>/<hash>/ (says `downloaded N files
    (M MB)`); then `<file>:<line>: <text>` per hit, the minified line cut to 200 characters around the match, `context` lines
    around. Read-only GETs; the code is never executed. What it shows is an observation of the platform's code, not a
    proven behaviour: a probe or a case proves it. C# is `find_api`."""
    server._tools_path()
    from creatio_schemas.environment import Environment  # noqa: F401  (the server's own login through _site)
    from creatio_schemas.shell import shell_source as _shell
    try:
        return _shell(server._site(env), pattern, context, limit, offset)
    except (OSError, KeyError, ValueError, RuntimeError) as e:
        return f"error: {type(e).__name__}: {e.args[0] if e.args else e}"


def who_sets(path: str, target: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Column writers: find - locate assignments to a field or attribute.
    Every place that WRITES a column: `<Entity>.<Column>` or `<Entity>.<Column> = <value>`. Process
    Add/Modify data steps and script tasks, C# (Files/cs and source schemas: SetColumnValue, Update().Set),
    client pages (this.set, $context.<Column> =), SQL scripts. One line per place with kind and
    file:line. Ask it before changing a column's meaning. Read-only.
    """
    server._tools_path()
    from creatio_schemas.describe.writes import who_sets as _who
    from creatio_schemas.describe import QueryError
    try:
        return _who(path, target, limit, offset)
    except (FileNotFoundError, KeyError, QueryError) as e:
        return f"error: {e.args[0] if e.args else e}"


def who_reads_message(path: str, sender: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    """Page messages: find - locate subscribers to a published message.
    The publishers (`MsgChannelUtilities.PostMessage*` naming the sender) and the subscribers
    (`ServerChannel` handlers with a `Header.Sender` check naming it) of a websocket message sender,
    over C# and client code of a workspace or package. Read-only.
    """
    server._tools_path()
    from creatio_schemas.describe.writes import who_reads_message as _who
    from creatio_schemas.describe import QueryError
    try:
        return _who(path, sender, limit, offset)
    except (FileNotFoundError, KeyError, QueryError) as e:
        return f"error: {e.args[0] if e.args else e}"


def page_audit(path: str, page: str, all: bool = False) -> str:
    """Page audit: inspect - report page issues.
    What makes a Freedom UI page slow, one line per finding over a threshold: elements per tab (over
    80), grids with no master filter, attributes through 3+ joins, comboboxes (over 25), page and
    object business rules (over 20, any disabled, duplicated), object columns (over 100), handler
    timers. Last line `<Page>: <n> finding(s)`. `all=true` prints every count. Read-only.
    A workspace root audits the folded page across packages when the layers can be folded.
    """
    server._tools_path()
    from creatio_schemas.cli import resolve_package
    from creatio_schemas.describe.page_audit import audit_page
    try:
        return audit_page(resolve_package(path), page, all)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e.args[0] if e.args else e}"


def resolve_uid(path: str, text: str) -> str:
    """Schema UID: resolve - map IDs to names and names to IDs.
    Which lookup value, schema, column or process element is this GUID, and what is the GUID of a
    dotted name: what a UId names in the workspace - a schema, a column (`column UsrOrder.UsrAmount`), a process
    element or parameter - or the UId of a dotted name (`UsrOrder.UsrAmount`,
    `UsrOrder_Process.ReadData.ResultEntity`). Given a text with UIds in it (a meta path from
    SysSchema metadata, a filter, a stack of them), every UId is named and the text comes back with
    the names in place: the reverse of what the designer stores. A UId that is not in the
    workspace (a lookup row, a system record) says so - env_sql finds those.
    """
    server._tools_path()
    from creatio_schemas.describe.uids import resolve
    try:
        return resolve(path, text)
    except (FileNotFoundError, KeyError, ValueError) as e:
        return f"error: {e}"
