---
description: The application manifest of a task (application.toon) - one validation pass before any file is written (every dev DSL file dry-run, the layer gate, the schemas.json locks, AC coverage, ownership), the five-layer packages and the application descriptor from it, and the spec rows applied in order through their toolkits.
---

# Spec: the application manifest and its three verbs

The loop's step 0 and 1 (S69-T03). A task folder holds `application.toon`: one manifest over the application, its
packages per level, the requirements with their AC ids, the spec files with the package each one writes, the contracts
and the test cases. `validate` reads it and every file it names in one pass and writes nothing; `scaffold` writes the
workspace, the packages and the application descriptor; `apply` runs the spec rows into the packages. The package files
stay the source of truth: the manifest describes a change set, it is never compiled into a second copy of them.

| File | What it does |
| --- | --- |
| `spec.py` | CLI (the commands are listed under Commands) |
| [`../creatio_schemas/spec.py`](../creatio_schemas/README.md) | the library (`Manifest`, `validate`, `scaffold`, `apply`) |
| `tests/test_spec.py` | `python tests/test_spec.py`; fixture task folders under `tests/fixtures/tasks/` |

## Commands

<!-- commands:start -->
```
python spec.py validate <task folder> [--project <project.json>] [-e <env>]    every finding `<file>:<row> <kind> <text>`, exit 1; or `ok: N files, M schemas, K tests`
python spec.py scaffold <task folder> [--project <project.json>] [-e <env>] [--dry-run]   workspace, architecture.json, packages, Files/app-descriptor.json
python spec.py apply    <task folder> [--project <project.json>] [-e <env>] [--dry-run]   the spec rows in order through their toolkits; the first stop writes nothing
```

| command | what it does |
| --- | --- |
| `validate` | one pass over the manifest: files, DSL dry runs, the layer gate, the locks, AC coverage, ownership |
| `scaffold` | the workspace, architecture.json, the packages per level and the application descriptor |
| `apply` | the spec rows in order through their toolkits; the first stop writes nothing |
<!-- commands:end -->

## The manifest

The S60 file style (`creatio_schemas/toon.py`): a blank line ends a block, the block's head row names it, positional rows
follow, `#` starts a comment, a cell with a comma is quoted. A list cell (depends on, AC ids, requirement ids) is space
separated.

```
# The manifest of task 001
application,UsrOrdersApp,Internal orders,,UsrOrdersNoCode

packages
UsrOrdersObjects,1,CrtCoreBase
UsrOrdersData,2,UsrOrdersObjects
UsrOrdersSourceCode,3,UsrOrdersData
UsrOrdersNoCode,4,UsrOrdersSourceCode
UsrOrdersBatch,5,UsrOrdersNoCode

requirements
R-1,"The server builds the label on every save: the first word, a dash, four digits",AC-01 AC-02 AC-08
R-2,The form shows the label and nobody types it,AC-06

spec
spec/objects/UsrOrder.toon,UsrOrdersObjects,R-1 R-2
spec/rules/UsrOrder.rules.toon,UsrOrdersNoCode,R-2
spec/pages/UsrOrder.pages,UsrOrdersNoCode,R-2

contracts
service,UsrOrderService,UsrOrdersSourceCode,/rest/UsrOrderService/Read,"id:Guid","label:string",UsrOrder,,,AC-01

tests
tests/UsrOrdersSourceCode/integration/AC-01-label-on-create.act,AC-01
tests/UsrOrdersSourceCode/integration/AC-02-label-follows-number.act,AC-02
tests/UsrOrdersNoCode/e2e/AC-06-label-is-read-only.act,AC-06
```

A contract row has ten positional cells. Use spaces between object names, caller names and AC IDs.

| Cell | Value |
| --- | --- |
| `kind` | `service`, `listener`, `js-module`, or `sql-script` |
| `name` | Unique component name |
| `package` | Package that owns the component |
| `endpoint` | `/rest/<Service>/<Method>`, `<Object>.<Event>`, or the installed JS module schema name. Leave empty for SQL. |
| `in`, `out` | Quoted comma-separated `name:type` lists. Use a named type such as `result:void` when the service returns no data. |
| `reads`, `writes` | Object names |
| `calledBy` | Page or process names from the spec |
| `ac` | Acceptance criterion IDs |

`verify_pushed` reads contracts for the package from active tasks under the project's `paths.tasks`. It checks
installed declarations and client dependencies. Acceptance criteria and their tests specify the component's behaviour.

| Block | Row | Meaning |
| --- | --- | --- |
| `application` | `application,<Code>,<Caption>,<workplace>,<Package>` (the head row is the row) | `<Package>` carries `Files/app-descriptor.json` over itself and the packages below it; the workplace is carried, not written yet |
| `packages` | `<Package>,<level 1-5>,<depends on>` | one row per layer (creatio-architecture's five levels); level 4 may hold several domain packages |
| `requirements` | `<id>,<text>,<AC ids>` | the AC ids are those of plan.md's acceptance table |
| `spec` | `<file>,<Package>,<requirement ids>` | a dev DSL file: `objects/*.toon`, `*.rules.toon`, `*.process.toon`; or a `*.pages` script: one `pages.py` command per line without the package (the row's package goes after the command) |
| `contracts` | the rows S69-T04 defines | read and kept, not checked yet |
| `tests` | `<file>,<AC ids>` | a case file (`.act`) per AC; an AC of tier `unit` or `probe` in plan.md needs none |

A path is looked up under the task folder, then beside project.json, then in the workspace (`package.workspace`).
project.json is `--project`, or the first one in the task folder or above it.

## What the tools write

- **`validate`** writes nothing. It copies `<workspace>/packages` (without `Files`) to a scratch folder, adds a bare
  descriptor for a package the manifest names and the workspace lacks, runs every spec row there in order through its
  toolkit, and reports one line per finding, `<file>:<row> <kind> <text>`, exit 1; or `ok: N files, M schemas, K tests`.

  | Kind | What |
  | --- | --- |
  | `manifest` | a level outside 1-5, the application's package or a spec row's package not in `packages`, no application row |
  | `missing` | (a) a spec or test file the row names does not exist |
  | `dry-run` | (b) a toolkit's stop on that file (`<dsl file>:<row>`; a stop that names no row is placed on the row it quotes, else the row of the column or object it names, else 0) |
  | `arch`, `level` | (c) an upward `DependsOn` among the package rows; the layer gate (`arch_report`) over the scratch result with `architecture.json`, else with the levels of the packages block; a package whose level differs from architecture.json; a spec file in a level its kind does not go to (objects 1, rules 4, processes 3 or 4, pages 4) |
  | `lock` | (d) a schema a row writes or names that another active task's `schemas.json` holds; with the task's own `schemas.json`, a schema it does not list |
  | `coverage` | (e) a requirement without an AC id, an AC without a test row whose plan.md tier is not unit/probe, a test row's AC in no requirement, a spec row's requirement id not in requirements |
  | `ownership` | (f) a file named by two rows (spec or tests), a schema (package and name) written or named by two spec rows |

- **`scaffold`** - the workspace (`clio create-workspace --empty` when `.clio/workspaceSettings.json` is missing: the
  `.build-props`, `.solution`, `.nuget` folders and the solutions the unit build reads, gap 201), `architecture.json` from
  the packages block when the file is missing (plus a `prefix` rule with `package.prefix`), every missing package in level
  order through `scaffold.py`'s `create_package` (level 3 an assembly package with `Files/<Pkg>.csproj`; the other levels
  plain packages: no `Type`, no csproj, so their push runs no package build), the packages added to
  `workspaceSettings.json`, and `Files/app-descriptor.json` in the application row's package. A package or a descriptor
  that exists is kept. A platform dependency's UId is read from the site (`-e`, else `environment.clioName`): one select.
- **`apply`** - refuses before `scaffold` (a missing package folder); otherwise runs the rows in a scratch copy in order,
  stops at the first stop with nothing written, else copies the changed files into the workspace (`written: N file(s) in
  <packages>`). A second apply is a diff: the DSL files are (a row that matches the package changes nothing), and a `.pages` line that an earlier
  apply ran is kept (`applied before, kept`; the ledger is `spec-applied.json` in the task folder, written after a successful apply, keyed by
  the line text and its occurrence), so an edited or added line runs and an untouched line does not. A line removed from a script
  or a row removed from a file is not undone: `apply` adds and changes, never deletes.
  `--dry-run` prints the rows' lines and the files that would change. The push is the dev's next step:
  `push.py project <project.json> -e <env>` (MCP `push_package("*", env, project=...)`) pushes every package of the
  workspace in DependsOn order in one call.

## How it is stored

`Files/app-descriptor.json` has the shape `clio add-package --as-app` writes (`Name` the caption, `Code`, `Maintainer`,
`Version`, `RequiredPlatformVersion` from `environment.platformVersion`, `Packages` with `UId` and `Name`). It lists the
application package and the manifest packages it depends on (transitively); a package above it - level 5, removable after
use - stays out. push-pkg of the package that carries it registers the application (a `SysInstalledApp` row, one
`SysPackageInInstalledApp` row per listed package) only when every listed package is on the site already (P-2.34): the
project push installs the packages below first, so one `push.py project` call ends with the application.
`clio uninstall-app-remote <Code>` removes the application and every listed package.

## Verified

Site a (8.3.2), 2026-12-09, S69-T03 (P-2.34): two empty packages, the second carrying the descriptor over both, pushed with
`clio push-pkg`: the application with both packages in `SysInstalledApp` and `clio list-apps`; a descriptor listing a package
not on the site registers nothing and says nothing. The loop on benchmark 001 in five layers: `validate` ok, `scaffold` (5 s,
one site select), `apply` (19 files), one `push.py project` call over the five packages, the integration cases run against them.

## Checks

```bash
python spec/tests/test_spec.py
python spec/spec.py validate spec/tests/fixtures/tasks/ok
```
