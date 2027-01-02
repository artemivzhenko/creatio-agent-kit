# Changelog

The kit has no numbered releases before 1.0.0; `alpha-kit` (2026-11-21) is the first tag. Versions follow semver loosely:
a minor version is a round of stories, a patch is a fix. Each entry names the stories under `dev/tasks/done/`.

## Unreleased (S68 trust in the numbers, S69 the specification-first loop, S70 a clean clone, S71 the training ground)

- S78-T04: many files of many packages saved as one, in `crt-ep`, without a command yet. All of it is made and compared before the first file is touched, and asked for once more right before; only what is equal, or different by a decision, is published. Every step is a rename that replaces nothing, and an apply deletes nothing: what goes or is written over lies in `.creatio-merge-files` until the next apply begins. So
  one that is cut off is taken back by the platform itself: every file where and what it was, also what git never had. Until then `merge plan` of `crt-ep` stops, and so does the current tree, by its own mark `.creatio-merge-in-progress`. Git is required and only read: what is not committed in a package that is touched is a stop until the user says yes to just these files. Only on Windows. A file in `bin` beside a project that cannot be read is no output of a build, whatever another project in the same folder says; in `merge plan` as well.
  The comparison of S78-T03 now compares the descriptor of a package too, every field but its dependencies and its date, and follows it by its UId: one that lost its version was `equal`.
- S78-T03: what two workspaces have in common, in `crt-ep`, without a command yet. The state of an object is replayed from the lines of its copies, over any base and without reading one; seen from the whole and from every package, before and after. The answer has four words: equal, different by decision, different, not known. Every key is compared, also one nobody knows; what is
  left out is listed, with the reason. A script of the event process counts only in the copy it belongs to, and a first copy above an object that raises its events again is said. What cannot be replayed yet (pages, rules) is equal only as it is. What cannot be told without the base is `not known`, never `equal`. Files a build left beside its project are counted and not compared; `merge plan` takes a folder `bin`, `obj` or a file `.cache`, `.pdb`, `.user` for such only when a project lies beside it that does not name it, and moves it like any other file otherwise; a project that cannot be read says nothing of the kind.
- `merge` and `merge-package` of an object keep the scripts of its event process. A script or listener in a layer that was folded into another copy kept naming the event process that went, and the platform then writes no code for it: the package installed and the script never ran (MG-37). The comparison sees it now: `stopped: <Object> would change: - event process runs <name>`, also where the copy
  that stays has no event process of its own to take it. A merge made before this is not repaired: look in the merged object for an element below `EG1` whose `A3` is the `EG1.UId` of no copy of that object. New facts on merging objects: MG-34 to MG-37.
- S78-T02, second half: `merge plan <workspace>` in the command line of `crt-ep`, `merge("plan")` in its server. One page says what would happen when the packages are put together as `architecture.json` says (key `map`): what stops it, what the owner has to decide, how many items go where, what waits for a later version. `section` shows each of these
  in full, `of` what has to do with one package or schema; `lines` has what can be copied into the file. It writes nothing but the index. Without the file, or with a wrong one, it says what to write and every reason at once. A workspace that changes meanwhile gives no plan. What is so today and the map does not touch is no step and no stop: a map that keeps every package gives neither, and a reference between two packages that stay, without a dependency, is said once as missing already today.
- S78-T02, first half: the plan of a merge as a value in `crt-ep`, without a command yet. `architecture.json` may have a key `map` with lines for packages and items; every reader of today leaves it alone. From it and the index come all steps (moves, folds, an object parted into what the database holds and what the application makes of it, new and dropped dependencies, packages that go) and what stands
  against them: circles, references upward, an order that would change, two of one path, what cannot be read. The index says of objects and processes what decides where they belong, and is built once more (format 18).
- `arch-check`: a binding of `VwProcessLibInFolder`, `ProcessInModules`, `SysSchemaAdminUnitRight`, `SysProcessSchemaOperationRight` or `Desktop` belongs to level 4 with the process or page it registers, as those of a section do. It was asked to go to level 2, from where it points upward.
- S78-T01: the first piece of the merge in `crt-ep`, without a command yet. `domain/schema/layers.py` puts the layers of a schema in order: the own copy, then a package after what it reaches. Two that nothing orders stay a group without an order; no name and no depth decides. The index keeps of every schema what it replaces,
  also when the rest of it cannot be read, and gives all items, layers, edges and mentions in one question (`Facts.inventory`). It is built once more (format 17).
- S77-T04: `merge`, `merge-package` and `arch-split` stop where they lost something without a word. The result is made in a draft, the effective state of every touched schema is compared before and after, and only then it is written; otherwise `stopped: <Schema> would change: ...`. New stops: a section of code that could not be read whole, a file without a step,
  two bindings that install differently, a new cycle or a missing dependency, a method whose return value would change, a merge that was cut off (a marker file; go back in git). `upper` and `lower` on an element keep what only one layer sets. A handler with a quote in a regular expression is read; before, all handlers of such a page were lost. What the check does not see is in `describe/README.md`.
  The index of `crt-ep` is built once more (format 16).
- S77: `arch-check` and `arch-split` take the root of a workspace as well as its `packages` folder. Before, the root gave `nothing to split`, as if the workspace were in order.
- S72-T18: four answers of the index of `crt-ep` that were wrong or contradicted themselves. An item whose file changes, or comes while it is made, is "not read whole", and what is said of it is partial until the next call. A site is not compared while a schema folder says nobody (its descriptor is broken, empty, too deep or not there), and a schema that the
  workspace shows is no longer said to be "not in workspace" below. Asked of one package, a row of a site does not say so at all. The plain line of `package` says `not read whole` too. In Python, `index_workspace` takes `store_folder`, the folder of the store, in place of `db`, a file: a store of another format could be given by its name; a folder inside the workspace is refused.
- S72-T09: the store of the index of `crt-ep` has the number of its format in the name of its file, `crt-ep-15.sqlite`, and nowhere else: programs of two formats no longer share a file and rebuild it for each other. A new format is a workspace without a store, so every package is built, and
  what a pass brought (`index` with a site or an installation) has to be asked for once more. The older `crt-ep.sqlite` is not used any more and can be deleted, as the whole folder can. The number of the extractors and the copy in each package are gone. Packages that went are deleted with
  one statement a table. Who depends on an item is listed in one order, by item and then by edge, whatever the rows are in; so is what a site has beyond the workspace. JSON that nests too deep counts as a broken file, in settings and descriptors as well. `prefixes` in `project.json` that is
  no list of texts counts as not given and no longer stops `index`. The line on a package that cannot be looked at is shorter. Restart a server that ran before the update.
- S72-T17: a question of the index of `crt-ep` about one package looks at the whole workspace. Before, a change in another package was not seen while the package had none of its own, and nothing said so. Only the package that was asked for is made again and saved, and no other one is
  forgotten. `find` and `lookups` of one package say that users and bindings in other packages are not shown. Another package that cannot be looked at is named, in the answer of `index` as well, and stops nothing; `index` does not say `up to date` then, and what was made
  from its files meanwhile is made again when they are other ones once it opens. After a new format of the store it says which package was rebuilt. The path of a package can be typed as `.` or with `..`;
  one inside a package (`Schemas`, an item) is refused, and no store is made there. A site is not compared with a workspace that was not seen whole. The price: with nothing changed, one package now takes as long as the workspace, on a made-up one of 5,369 files 84 ms in place of 14.
- S72-T16: the index of `crt-ep` no longer answers wrongly, or with "nothing" as a fact, in nine cases. A caption, a name or a parent that is no text makes its item unreadable and stops no other; a `culture` of `project.json` that is none counts as not given. An
  item with a file that did not open, or whose references could not be taken, makes `find` and `lookups` partial, is named there as `not read whole`, is listed by `package` with `kind='error'`, and stands in the log. `lookups` shows the bindings of every package, does not say `none`
  while a binding cannot be read, and says `used by 3 in what could be read` while anything could not. A class in a block comment or in a string is none; `nameof(X)` and a name that the file gives an alias are uncertain; a UId is no part of a longer run of hex
  digits, and one in a comment of a C# file is uncertain. An error of the kit is said in its own words, without the name of a class. The store has format 14: every package is built once more. Restart a server that ran before the update.
- S72-T12B: the index of `crt-ep` finds the C# classes that a source code schema declares under other names than its own, in their exact spelling; whoever uses one refers to the schema. A declaration is read at the head of a line only, so a word of a comment
  (`// the class that ...`) is no class any more. `find` says `(not found)` behind the UId of a target that is gone. The store has format 13: every package is built once more.
- S72-T11: the answers of the index of `crt-ep` are held against a list of dependencies that was written from the files alone (`tests/index/expected`, `test_index_semantic.py`). Of 149 sure ones in two made-up workspaces 118 are found as sure and 10 as uncertain, 21 are
  missed, and nothing is invented. Each miss is named with its cause in `known_semantic.py`; most belong to the extractors that move in stage 2.
- S72-T12: the index of `crt-ep` says why a text refers to an item: `uid`, `metadata` (an edge of the item names it) and `type` (a C# type in the place of a type, in its exact spelling) are confirmed; `literal` and `text` are uncertain. `find` lists
  `used by` and, apart, `mentioned by, uncertain`, and the same for what the item refers to; with mentions alone it says `nothing confirmed`. `lookups` counts both. Nothing is dropped: read the source before you act on an uncertain one. On a real workspace a file with
  897 references has one user and 896 mentions of a word. The store has format 12: every package is built once more.
- S72-T01B: both doors of `crt-ep` offer the index: `index`, `find`, `find-text`, `lookups` and `package` on the command line, `index_workspace`, `find` and `describe` on the server. They still read through the old library and say so (`bridged`); it is
  loaded with the first of these calls and not before. A context that cannot work, as the knowledge base without its folder, no longer stops the other. A hint names a command or a tool of its own door and can be run as it stands in bash, PowerShell and `cmd`.
  "Nothing refers to it" and "no schema named" are not said while a file did not open or a package cannot be looked at. An object whose metadata is `null` or `[]` is an error. An answer of the server ends at 6,000 characters, with the rest in a file. The store
  has format 11: every package is built once more.
- S72-T05C: several processes that make the store of the `crt-ep` index at one moment wait for each other, and none answers with "database is locked" any more; an answer is of one state of the store, so an object is not listed without the
  binding another process has just dropped; a head that goes into the store of one call is that of its rows. The store stays as it is.
- S72-T05B: the index of `crt-ep` follows what stands around the items. A new version or another `DependsOn` in the descriptor of a package is in its head with the next call, without an item built again; another `culture` in `project.json`
  is followed at once, and only by the packages where it decides a tie; a package that went loses its rows with the next call for the whole workspace, one in a closed folder does not. A package whose descriptor is broken, or that is closed to us
  as a whole, is named and stays as it was last seen, and no longer ends a question about the others; `index` makes the others first and then says which file it is. The store has format 10: every package is built once more, what the passes brought stays. Restart a server that ran before the update.
- S72-T05 (step 2): an item of the index of `crt-ep` is made again when something it was made from is another now, and no longer when its text has the name of a changed object. So the rule of a page follows the page and its object, a child the
  look-up of its parent, a layer its base, a page its parent, a reader the base that was fetched into `.creatio-bases`, a binding the object that arrives; one line added to an object no longer reads everybody again who has its name. A package
  keeps the digest of the names its texts were matched with and of the look all of it is in line with, so it sees by itself that it is behind: after a refresh of one package alone, a save that was refused, a second process, a file that did
  not open. No package tells another one anything (`touched` is gone, and `types`). On purpose: `index` says what is not in line with the disk and why; a question names a package that cannot be looked at and does not blame the store, and says how many files could not be read, for references may be missing then; a
  descriptor that does not open no longer stops the refresh; a layer over an object whose file is broken is an error, as after a rebuild. On a made-up workspace of 384 items one changed object takes 331 ms in place of 1,396, nothing
  changed 85 in place of 111. A store that is locked or closed is not taken
  for an empty one. The store has format 9: every package is built once more, what the passes brought stays. Restart a server that ran before the update.
- S72-T05 (step 1): the index of `crt-ep` takes one look at everything below the folder of packages and `.creatio-bases`, and answers from it which files make which item. Beside every item it now keeps what the item was made from: files with
  size and time, what was not there, lists, look-ups with their copies, its folders of resources. Nothing is decided by it yet; `parity/shadow.py` counts the items that are behind right after a build, and the seconds of a second call.
  The readers behind the bridge look a schema up in the table the index read, and read no descriptor for it. On purpose: a schema whose descriptor says no `UId` or no `Name` is an error of its own item and no longer costs the others their edges;
  a page with two scripts reads the same in any order of the folder; an empty folder with the name of a translation is no error of its binding; a package whose path is typed in
  another case is the same package in the store and has the spelling of the disk. A full build of a made-up workspace of 384 items takes 11 % less time. The store has format 8: every package is built once more, what the passes brought stays. Restart a server
  that ran before the update.
- S72-T06: a plain C# file's entry in the index of `crt-ep` records the types it declares (`types`, sorted and folded). When a C# type arrives in an existing file, leaves it, or moves between files, `plan.complete` includes the moved types so kept items in the package and in the other packages (`touched`) are matched again; a file whose text changes without changing its declared types costs nothing more than before. A refresh snapshots all packages once and builds the name/type table once; `mentioned` looks up each distinct token of a text once; the spare-store fallback loads unchanged packages before closing the first reader (repairing `M13`). The store has format 7: every package is rebuilt once, what the passes brought stays.
- S72-T02 (step 2): the index of `crt-ep` compares names by one rule, `folded` in `domain/schema/names.py`: two names are one when their lower case is, in any script, also in SQL. A binding, a child or a script that spells an object
  otherwise is now one of its users, a name in Cyrillic can be asked for in any case, an item that spells one name in two ways counts once, and a schema of a site is not "only there" because of its spelling. `find_schema` says so when an
  object and a script are one name in two spellings. The store has format 6: every package is built once more, what the passes brought stays. Restart a server that ran before the update.
- S72-T02 (step 1): an object and an SQL script of one name are two items of the index of `crt-ep`, each with its own files, facts and edges, and `find_schema` answers with both; before, one item had the facts of the object and the files of
  the script. Who uses the name is found by name and shown for both, and the answer says so. A folder of resources has one owner, so a script `UsrOrder.Entity` beside an object `UsrOrder` no longer ends the refresh.
  The store has format 5: an older one gets its new tables at the next refresh, in one transaction, and keeps what the passes over a site and an installation brought. Restart a server that ran before the update.
- S72-T04 (run 2) takes the index of `crt-ep` apart into its layers: the packages on the disk, the store and the two passes are adapters behind ports, the plan of a refresh is a pure function of values, one refresh serves every
  caller, and the words stand apart. The tables and the answers stay equal to the current tree's; no exception of the architecture check is left. Nine known differences are gone with the direct refresh of one package. On purpose:
  a question makes a store with damaged pages anew; a `project.json` in cp1251 is read, and a broken one given by name says its path; the prefixes of a flat folder of packages come from the `project.json` inside it; a package
  whose `DependsOn` has an entry without a name no longer ends the refresh; a binding with two broken files always names the same one; a replacing layer that does not say the UId of its base counts as itself; after a new platform version no package
  is built twice; an error of the index itself says `raised at build.py`.
- S72-T03 (run 2) lets the judge of the index make up its own changes: 20 generated sequences of 12 steps beside the 35 named ones, each new difference cut down to the shortest sequence that shows it.
  It also stops a refresh in the middle, locks the store, and lets others read and write meanwhile. A changed source of the index without a new `INDEX_FORMAT` or a confirmed digest fails. The product is not changed.
- S72-T03 (run 1) gives the index of `crt-ep` a judge: 35 named changes, each tried in one process and in a new one for every step, and after every step the refreshed store is compared with one built from nothing. What differs today stands with its cause and the card that repairs it in `crt-ep/tests/index/known.py`; a new difference fails, and so does one that is gone.
- Checkpoint B of `crt-ep`: an item is no longer called complete when the scan of the workspace stopped or a look-up went to another workspace; the architecture check refuses an owner of state that does not exist; parity compares the answers of the index after every change.
- S73-T07 makes SQL script lookup return all logical UIds in `crt-ep`, refuses saves and previews after an interrupted write, and skips server checks without MCP 2.0 or newer.
- S72-T04 copies the workspace index into `crt-ep` (run 1): the store, the scan, the site and installation passes and the answers of `find_schema`, `find_text`, `lookups` and `index_workspace`, equal to the
  current tree's table by table after every kind of change. It keeps a store of its own, `.creatio-index/crt-ep.sqlite`. Schemas are still read by the current tree, through one file that reports what every item
  was read from. On purpose: an edit inside a descriptor is seen in the same process, a file in UTF-16 is an error of its item, and a file mended to UTF-8 loses its `(cp1251)`. `parity/shadow.py` compares both indexes over real workspaces. Nothing uses it yet.
- S76-T03 keeps the search area and page size in next-page hints on the crt-ep command line and server.
- S76-T02 gives `crt-ep` its two doors to the recipes, the code style and the platform facts: `python -m crt_ep.interfaces.cli knowledge ...` and the server `python -m crt_ep.interfaces.mcp`
  (optional dependency `mcp`), both built from one table. The server has the tools `recipe` and `code_style` of creatio-kb; a test runs it and shows that it loads, opens and starts nothing of the current tree.
  It is not connected anywhere yet.
- S76-T01 ports recipe search, guides and platform facts to crt-ep for both tool lists. Guide paths outside the knowledge folder are now refused.

- Added shared graph operations and package dependency resolution by UId in `crt-ep` (S73-T01). Each cyclic component yields one closed path with the original dependency entries.
- Fixed: a new caption for a schema whose old caption holds a quote or a backslash wrote a broken `descriptor.json`. The whole old caption is
  replaced now.
- S73-T05 adds a shared schema repository, SQL script changes with dry runs and a save guard against changing a descriptor UId.
- S73-T06 closes the holes checkpoint A found in the check of `crt_ep`: file readers see their own kind only, one context of use cases does not import another, `interfaces/text` is pure, and an import
  under another name or of a computed name is an error. A caption for a schema without a culture is refused instead of lost.
- S73-T03 copies the schema diff, expressions, filters and package file readers into `crt_ep` with parity checks.
- S73-T04 separates the model of a schema from its files in `crt_ep`: plain data and functions in `domain`, one `save` in `infrastructure/files` that
  writes only what differs, keeps the spelling of the source and refuses to lose anything. The SQL script is the first kind by this pattern;
  `crt-ep/docs/how-to-move-a-kind.md` has the steps for the next ones. The check forbids the clock and new identifiers in the pure layers.

### The platform's folder (S75)

- `crt-ep/`: the package `crt_ep` with its first folders, still empty; the architecture check (`python -m crt_ep.gates.kit_architecture`:
  layers, cycles between modules and between folders with imports inside functions counted, private names, module state, `sys.path`);
  the parity runner (`parity/run.py`); `crt-ep/tests.py` runs them all and is one line of the root `tests.py`. Nothing changes for users.
- The structure of `crt_ep` is DDD (S75-T02): `shared`, `domain`, `application`, `infrastructure`, `interfaces`; the check keeps every adapter and every kind apart and the first three layers pure.

### Partial answers (S72)

- Searches, page audits, dependency reports and merge plans now name unreadable items and qualify missing results.
  Readable matches remain visible. Complete answers keep their previous text.
  A merge plan asked for a schema with an unreadable layer stops and names the layer. The index format is 9: every workspace is
  indexed once again on the first call.

### Two index defects fixed before the port

- A column renamed or removed in a base object now re-reads the queries that name only a child object, at any depth; before, such a
  broken query still looked valid. A change found while one package is described alone also reaches the other packages now: the
  changed names stay in the package's head until every package was told. `export` refreshes the whole workspace the same way.
  The index format is 8: every workspace is rebuilt once, which also clears entries left stale by the old rule.
- The in-process schema cache is keyed by the packages folder and its times, not by the times alone: a copy of a workspace in one
  process (`spec validate` makes two) no longer answers from the folder it was copied from.

### The training ground (S71)

- `no-code/tools/measure/observed_coverage.py` (S71-T03): how much of a module of an existing packages folder the kit's generators regenerate byte for byte from what its readers read (`--module <objects>`; rows per kind: match / differs / no generator; the top differing files; the share of files matched). The first stage-2 baseline on the synthetic legacy project: 37 % and 58 % for two modules, all of it C# and SQL bodies.

### A clean clone (S70)
- `.gitattributes` (`text=auto`, CRLF only for the Classic UI fixtures compared byte for byte, binaries marked) and the
  toolkit tests freed of their CRLF assumptions: the suites are green on an LF clone (S70-T01).
- `certify.py` moved from the kitchen into `no-code/tools/certify/`; the byte comparison of two package folders is
  `creatio_schemas/compare.py`, shared with the round-trip script; nothing shipped imports from `dev/` (S70-T02).
- Environment-dependent tests skip and say why: `creatio_schemas/testing.py` `needs("git" | "node" | ...)` prints
  `skipped <test>: needs <tool>`; the six suites that need Git or Node.js carry the guard, and the README lists them
  (S70-T03).
- CI for the kit itself: `.github/workflows/ci.yml` (Ubuntu and Windows, Python 3.12, .NET 8, the hash-pinned lock) runs
  the one root runner `python tests.py`, which a human runs the same way; `ci-cd/README.md` points at it as the live example
  (S70-T04).
- The knowledge base MCP server split by families: `server.py` 2375 -> 602 lines (the registrations), the tool bodies in
  `mcp-server/kb_tools/<family>.py`; the published tool list is byte-identical in every mode and profile (S70-T05).
- One rights rule in the standards skill (v5), its source document and the two SQL recipes: object and record rights never
  by SQL; column rights and default record rules are the one exception, as the per-object package scripts, idempotent, run
  by the deploy step (S70-T06). The loop skill (v5) names the `spec` MCP family.
- `config/` (tracked): the three Claude Code hooks with their tests (from the gitignored `.helpers/hooks/`), the executor
  rulebook `config/agents/EXECUTOR.md`, the agent briefs and headless runners (from the kitchen), the hooks settings example
  and `switch_tools.py`. The kitchen `dev/` stays out of the repository whole; `tests.py` and the CI run the hooks' tests
  and the hooks over the tree (the names hook is a skip without the private list).
- After the second CI run: the package index walks its folders sorted by name (ext4 lists in hash order, NTFS by name,
  and the first schema of a name wins in `find`); three tests no longer depend on listing order or a Windows path form;
  `dotnet test` names its failed tests in the runner's output.
- After the first CI run: `tests.py` hands the suites the temp folder in its long form (a hosted Windows runner's TEMP is an
  8.3 short name and the tests compare resolved paths), names the hook skip by its command, and prints the failed .NET test
  names; three tests no longer assume Windows (the `py -3` fallback, the .NET Framework reference assemblies, clio's settings
  file).
- `Schema.save` stamps the descriptor's `ModifiedOnUtc` only when a file differs from disk: a command that changes
  nothing (`pages.py call-module` run twice) leaves the schema byte-identical; found by the first full run of `tests.py`
  as a one-in-five failure of the call-module idempotency test (S70, closing).

### Measurement and provenance
- The one-agent default is being re-measured with a seeded suite (S68-T01); the test runner writes a provenance block (site
  build, package hashes, runner version) that `evidence.py` reads (S68-T03).
- Generator certification: every record is written by `roundtrip.py` at run time with the source hash of that moment; an
  imported record reads `imported (not certified)`; the complex shapes (shared-cell page, script-task process, replacing-rule
  patch) are back in the round trip (S68-T02, S68-T02-F1).
- `run_process` answers `confirmed`, `reconciled` or `unknown` and filters the run by its owner (S68-T04); the graph score
  reports `recall` beside `recall+cand` (S68-T05); the KB score is the retrieval score (S68-T06); the answer score (forty
  questions, a judge) is measured beside it (S68-T07); the facts tool prints a fact's detail, not its title alone.

### Push and verification
- The `compile-package` step first trusts `push-pkg`'s own `CompilationHistory` row (`built by push-pkg`), then `BuildPackage`
  with one retry decided by the history; `push-pkg` refused by a busy compiler waits for it and installs once more (S69-T09,
  S68-T02-F1). Facts P-3.25, P-3.26, P-3.27.
- `verify_pushed` says `compiled: <when> ok | errors | never` and `live: <Type> yes | no | unverified` per source type, and
  `same (not live)` when the files match but the code is not compiled (S69-T09).

### The specification-first loop (S69)
- `application.toon`: one manifest for a new project (packages per level, the application, the spec rows, the contracts);
  `spec.py validate` runs every row in a scratch copy and reports the layer, lock, coverage and ownership findings before
  any file is written; `scaffold` writes the five layers, the workspace (`clio create-workspace --empty`) and the
  application descriptor; `apply` is a diff (a `spec-applied.json` ledger), never a repeat (S69-T03, T08).
- `push.py project <project.json>` pushes every package of a workspace, lowest dependency first, in one call (S69-T03).
- A `Files/cs` event listener in a schema-less package is registered by the package build, not by push-pkg's dll
  reload: `push.py` builds such a package (`needed: Files/cs holds an event listener`), `verify_pushed` prints
  `live: <Listener> built <when>`; facts P-2.35, P-2.36 (S69-T11).
- Contracts for hard code (`service`, `listener`, `js-module`, `sql-script`) validated by `spec validate` and checked
  live by `verify_pushed` (`contract <Name>: same | missing ...`) (S69-T04, T05).
- `pages.py call-module`: the domain JS module `Usr<Domain>Utils`, its method stub and the page's one-line handler;
  the standards skill names the rule (S69-T05).
- `uitests cases-from-package --spec <task>` drafts a UI case per acceptance row before the install, `--bind <pages>`
  checks it against the analysed page (S69-T06).
- Measured: the loop cut the site interactions of one task from 13 reads / 6 writes / 8 test runs to 4 / 2 / 3
  (`dev/measure/site_calls.py`, S69-T01, T02).

### The test framework
- The configuration is per project (`<workspace>/tests/.config/`); `project.py sync` never writes the repository's
  `Configuration/creatio.env.config.json`; a `run` without a package or a project refuses; `analyse` keeps a page file over
  one with zero controls (S69-T10).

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
