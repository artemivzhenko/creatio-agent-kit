#!/usr/bin/env python3
"""Freedom UI pages stored in a package (library: ../creatio_schemas/page).

    python pages.py new       <package> <Page> --entity UsrOrder [--fields UsrName,UsrAmount] [--caption "Order form"] [--template form|list|mini]
                              [--cultures en-US,ru-RU] [--dry-run]
    python pages.py inspect   <package> <Page>
    python pages.py layout    <package> <Page> --container <Name> [--env <env>]
    python pages.py served <package> <Page> -e <env> [--out file | --task folder] [--find TEXT ...] [--layers]
    python pages.py add-field <package> <Page> <Column> [--parent SideAreaProfileContainer] [--row N] [--col N] [--span N]
    python pages.py replace   <package> <Page> [--env <env>] [--parent-uid <UId>] [--caption ..] [--cultures en-US,uk-UA]
    python pages.py add-grid  <package> <Page> <Name> --entity UsrOrder --columns UsrName,UsrAmount [--parent GeneralInfoTabContainer] [--rows 6] [--editable]
                              [--master UsrOrder] [--add-button] [--page UsrOrderItem_FormPage] [--literal-captions]
                              [--panel "Items" [--no-add-button]] [--before <Element>] [--env <env>]
    python pages.py add-detail <package> <Page> <Name> --entity UsrOrderItem --master UsrOrder --columns UsrName,UsrQuantity
                               [--tab <Tab>] [--before <Element>] [--editable] [--add-button] [--caption en-US="Order items" ..] [--env <env>]
    python pages.py extend-grid <package> <Page> <Grid> --columns UsrPrice [--from-layer <Package>] [-e <env>]
    python pages.py grid-caption <package> <Page> <Grid> <Column> en-US="Amount" [uk-UA=".."]
    python pages.py list-columns <package> <Page> --columns UsrNumber,UsrStatus [--captions UsrNumber="No." ..] [--widths UsrNumber=120 ..]
                                 [--culture en-US]
    python pages.py add-quick-filter <package> <Page> <Column> [--name QuickFilterByUsrStatus] [--caption en-US="Status" ..]
    python pages.py remove-quick-filter <package> <Page> <Name|Column>
    python pages.py sort      <package> <Page> <Column> asc|desc | --none
    python pages.py add-button <package> <Page> <Name> --caption en-US="Approve" [--parent <Container>] [--style default|primary|accent|..]
                               [--service <Service>/<Method> [--param number=$UsrNumber ..] [--confirm "Comment"] [--refresh]]
                               [--visible-when <attribute>]
    python pages.py add-handler <package> <Page> <request> --from <file.js>
    python pages.py add-dep   <package> <Page> <module> <alias>
    python pages.py call-module <package> <Page> --module UsrOrderUtils --handler crt.HandleViewModelAttributeChangeRequest --method onAmount
                              [--when UsrAmount] [--module-package <package>] [--in "UsrAmount:decimal"] [--out "UsrTotal:decimal"]
    python pages.py set-attribute <package> <Page> <Name> --value <json>
    python pages.py add-label <package> <Page> <Name> --text en-US=".." [--parent <Container>] [--style body|caption|..]
    python pages.py grid-column <package> <Page> <Grid> <Column> [--readonly | --editable] [--width N] [--caption en-US=".." ..]
    python pages.py set-value <package> <Page> <Element> <Property|a.b.c> <Value> [--text "Caption"] [--culture en-US]
    python pages.py remove    <package> <Page> <Element>
    python pages.py validate  <package> <Page>
    python pages.py run-handler <package> <Page> <request> --case <file.json> [--position N] [--json]
    python pages.py audit     <package> <Page> [--all]
    python pages.py from-schema <package> <Page> [--name UsrOrderForm] [--out Configuration/pages/UsrOrderForm.json] [--compare <page file>]
                                [--culture en-US] [--env <env>] [--workspace <ws>] [--project <project.json>]

`new` makes a page for an object that already exists (scaffold makes pages only with a new object): the template's page,
then a field per --fields column (default: every own column of the object); an existing page is refused. It is built in
a scratch copy and validated first; --dry-run lists the files it would write. `--template mini` makes a process's
pre-configured page (parent BaseMiniPageTemplate, no --entity, one label showing --caption): a page task opens it and
completes on its buttons (`proc.py element ... buttons`).

The page body (<Page>.js) is edited through its JSON marker sections; a bound field gets the
control the designer would give the column's type and a PDS attribute, a grid gets its data
source and collection attribute. Field captions come from the column captions - no resource
strings are written. Every writing command accepts --dry-run. After `clio push-pkg` (clear
SysSchema.IsChanged first) the page renders the new controls; `analyse` of the UI test utility
shows what the browser got.

`from-schema` writes the UI test utility's page file (Configuration/pages/<name>.json) from the page
schema, without a browser: one element per control the utility has a type for, `code` = the element
name, the label as the page shows it, grids with their columns, the template's own buttons and tabs.
With `--env`, `--workspace` or `--project`, every layer of the page is folded first (site copies read
from SysSchemaContent with `--env` / `--project`). A Classic page (a `diff` body, no view config) is always folded, its
parent pages first, into a `"type": "ClassicUI"` file: fields by their column, tabs and the `Tabs` panel, buttons,
details by their schema. `--compare` prints `same` or what differs from an
existing page file (exit code 1 when anything does).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scaffold"))

from creatio_schemas.cli import CommandLine, parse_assignments  # noqa: E402
from creatio_schemas import jscheck  # noqa: E402
from creatio_schemas.jsrun.runner import run_cases  # noqa: E402
from creatio_schemas.environment import open_environment  # noqa: E402
from creatio_schemas.verify import served_command  # noqa: E402
from creatio_schemas.files import write_text  # noqa: E402
from creatio_schemas.page import PageSchema, compare_page_files  # noqa: E402
from creatio_schemas.classicui import ClassicSchema  # noqa: E402
from creatio_schemas.page.fold import folded_page_file, is_freedom  # noqa: E402
from creatio_schemas.platform_version import stamp  # noqa: E402


def new(_, a):
    import shutil
    from scaffold import changed_files, scratch_copy
    from creatio_schemas.resources import Resources
    from creatio_schemas.workspace import BASE_COLUMNS, Workspace
    package = Path(a.package).resolve()
    ws = Workspace(package)
    if ws.find(a.page, "ClientUnitSchemaManager") or (package / "Schemas" / a.page).exists():
        raise FileExistsError(f"{a.page} exists")
    if a.fields and a.template != "form":
        raise ValueError("--fields goes with --template form")
    if (a.template == "mini") == bool(a.entity):
        raise ValueError("--template mini takes no --entity" if a.entity else "--entity is required")
    found = ws.find(a.entity, "EntitySchemaManager") if a.entity else None
    if a.entity and not found:
        raise KeyError(f"object {a.entity} is not in the workspace")
    caption = a.caption or (a.page if a.template == "mini" else "")
    if not caption:
        try:
            base = Resources(found[0]["dir"].parent.parent / "Resources" / f"{a.entity}.Entity").get("Caption", "en-US") or a.entity
        except (OSError, KeyError):
            base = a.entity
        caption = base + (" form" if a.template == "form" else "")
    scratch = scratch_copy(package)
    try:
        page = PageSchema.create(scratch, a.page, a.entity or "", a.template, caption, a.cultures.split(",") if a.cultures else None,
                                **stamp(None, a.project))
        if a.template == "form":
            for col in a.fields.split(",") if a.fields else [c for c in page.workspace.columns(a.entity) if c not in BASE_COLUMNS]:
                page.add_field(col.strip())
        page.save()
        problems = [p for p in PageSchema(scratch, a.page).validate()]
        if problems:
            raise ValueError("validation refuses the page:\n  " + "\n  ".join(problems))
        files = changed_files(scratch, package)
        for rel, f in files.items():
            print(f"  {rel.as_posix()}")
            if not a.dry_run:
                (package / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, package / rel)
    finally:
        shutil.rmtree(scratch.parent.parent, ignore_errors=True)
    print(f"{len(files)} file(s) " + ("would be written (dry run: nothing written)" if a.dry_run else f"written to {package.name}; validation: ok"))


def env_of(a):
    from creatio_schemas.environment import open_environment
    return open_environment(a.env) if a.env else None


def replace(_, a):
    page = PageSchema.create_replacing(Path(a.package), a.page, a.parent_uid, a.caption, a.cultures.split(",") if a.cultures else None, env_of(a),
                                      **stamp(None, a.project))
    print(f"created {page.name} replacing {page.replacing} ({page.descriptor.data['Parent']['UId']}):")
    for path in sorted(page.files()):
        print(f"  {path.relative_to(page.package).as_posix()}")


def grid_caption(page, a):
    if not all("=" in v for v in a.values):
        raise ValueError('give culture=text pairs, e.g. en-US="Amount"')
    print(f"caption of {a.grid}.{a.column}: #ResourceString({page.grid_caption(a.grid, a.column, parse_assignments(a.values))})#")


def inspect(page, a):
    print(page.describe())


def validate(page, a):
    problems = page.validate()
    for p in problems:
        print(p)
    print("ok" if not problems else f"{len(problems)} problem(s)")
    js = jscheck.lines(page.body_path)
    print("\n".join(js))
    return 1 if page.errors() or any(x.startswith("js syntax: ERROR") for x in js) else 0


def add_field(page, a):
    op = page.add_field(a.column, parent=a.parent, row=a.row, col=a.col, span=a.span)
    print(f"add {a.column}: {op['values']['type']} in {a.parent} row {op['values']['layoutConfig']['row']}")


def add_grid(page, a):
    if not a.master:
        print(f"warning: no --master: the grid lists every row of {a.entity}")
    env = env_of(a)
    op = page.add_grid(a.name, a.entity, a.columns.split(","), parent=a.parent, rows=a.rows, editable=a.editable, master=a.master,
                       add_button=a.add_button or bool(a.panel and not a.no_add_button), entity_page=a.entity_page,
                       literal_captions=a.literal_captions, panel=a.panel, before=a.before, env=env)
    print(f"add {a.name}: grid of {a.entity} in {op['parentName']}[{op['index']}]" + (f" of panel {a.panel!r}" if a.panel else ""))


def add_detail(page, a):
    cols = [c.strip() for c in a.columns.split(",") if c.strip()]
    if not cols:
        raise ValueError("--columns must name at least one column")
    captions = None
    if a.caption:
        if all("=" in v for v in a.caption):
            captions = parse_assignments(a.caption)
        elif len(a.caption) == 1:
            captions = a.caption[0]
        else:
            raise ValueError('give culture=text pairs, e.g. en-US="Order items"')
    env = env_of(a)
    op = page.add_detail(a.name, a.entity, cols, master=a.master, tab=a.tab, before=a.before, editable=a.editable,
                         add_button=a.add_button, captions=captions, rows=a.rows, entity_page=a.entity_page, env=env)
    print(f"add {a.name}: detail of {a.entity} in {op['parentName']}[{op['index']}] (master {a.master} -> {page.main_data_source(env)}.Id)")


def extend_grid(page, a):
    cols = [c.strip() for c in a.columns.split(",") if c.strip()]
    if not cols:
        raise ValueError("--columns must name at least one column")
    op = page.extend_grid(a.grid, cols, from_layer=a.from_layer, env=env_of(a))
    print(f"extend {a.grid}: +{len(cols)} column(s) ({', '.join(cols)}), {len(op['values']['columns'])} total")


def list_columns(page, a):
    from creatio_schemas.page.listpage import list_columns as run
    cols = [c.strip() for c in a.columns.split(",") if c.strip()]
    widths = {k: int(v) for k, v in parse_assignments(a.widths or []).items()}
    op = run(page, cols, parse_assignments(a.captions or []), widths, a.culture)
    print(f"DataTable: {len(op['values']['columns'])} column(s) ({', '.join(cols)})")


def add_quick_filter(page, a):
    from creatio_schemas.page.listpage import add_quick_filter as run
    op = run(page, a.column, parse_assignments(a.caption) if a.caption else None, a.name)
    print(f"add {op['name']}: {op['values']['filterType']} quick filter on {a.column}, registered as {op['name']}_Items")


def remove_quick_filter(page, a):
    from creatio_schemas.page.listpage import remove_quick_filter as run
    run(page, a.name)
    print(f"remove quick filter {a.name}")


def sort(page, a):
    from creatio_schemas.page.listpage import sort as run
    if a.none == bool(a.column):
        raise ValueError("give <Column> asc|desc, or --none")
    run(page, a.column, a.direction)
    print(f"sorting: {a.column} {a.direction}" if a.column else "sorting: the template's")


def _texts(values: list[str], what: str) -> dict:
    if not values or not all("=" in v for v in values):
        raise ValueError(f'give {what} as culture=text pairs, e.g. en-US="Approve"')
    return parse_assignments(values)


def add_button(page, a):
    from creatio_schemas.page.actions import add_button as run
    run(page, a.name, _texts(a.caption, "--caption"), a.parent, a.style, a.service, parse_assignments(a.param or []) or None,
        a.confirm, a.refresh, a.visible_when)
    print(f"add {a.name}: crt.Button, click usr.{a.name}Request" + (f" -> POST /rest/{a.service}" if a.service else
                                                                    f" (no handler: add-handler ... usr.{a.name}Request --from <file.js>)"))


def add_handler(page, a):
    from creatio_schemas.page.actions import add_handler as run
    run(page, a.request, a.source.read_text(encoding="utf-8-sig"))
    print(f"add handler {a.request}")


def add_dep(page, a):
    from creatio_schemas.page.actions import add_dep as run
    print(f"{a.module} as {run(page, a.module, a.alias)}")


def call_module(page, a):
    from creatio_schemas.page.actions import call_module as run, module_method
    done = "not written (dry run)" if a.dry_run else module_method(a.module_package or page.package, a.module, a.method, a.request, a.inputs, a.outputs)
    print(f"call-module {a.module}.{a.method}: module {done}, page {run(page, a.module, a.request, a.method, a.when)}")


def set_attribute(page, a):
    from creatio_schemas.page.actions import set_attribute as run
    try:
        value = json.loads(a.value)
    except ValueError:
        raise ValueError(f"--value is JSON (a string is quoted: '\"text\"'), got {a.value!r}")
    print(f"{a.name} = {json.dumps(run(page, a.name, value), ensure_ascii=False)}")


def add_label(page, a):
    from creatio_schemas.page.actions import add_label as run
    op = run(page, a.name, _texts(a.text, "--text"), a.parent, a.style)
    print(f"add {a.name}: crt.Label in {op['parentName']} row {op['values']['layoutConfig']['row']}")


def grid_column(page, a):
    from creatio_schemas.page.actions import grid_column as run
    col = run(page, a.grid, a.column, True if a.readonly else False if a.editable else None, a.width,
              _texts(a.caption, "--caption") if a.caption else None)
    print(f"{a.grid}.{col['code']}: " + json.dumps({k: v for k, v in col.items() if k != "id"}, ensure_ascii=False))


def set_value(page, a):
    page.set_value(a.element, a.property, a.value, a.text, a.culture)
    print(f"set {a.element}.{a.property} = {a.value}")


def remove(page, a):
    page.remove(a.element)
    print(f"remove {a.element}")


def _project_workspace(project: str) -> Path | None:
    path = Path(project)
    ws = (json.loads(path.read_text(encoding="utf-8-sig")).get("package") or {}).get("workspace")
    if not ws:
        return None
    p = Path(ws)
    return p if p.is_absolute() else path.resolve().parent / p


def _primary_culture(package: Path, workspace: Path | None = None) -> str | None:
    from creatio_schemas.describe.index import PackageIndex, packages_of
    target = package if (package / "descriptor.json").is_file() else (packages_of(workspace)[0] if workspace else None)
    if target is None:
        return None
    idx = PackageIndex(target)
    idx.refresh()
    return idx.data.get("culture")


def from_schema(_, a):
    pkg = Path(a.package)
    if a.env or a.workspace or a.project:
        ws = Path(a.workspace) if a.workspace else (_project_workspace(a.project) if a.project else None)
        if ws is None:
            resolved = pkg.resolve()
            ws = resolved.parent if (resolved / "descriptor.json").is_file() else resolved
        env = open_environment(a.env, a.project if not a.env else None) if (a.env or a.project) else None
        culture = a.culture or _primary_culture(pkg, ws)
        data, notes = folded_page_file(ws, a.page, a.name, culture, env)
    elif ClassicSchema.is_classic(pkg, a.page) and not is_freedom(pkg / "Schemas" / a.page, a.page):  # a Classic page folds its workspace layers
        data, notes = folded_page_file(pkg.resolve().parent, a.page, a.name, a.culture or _primary_culture(pkg))
    else:
        page = PageSchema(pkg, a.page)
        culture = a.culture or _primary_culture(page.package)
        data, notes = page.page_file(a.name, culture)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"  # the layout analyse writes: two spaces, LF, no BOM
    if a.out:
        write_text(Path(a.out), text, False)
        print(f"wrote {a.out}: {len(data['elements'])} element(s)")
    elif not a.compare:
        sys.stdout.write(text)
    for note in notes:
        print(f"# {note}")
    if a.compare:
        diff = compare_page_files(json.loads(Path(a.compare).read_text(encoding="utf-8-sig")), data)
        print("\n".join(diff) if diff else f"same (no difference from {a.compare})")
        return 1 if diff else 0
    return 0


def audit(page, a):
    from creatio_schemas.describe.index import _unreadable_line
    from creatio_schemas.page.audit import audit as run

    skipped = {}
    lines = run(page, a.all, skipped=skipped)
    for line in lines:
        print(line)
    if page.replacing:
        print(f"# a replacing copy of {page.replacing}: the counts cover this layer only")
    print(f"{page.name}: {len(lines)} " + ("count(s)" if a.all else "finding(s)"))
    for line in _unreadable_line(skipped=skipped):
        print(line)
    return 1 if lines and not a.all else 0


def layout(_, a):
    from creatio_schemas.environment import open_environment
    from creatio_schemas.page.layout import layout_lines
    print("\n".join(layout_lines(Path(a.package), a.page, a.container, open_environment(a.env) if a.env else None)))


def build() -> CommandLine:
    c = CommandLine(__doc__, "page")
    p = c.command("new", new, "a form or list page for an object that exists; a process's mini page")
    p.add_argument("--project", help="project.json: its environment.platformVersion is the version written")
    p.add_argument("--entity", help="the object (form and list)")
    p.add_argument("--fields", help="comma-separated columns, in this order; default every own column of the object")
    p.add_argument("--caption", help="default: the object's caption + ' form'; mini: the page name")
    p.add_argument("--template", choices=["form", "list", "mini"], default="form")
    p.add_argument("--cultures", help="comma-separated; default the package's cultures")
    p.add_argument("--dry-run", action="store_true", help="list the files, write nothing")
    p = c.command("replace", replace, "a replacing copy of a base Freedom page: descriptor, diff metadata, properties, resources, empty body")
    p.add_argument("--project", help="project.json: its environment.platformVersion is the version written")
    p.add_argument("--env", help="clio environment: the page's UId from the site when the workspace and the catalog lack it")
    p.add_argument("--parent-uid", help="the base page's UId, given")
    p.add_argument("--caption", help="default: the copy's caption in the workspace, else the page name")
    p.add_argument("--cultures", help="comma-separated; default the package's cultures")
    p = c.command("layout", layout, "a grid container over every layer (site copies with --env): the element in each cell, free cells")
    p.add_argument("--container", required=True)
    p.add_argument("--env", help="clio environment: the site's copies too, each body read from the site")
    c.command("inspect", inspect, "elements, attributes, data sources and problems")
    served_command(c, "page", open_environment)
    c.command("validate", validate, "problems; exit code 1 on errors or a JavaScript syntax error")
    p = c.command("run-handler", lambda s, a: run_cases(s.body_path, "handler", a.request, a.case, a.json, a.position),
                  "run a Freedom UI handler from the working copy in Node")
    p.add_argument("request")
    p.add_argument("--case", required=True, type=Path)
    p.add_argument("--position", type=int, default=1, help="one-based position among handlers of this request")
    p.add_argument("--json", action="store_true", help="print raw results as a JSON array")
    p = c.command("add-field", add_field, "a field bound to a column of the page's object", writes=True)
    p.add_argument("column")
    p.add_argument("--parent", default="SideAreaProfileContainer")
    p.add_argument("--row", type=int)
    p.add_argument("--col", type=int, default=1)
    p.add_argument("--span", type=int, default=1)
    p = c.command("add-grid", add_grid, "a grid listing another object's records", writes=True)
    p.add_argument("name")
    p.add_argument("--entity", required=True)
    p.add_argument("--columns", required=True, help="comma-separated column names of the entity")
    p.add_argument("--parent", default="GeneralInfoTabContainer")
    p.add_argument("--rows", type=int, default=6, help="rowSpan in the parent grid container")
    p.add_argument("--editable", action="store_true")
    p.add_argument("--master", metavar="COLUMN", help="the entity's lookup column to this page's record: writes the detail filter (dependencies)")
    p.add_argument("--add-button", action="store_true", help="a New button above the grid (crt.CreateRecordRequest, the master column preset)")
    p.add_argument("--page", dest="entity_page", help="the page the New button opens; default <entity>_FormPage")
    p.add_argument("--literal-captions", action="store_true", help="column captions as plain text (a probe); default: resource strings")
    p.add_argument("--panel", metavar="TITLE", help="the designer's detail: an expansion panel with this title, tools (add, refresh), the grid inside")
    p.add_argument("--no-add-button", action="store_true", help="with --panel: tools without the add button")
    p.add_argument("--before", metavar="ELEMENT", help="at this element's index in its parent (this page's, else the replaced page's)")
    p.add_argument("--env", help="clio environment: read the replaced page from the site for --before or main data source")
    p = c.command("add-detail", add_detail, "the Freedom designer's detail: ExpansionPanel, toolbar, DataGrid and main-DS dependency", writes=True)
    p.add_argument("name")
    p.add_argument("--entity", required=True)
    p.add_argument("--master", required=True, metavar="COLUMN", help="the entity's lookup column to this page's main record")
    p.add_argument("--columns", required=True, help="comma-separated column names of the entity")
    p.add_argument("--tab", metavar="TAB", help="target tab or container; default the page's first tab container in the folded page")
    p.add_argument("--before", metavar="ELEMENT", help="place the panel before this element in its parent")
    p.add_argument("--editable", action="store_true", help="enable inline editing and inline row creation (editable.itemsCreation)")
    p.add_argument("--add-button", action="store_true", help="include the Add button in the panel toolbar (default: Refresh only)")
    p.add_argument("--page", dest="entity_page", help="page name for the Add button's CreateRecordRequest")
    p.add_argument("--rows", type=int, default=6, help="rowSpan of the DataGrid inside the list container")
    p.add_argument("--caption", nargs="+", metavar='en-US=".."', help="panel title resource in one or more cultures")
    p.add_argument("-e", "--env", help="clio environment: read site layers when folding for the default tab, --before or main data source")
    p = c.command("extend-grid", extend_grid, "add columns to a grid defined by a lower layer (merge columns, attributes and DS paths)", writes=True)
    p.add_argument("grid")
    p.add_argument("--columns", required=True, help="comma-separated column names to append to the grid")
    p.add_argument("--from-layer", metavar="PACKAGE", help="lower package defining the grid (workspace or site with -e)")
    p.add_argument("-e", "--env", help="clio environment: read the lower layer from the site")
    p = c.command("grid-caption", grid_caption, "a grid column's caption as a page string, in each culture given", writes=True)
    p.add_argument("grid")
    p.add_argument("column", help="the column's code, path or the part after <DS>_")
    p.add_argument("values", nargs="+", metavar="culture=text")
    p = c.command("list-columns", list_columns, "a list page's own DataTable columns, replaced: captions as page strings", writes=True)
    p.add_argument("--columns", required=True, help="comma-separated columns of the page's object, in order")
    p.add_argument("--captions", nargs="+", metavar="Column=Text", help="default: the column's caption")
    p.add_argument("--widths", nargs="+", metavar="Column=N")
    p.add_argument("--culture", default="en-US", help="the culture of the captions")
    p = c.command("add-quick-filter", add_quick_filter, "a lookup or date quick filter on a list page, registered on Items", writes=True)
    p.add_argument("column")
    p.add_argument("--name", help="the element name; default QuickFilterBy<Column>")
    p.add_argument("--caption", nargs="+", metavar='en-US=".."', help="default: the column's caption")
    p = c.command("remove-quick-filter", remove_quick_filter, "drop a quick filter and its filterAttributes entry", writes=True)
    p.add_argument("name", help="the filter's name or the column it filters")
    p = c.command("sort", sort, "a list page's default sorting; --none clears the page's own", writes=True)
    p.add_argument("column", nargs="?")
    p.add_argument("direction", nargs="?", choices=["asc", "desc"], default="asc")
    p.add_argument("--none", action="store_true")
    p = c.command("add-button", add_button, "a button; --service: its handler posts the record to a REST service", writes=True)
    p.add_argument("name")
    p.add_argument("--caption", nargs="+", required=True, metavar='en-US=".."')
    p.add_argument("--parent", default="SideAreaProfileContainer")
    p.add_argument("--style", default="default", help="the button's color: default, primary, accent, ...")
    p.add_argument("--service", metavar="SERVICE/METHOD", help="POST /rest/<Service>/<Method> on click")
    p.add_argument("--param", nargs="+", metavar="name=$Attr", help="the call's body: $Attr a page attribute, $Attr.value a lookup's id, else a literal; default recordId=$Id")
    p.add_argument("--confirm", metavar="LABEL", help="a required text input beside the button, sent as comment")
    p.add_argument("--refresh", action="store_true", help="reload the page's data source after success")
    p.add_argument("--visible-when", metavar="ATTRIBUTE", help="the button's visible binds to this attribute")
    p = c.command("add-handler", add_handler, "a handler for a request, its function read from a file", writes=True)
    p.add_argument("request")
    p.add_argument("--from", dest="source", required=True, type=Path, help="a file with `async (request, next) => {...}`")
    p = c.command("add-dep", add_dep, "a SCHEMA_DEPS module and its SCHEMA_ARGS name", writes=True)
    p.add_argument("module")
    p.add_argument("alias")
    p = c.command("call-module", call_module, "a domain JS module's method called by a handler: SCHEMA_DEPS, the one-line handler, the module stub", writes=True)
    p.add_argument("--module", required=True)
    p.add_argument("--handler", dest="request", required=True, metavar="REQUEST", help="e.g. crt.HandleViewModelAttributeChangeRequest")
    p.add_argument("--method", required=True)
    p.add_argument("--when", metavar="ATTRIBUTE", help="call for this attribute's change only")
    p.add_argument("--module-package", type=Path, help="the package folder that holds the module; default the page's package")
    p.add_argument("--in", dest="inputs", default="", help="the contract's in, for the stub's comment")
    p.add_argument("--out", dest="outputs", default="", help="the contract's out, for the stub's comment")
    p = c.command("set-attribute", set_attribute, "a page attribute with a value", writes=True)
    p.add_argument("name")
    p.add_argument("--value", required=True, help="JSON")
    p = c.command("add-label", add_label, "a crt.Label with its page string", writes=True)
    p.add_argument("name")
    p.add_argument("--text", nargs="+", required=True, metavar='en-US=".."')
    p.add_argument("--parent", default="SideAreaProfileContainer")
    p.add_argument("--style", default="body", help="labelType: body, caption, headline-1 .. headline-6, ...")
    p = c.command("grid-column", grid_column, "one column of a grid the page writes columns for: readonly, width, caption", writes=True)
    p.add_argument("grid")
    p.add_argument("column", help="the column's code, path or the part after <DS>_")
    flag = p.add_mutually_exclusive_group()
    flag.add_argument("--readonly", action="store_true")
    flag.add_argument("--editable", action="store_true", help="drop readonly")
    p.add_argument("--width", type=int)
    p.add_argument("--caption", nargs="+", metavar='en-US=".."')
    p = c.command("set-value", set_value, "one property of an element; a #ResourceString(Key)# value gets its B2 entry and string", writes=True)
    p.add_argument("element")
    p.add_argument("property", help="a.b.c sets a nested property")
    p.add_argument("value")
    p.add_argument("--text", help="the string's text for #ResourceString(Key)# (needed when the page has no such string yet)")
    p.add_argument("--culture", help="the culture of --text; default en-US; the page's other cultures stay without the key (`resources.py missing` lists them)")
    p = c.command("remove", remove, "drop an element with its attribute and data source; a template's element gets a remove op", writes=True)
    p.add_argument("element")
    p = c.command("audit", audit, "what makes the page slow: counts over thresholds; exit code 1 on any finding")
    p.add_argument("--all", action="store_true", help="print every count, thresholds ignored")
    p = c.command("from-schema", from_schema, "the UI test utility's page file, from the page schema")
    p.add_argument("--name", help="the page name cases `open`; default <Object>Form for <Object>_FormPage")
    p.add_argument("--culture", help="the culture of the labels (the browser's language); default the package's primary culture")
    p.add_argument("--out", help="file to write (default: print)")
    p.add_argument("--compare", metavar="PAGE_FILE", help="print `same` or the differences from this page file")
    p.add_argument("--env", help="clio environment: fold every layer of the page in site order (site-only layers read from SysSchemaContent)")
    p.add_argument("--workspace", help="workspace folder (default: the package's parent folder); folds every workspace layer in dependency order")
    p.add_argument("--project", help="project.json: gives --env and --workspace at once")
    return c


def main(argv=None) -> int:
    return build().run(sys.argv[1:] if argv is None else argv,
                       lambda a: None if a.command in ("new", "replace", "layout", "from-schema", "served") else PageSchema(Path(a.package), a.page))


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # S33-T09: a Cyrillic caption must not need PYTHONIOENCODING
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")
    sys.exit(main())
