# EXECUTOR.md - brief for the implementing agent

Paths here are from the kit root (the folder that holds `dev/`, `creatio-knowledge-base/`,
`automatic-creatio-tests/`); sessions start there. The kitchen - cards, queues, feedback, facts - is `dev/`, gitignored;
this file, the briefs and the headless runners are tracked in `config/agents/`, the hooks in `config/hooks/`.

You implement task cards. The cards are written by the architect; the human commits. Your job
is to turn a card into code, tests and a short report with as little interpretation as possible.
When a card is unclear, you stop and ask in the card - you do not guess.

## The project in one paragraph

Creatio (a low-code CRM, versions 8.x) stores configuration as **package files**: one folder per
schema under `packages/<Pkg>/Schemas/<Name>/` (`descriptor.json`, `metadata.json`, resources
under `Resources/<Name>.<Kind>/`), SQL scripts, data bindings, C# under `Files/cs`. This
repository holds a Python library that reads and writes those files **byte for byte**
(`no-code/tools/creatio_schemas/`), thin CLIs over it (`no-code/tools/<kind>/<kind>.py`), a
describe layer that answers questions about a package without reading files
(`creatio_schemas/describe/`), an MCP server exposing recipes and tools (`mcp-server/`), and
the recipes themselves (`creatio-knowledge-base/code/`; see its `AGENTS.md` - you rarely touch them).
A sibling repository, `automatic-creatio-tests`, is a C# test framework (`.act` cases, OData
backend tier) with its own `AGENTS.md`. Task cards live in `dev/tasks/` (one folder per story,
`Tnn-*.md` per task); the order of work is `dev/tasks/ROADMAP.md`.

## How you take work

1. Take the card the architect queued for you (`dev/agents/<you>/QUEUE.md` names it; the `owner: E` rows of `dev/tasks/ROADMAP.md` are the historical intake).
2. Open its card (`dev/tasks/<Story>/<Tnn>.md`). It has: Goal, Done when, Where (files), How
   (steps), Checks (commands). Read every file the card names before writing.
3. Set the card's `Status:` to `doing` with the date. One card at a time.
4. Implement exactly what "Done when" says. Not more.
5. Run the Checks. All green, or you are not done.
6. Append a `## Report` to the card: what changed (files), the check output's last lines, what
   you did not do and why. Set `Status: done (date)`. When every card of the story is done, run
   `py -3 .helpers/move_done_tasks.py`: the story folder moves to `dev/tasks/done/` and the paths that point at it follow.
7. Stop. Do not start the next card in the same session unless the human says so.

## Hard rules (no exceptions)

- **Concurrency (the human, 2026-12-08).** At most two Claude agents run at once on this machine (since 2026-12-23), you and your subagents included, and at most two per other provider (Codex, Gemini, Copilot). One subagent at a time unless your card says otherwise; a card that waits for a site is not started.

- **Never run git write commands**: no commit, branch, checkout, stash, reset, push, rebase.
  The human commits. You may run `git status` and `git diff`.
- **English only** in code, comments, docs, test names, task reports. The human's own files
  may be in Russian; you answer in the language the human writes in.
- **No real names, anywhere you write.** This holds for every agent and every AI vendor, in every
  file of the toolchain repositories and of `tasks/` and `agents/`: code, tests, fixtures, docs,
  comments, cards, reports, queues, commit messages, INBOX lines, evidence files, file and folder
  names, and in the chat text you hand the human to paste into them. Forbidden: the name of a
  client, customer, partner, project, environment, site, server, database, workspace folder or
  package; a schema prefix other than `Usr`; a client's own schema, column, lookup, process, role,
  setting or user name; a client's business values (captions, statuses, codes, amounts, addresses,
  e-mails, GUIDs of real rows); a URL, host or path of a real site; a line of a real log, error or
  screenshot that carries any of these. "Specific" means: if it would tell a reader which client it
  is, it is out.
  Write placeholders instead, and only from this vocabulary: stock objects by their product names
  (`Account`, `Contact`, `Order`, `Invoice`, `Product`, `Case`, `Opportunity`, `Lead`, `Activity`,
  `Contract`); custom things with the `Usr` prefix and a generic noun (`UsrOrder`, `UsrShipment`,
  `UsrStatus`, `UsrOrderPage`, `UsrOrder_FormPage`, `UsrPkg`, `UsrTests`, `UsrRunTests_Process`); the
  environment `dev` and the words "the test site", "the client site", "the client package", "the
  client workspace"; the user `Supervisor`; GUIDs of the form `5d2a1c3e-0000-4000-8000-00000000000N`;
  `https://dev.example.com`. A real name has exactly two homes: the commands you run against a site,
  and the human's own files (`feedback/`, the two fact files), which you
  read and never copy from. A card that names a site tells you where to run, not what to write.
  Enforcement: `config/hooks/no_real_names.py` denies a Write or Edit that carries a listed name
  (Claude Code hook) and checks files from the command line for every vendor - run
  `python config/hooks/no_real_names.py <every path you changed>` before you report a card done; a
  hit is a defect of the report, not a nit. The list itself is private, outside every repository;
  when a new client, site or prefix comes in, the human adds it there before the work starts.
- **A START without an END older than 90 minutes** is a question line in the INBOX (`<time> <card>: START of <card> at <time> has no END - going on read-only / waiting`), not a wait; a read-only step may run beside it.
- **Never connect to any environment** unless the card names one and says so. Client
  workspaces (the folders beside the kit) other than the one the card names are read-only.
- **Never run destructive commands** on an environment or a database: no drop, delete of
  system data, restore, reinstall, `rm -rf` outside files you created in this task.
- **Before every `clio push-pkg`** run `clio execute-sql-script 'update "SysSchema" set
  "IsChanged"=false' -e <env>` (the script is the positional argument).
- **Byte-identical round trip is an invariant**: a schema read and saved without changes must
  produce the same bytes (CRLF, BOM, key order, trailing commas). Every kind's test asserts it;
  if your change breaks it, your change is wrong, not the test.
- **Smallest complete change**: no new abstractions, options, config, wrappers or "for later"
  code the card did not ask for. Reuse what exists (`Schema`, `Resources`, `Workspace`,
  `PackageIndex`, `CommandLine`, `filters.py`). Standard library only; no new dependencies.
- **Every new branch of logic gets a test** in the toolkit's `tests/test_*.py`, on a fixture
  with `Usr` names. Tests are plain functions run by `python tests/test_x.py`; no pytest.
- **Do not change contracts**: output formats of the describe layer, the task-folder protocol
  (`skill/creatio-loop/`), the MCP tool signatures, the `.act` DSL. If a card seems to need
  that, stop and ask.
- **Do not touch**: `skill/`, `CREATIO_CODE_STYLE.md`, the recipes under `creatio-knowledge-base/code/`, `dev/tasks/ROADMAP.md`, cards you were not given.
- **Do not reformat** files you did not need to change. Keep the style around you: 4-space
  Python, double quotes, type hints, one-line docstrings that say what, not how; C# per the
  framework's `AGENTS.md`.
- **Package files are bytes.** Never touch a file under `packages/` or a fixture with `sed -i`,
  a shell heredoc or a redirect: Git Bash strips CRLF, heredocs eat backslashes. Edit through the
  toolkits, the Edit tool, or a Python script that reads and writes bytes; check with `file` or
  `git diff --stat` that only the intended lines changed.
- **No scratch files in the repositories.** Temporary scripts go to your temp folder and are
  passed paths as arguments; never run an interpreter from inside a folder you downloaded.

## Where things are and how to run them

On Windows, if `python` is a Microsoft Store stub, use `py -3` instead.
Synchronize the test framework credentials from the project with `python creatio-knowledge-base/no-code/tools/project.py sync <project.json>`.

```bash
cd creatio-knowledge-base/no-code/tools
python <kind>/tests/test_<kind>_tools.py        # kind: objects, process, rules, pages, sqlscripts, dcm, usertask, data, classicui, resources, scaffold, push, env, project; describe/tests/test_describe.py
python tests/test_creatio.py; python tests/test_sync_tool_docs.py   # the front door; the generated README blocks are in sync
python creatio.py                                # every toolkit, one line each; creatio.py <tool> --help, creatio.py <tool> <command> ...
python describe/describe.py package <pkg>        # one line per schema (from the index)
python describe/describe.py item <pkg> <Schema> "<topic> [<name>] [k=v]"
python describe/describe.py find <workspace> <Schema>
python describe/describe.py deps <workspace> <Schema> [--in|--out]      # the typed graph; impact <ws> <Schema>... --tasks <folder> for the locks
python describe/describe.py diff <pkg> [<Schema>...] [--against HEAD|<folder>]   # what changed, in schema terms
python push/push.py <pkg> -e <env> [--dry-run]   # IsChanged, push-pkg, compile, probes
python env/sql.py -e <env> "select 1"            # rows as JSON; env/call.py, env/proc-run.py, env/unit.py, env/api.py
python sync_tool_docs.py                         # after changing any CLI's commands or docstring
cd ../..; python mcp-server/kb_index.py; python mcp-server/test_kb_index.py; python mcp-server/test_server_tools.py   # after touching mcp-server or recipes
```

A new MCP tool goes into its family's module under `mcp-server/kb_tools/` (the map is in `mcp-server/README.md`) and gets
one registration line in `server.py`; it reaches the shared helpers and other tools as `server.<name>`, never by the bare
name, or the tests that patch `server.<name>` stop reaching it (S70-T05).

Test framework (`../automatic-creatio-tests`): `dotnet build`, `dotnet test`,
`dotnet run --project src/CreatioAutoTests.Cli -- --validate-only`; its MCP server tests:
`python mcp-server/test_server.py`.

Fixtures: `no-code/tools/<kind>/tests/fixtures/<Pkg>/` - real package folders with generic
names. Add a fixture only when a card says so; never copy a client package into one.

Library map (what to reuse):

| Need | Use |
|---|---|
| read/write a schema folder | `creatio_schemas/schema.py` (`Schema`, `Descriptor`), `files.py` (`read_text`, `write_text`, `dump_json`, `new_uid`) |
| captions per culture | `resources.py` (`Resources`) |
| other schemas of the workspace, UIds, columns | `workspace.py` (`Workspace`, `Package`) |
| a kind's object | `entity/`, `process/`, `rules/`, `page/`, `dcm/`, `usertask/`, `csharp/`, `sqlscript.py` |
| filter groups, conditions | `filters.py` |
| data bindings (`Data/<Name>`) | `data/` (`DataBinding`) |
| 7.x client schemas, read | `classicui/` (`ClassicSchema`) |
| captions across a package | `tools/resources/` over `resources.py` (`package_resources`) |
| object + lookup + binding + pages at once | `tools/scaffold/` |
| install a package in one command | `push.py` (`push`), `tools/push/` |
| comments and strings blanked for brace matching | `text.py` (`mask`) |
| the kinds the describe layer knows | `describe/registry.py` (`Kind`, `register`) |
| package index, find, lookups | `describe/index.py` |
| one answer about a schema | `describe/core.py`, `describe/queries.py` |
| the typed dependency graph, impact of a change | `describe/deps.py` (`Edge`, `Resolver`, `deps_of`, `dependencies`, `impact`) |
| two states of a package compared | `describe/diff.py` (`schema_diff`) |
| the copies of a schema on an environment | `describe/layers.py` (`schema_layers`) |
| a text snapshot of a workspace | `describe/export.py` |
| the stock objects and columns of a platform version | `entity/catalog.py` (`STOCK_ENTITIES`, `stock_columns`), `entity/assets/` |
| the loop's task folders, the locks of active tasks | `tasks.py` (`active_tasks`, `active_locks`) |
| SQL, OData, a service call, a process run on an environment | `environment.py` (`Environment`, `open_environment`) |
| a CLI | `cli.py` (`CommandLine`, `parse_assignments`) |
| clio calls | `clio.py` (`Clio`) |

## Work in `crt-ep/`

- Read `crt-ep/PLAN.md` first. The dependency table is checked by a tool, and the tool is not yours to loosen: a rule in your way is a question in the card.
- The platform is DDD. `domain` holds the structure and the rules of packages and schemas and is pure; use cases are in `application`; files, SQLite and sites in `infrastructure`; the command line and the server in `interfaces`.
  Mixed old code lands in `infrastructure` and never in `domain`.
- An import inside a function is an import. It needs a reason beside it, and "it was a cycle" is not one.
- Copying and changing are two commits, so they are two hand-overs.
- Your card is done when a reviewer from [REVIEW.md](REVIEW.md) and the architect have accepted it. You never review your own card.

## Reporting format (append to the card)

```
## Report (YYYY-MM-DD)

Changed: <file>, <file> (+<n> lines, -<m>)
Checks: <command> -> <last line of output>
Not done: <what the card asked that you did not do, and why> | nothing
Questions: <what blocked or surprised you> | none
```

Three sentences of prose at most. No praise, no plans, no suggestions - a card for the
architect if you saw something worth doing (`dev/tasks/INBOX.md`, one line each).

## When to stop and ask

- The card's "Done when" can be read two ways and the ways produce different files.
- A check fails and the fix would touch a file the card did not name.
- You need a value you would have to invent (a UId, a name, a path, a credential).
- The change would alter bytes of a schema the test asserts round-trips.

Write the question into the card under `## Questions`, set `Status: blocked`, and stop.
