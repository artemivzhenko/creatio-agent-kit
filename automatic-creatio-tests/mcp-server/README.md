# creatio-tests MCP server

Gives an agent the utility without a shell: read the DSL and the cases, validate, run, analyse a
page, list schemas, and read the last report. Page analysis writes a page configuration file.

| Tool | What it does |
| --- | --- |
| `overview()` | where things are, the described pages and processes, the loop |
| `dsl()` | `docs/dsl.md` |
| `cases(folder)`, `case(name)` | the `.act` files and their text |
| `page_config(name)`, `process_config(name)` | `Configuration/pages/<name>.json` (or a `PagesFolders` entry of the env config), `Configuration/processes/<name>.json` |
| `validate(filter, package, project)` | `--validate-only`, no environment needed; a `# framework:` case is listed as `gap` |
| `run(filter, verbose, task_folder, task, package, project)` | runs the cases, returns the report; with `task_folder` every case writes `<dir>/evidence/<AC>-report-N.txt` (from its `# ac:` line) and a draft report row; with `package` the re-test of `<workspace>/tests/<package>`: `dotnet test` of `unit/`, then its `integration/` and `e2e/` cases, the head `unit:` / `integration:` / `e2e:` / `not runnable:` |
| `analyse(page_path, name, include_hidden, dry_run, project, force)` | describes a live page and keeps an existing file when zero controls are found unless `force` is set |
| `schemas(text, list_pages)` | the instance's page schemas |
| `last_report()` | the newest `Reports/run-*.txt` |

## Install

```powershell
dotnet build                                            # the tools run the built creatio-tests.exe
python -m venv mcp-server\.venv
mcp-server\.venv\Scripts\python.exe -m pip install "mcp>=2.0"
claude mcp add --scope user creatio-tests -- <repo>\mcp-server\.venv\Scripts\python.exe <repo>\mcp-server\server.py
```

The repository root is the parent of this folder (`CREATIO_TESTS_ROOT` overrides it); a run may
take minutes, `CREATIO_TESTS_TIMEOUT` (seconds, default 1800) bounds it. With `project`, `run`,
`validate`, and `analyse` use that workspace's `tests/.config/`, created by `project.py sync`.
Without `project`, the CLI uses `CREATIO_TESTS_CONFIG` if set, then warns on shared
`Configuration/` fallback. A filtered `run` requires `package` or `project`.

Before a `validate`, `run`, `analyse` or `schemas` call the server compares the newest `*.cs` / `*.csproj` under `src/` with the built exe; when a source is newer it runs `dotnet build -c <configuration>` once and starts the answer with the last line of that build.
With `CREATIO_TESTS_NO_BUILD=1` it does not build: the answer starts with a warning that names the stale exe and the build command.

Check: `mcp-server\.venv\Scripts\python.exe mcp-server\test_server.py` (calls the tools as
functions; `validate` runs the real command line).
