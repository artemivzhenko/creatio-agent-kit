# Changelog

The kit has no numbered releases before 1.0.0; `alpha-kit` (2026-11-21) is the first tag. Versions follow semver loosely:
a minor version is a round of stories, a patch is a fix. Each entry names the stories under `dev/tasks/done/`.

## 1.1.0 - 2026-12-08 (the closing round)

Stories S64, S65, S67 and the tails of S53-S57 closed; S32, S53 T03-T05, S56 T06 §3 and S66 T02-T07 moved to
`dev/tasks/BACKLOG.md` for the research that follows this release.

### Push and verification
- `push.py` builds the package (`BuildPackage`) instead of rebuilding the configuration: 521 s -> 276 s on the same package,
  167 s for a `Files/cs`-only change; `--full-rebuild` is the human's last step, never the default (S67-T01).
- `verify_pushed` and the push step `site matches package` compare SQL scripts, indexes and rights bindings with the site;
  `--strict` stops on a site-only difference (S67-T06).
- The bin folder resolves from clio's settings without elevation; `foreign files` without `--task` is a line, not a stop (S67-T14).
- Removing a probe package documented: `Maintainer`, `unlock-package`, `delete-pkg-remote` (S67-T08/T09).

### Knowledge
- 13 facts: who may start a process and the process-start right, rights refusals over OData and DataService, the OData
  right per role, parallel writes without a transaction, the 302 after a restart, section visibility rows, the timer zone,
  test users (S67). 185 fact records, 171 verified (with the two of pull request 1).
- Two recipes: refusing a service call with a status and a reason; enforcing a rule over several rows under parallel writes (194 recipes with the two SQL recipes of pull request 1).
- Rights definitions by package SQL script (pull request 1, HubertPacia): two PostgreSQL recipes that write column
  rules (`SysEntitySchemaColumnRight`) and default record rules (`SysEntitySchemaRecordDefRight`) per object, facts
  P-3.19 and P-3.20 (8.3.4), the standards skill narrowed to "no record right by SQL", `objects.py set` with
  repeated `--on`/`--off` adding up.
- `SECURITY.md` and `THREAT-MODEL.md` final: MIT, fully open, GitHub private vulnerability reporting, 7 / 14 / 90 days (S56-T07).

### Toolkits and the dev DSL
- Round three of the dev DSL: nested elements in the process file, the missing element kinds, column references resolved
  against the index, the rules file complete, a project folder applied with one push, record waits bound to the start record (S65).
- Verbs: `data.py sysop | proc-rights | section`, `roles.py add-user | remove-user`, `pages.py list-columns |
  add-quick-filter | remove-quick-filter | sort | add-button | add-handler | add-dep | set-attribute | add-label |
  grid-column`; the process DSL `rights,run,<Role>` row and the timer `zone` (S67).

### Test framework
- DSL words: `http`, `parallel` + `check-parallel`, `start ... expect error`, relative dates, `edit-row`, `rows are ... in
  any order`, `within <ms> over <n>`; the login retry on 301/302/401; quick filters on 8.3.2; the footer row excluded (S55-T09, S67).

### Review round and the paired pilot
- S64: the evidence gate needs a frozen acceptance table; `call` and `run_process` are mutations with reconciliation; the
  secrets hook and pinned dependency hashes; the dependency reference corpus; negative tests for the gate and `merge-run`;
  certification keyed by generator hash; forty knowledge questions measured; NFR rows need observations.
- The paired pilot against the vendor's toolkit (CEEB, three phases): 264 vs 247 points; the lessons became S67
  (`dev/benchmark/paired/results.md`).

### Skills
- author v5 (one agent by default), dev v6 (the push budget, the repair section), standards v3 (money, refusals, the OData
  right, test users), tester v3 (the security rows), the plan template (requirements to UI, rules under parallel writes).

### Closing round (2026-12-08)
- Seeded defects (S55-T03): ten builder mistakes on the benchmark packages, each pushed to a site and handed to an
  independent tester; 6 caught, 2 false successes (a column type the probe cannot see against the plan; a tester that
  "fixed" the dev's wrong unit test), 2 misses by construction (no acceptance row covers rights or the families
  process); gaps 138-140; tester skill v4: the dev's failing test is a failed row, never edited (`dev/benchmark/seeded/results.md`).
- The `within <ms> over <n> [warm <k>] [p<q>]` clause proved live: the passing case and the failing case three times each (S55-T09).
- The first task template ran once as the author, one agent, four criteria, the package removed after (S55-T01 §3).
- Direct transport certified on 8.3.2 and 8.2.3 for five reads (`SysPackage`, `SysSchema`, `CompilationHistory`,
  `SysProcessLog`, the compilation log): 100 runs each, 10 paired runs identical to clio; `environment.transport` is a
  per-operation map; the five reads are certified for `direct` and set so in the example project file, the code default stays clio, `restart` stays on clio (10 paired runs, not 100); `COMPATIBILITY.md`
  gains the transport column (S57-T03).
- Benchmark: tasks 001-003 three runs each on the current kit, one Opus author per run (author v5, no dev/tester
  subagents), all nine a success report: 001 r1 x3 (median 6.75M tokens, 2.48 USD, 12 min), 002 r2 x3 (19.52M, 5.89 USD,
  18 min; every first round lost to the same Freedom UI "show"-rule detail), 003 r1 x3 (11.15M, 3.78 USD, 11 min); zero
  wrong-tool calls in all ten runs; `latest.json` (9 runs, success 1.0, median 117 tool calls); the `families-keys` row
  (001, r1, 60 tool calls against the T08 row's 68 subagent uses) (S55-T12, S54-T05, S54-T09; `dev/benchmark/results.md`).
- `COMPATIBILITY.md`: 8.3.2 now lists 001-003 as passed with the latest evidence 2026-12-08; the generator certification
  block under the matrix survives a regeneration (`compatibility.py` keeps certify.py's tail).

## 1.0.0 - 2026-12-07 (`e3f3430`, stories up to S62)

The kit as published on `main` before the closing round: the knowledge base and its MCP server, the test framework and
its MCP server, the toolkits (objects, pages, processes, data, rights, describe, push), the author/dev/tester loop and its
skills, the dev DSL rounds one and two, the merge campaign tools, the ledgers of three client workspaces. No `v1.0.0` tag
exists in git yet; `alpha-kit` is the only tag.
