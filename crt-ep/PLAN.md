# crt-ep: plan of stage 1

`crt-ep` is the engineering platform for Creatio that replaces the library under this kit. It grows here, beside the current tree,
and takes the code over block by block. The Python package is `crt_ep`.

Status, 2026-12-31: steps 0 to 5 are done and checkpoint D is passed. The index stands in its layers and at both doors; a refresh equals a rebuild but for two named causes, and what it finds is held against a list written by hand. The server is connected nowhere. Step 6 is open; the owner made it shorter at checkpoint D.

## What stage 1 delivers

A foundation other blocks can stand on: **the folder with an enforced structure, the ground of the domain model, and a workspace index that is
provably correct after every change.**

At the end of the stage:

1. `shared`, the ground of `domain` and the index exist, installed with `pip install -e`, with no import that points upward.
2. After every step of any supported sequence of changes the incremental index equals a full rebuild.
3. The dependencies the index finds on the test workspace equal a list written by hand, not by the code under test.
4. The answers are the same as the current tree's, except where a named defect was fixed.

What stage 1 does **not** deliver: nothing changes for users of the kit. The MCP servers and the command line tools stay on the
current tree until the new server is solid and the owner connects it.

## Why these three blocks first

Everything else reads through them. Generators, merge, push and the checks all ask the index what exists and what depends on what. If the
index is wrong, each of them is wrong in its own way. Today, in 300 random changes, the index missed 46 items that had to be read again (49 before the fixes of 2026-12-25),
and 19 of 20 change sequences ended up different from a rebuild at some step. A model that records what each result was computed
from missed none.

## The structure: DDD

The model of a Creatio application stands in the middle and knows nothing of files, sites or commands. Everything else depends on it.

```
crt-ep/
  crt_ep/
    shared/           graphs, text, TOON, errors: no Creatio word, no file
    domain/           the model of an application
      package/          a package, its dependencies, its identity
      schema/           what every schema has: identity, layers, captions, the metadata diff, the platform's constants
      expressions/      conditions, filters, meta paths
      csharp/           C# text in, its types and members out; no kind, several contain C#
      object/ process/ page/ rules/ data/ ...     one folder per kind (stage 2)
    application/      use cases, one folder per context
      ports/            what the use cases need from outside
      index/            symbols, build, plan, coordinator, passes, queries
      knowledge/        recipes, code style, facts
      describe/ generate/ merge/ delivery/ ...    (later stages)
    infrastructure/   the ports made real
      files/            Creatio's files: bytes, encoding, folders, the one scan of the packages; what all kinds share lies directly here,
                        and one folder per kind, the SQL script first, the others in stage 2
      index/            the SQLite store
      site/             a site, clio, a local installation
      legacy/           the bridge, until stage 2
    interfaces/       how it is called
      actions.py        the one table of what both doors offer, and the parts put together
      index.py          the index put together; both doors offer it as a context of its own, bridged: it is loaded with its first call
      cli/  mcp/        two equal doors to the same use cases
      text/             results as text, one renderer for both
    gates/            the check of this structure
  tests/
  parity/             the current tree and crt_ep on the same input
```

Folders appear with their first module, not before.

| Layer | Holds | May import |
|---|---|---|
| `shared` | algorithms and primitives | nothing of the platform |
| `domain` | structure, properties **and rules** of packages and schemas | `shared` |
| `application` | use cases and their ports; a port knows no use case, one context knows no other | `domain`, `shared`, the ports and what lies directly in `application` |
| `infrastructure` | files, store, site; implements the ports | `domain`, `shared`, `application.ports`; `files` only the common ground of `domain`, and the folder of a kind its own kind as well |
| `interfaces` | arguments in, text out; puts the parts together at the start | all of them; `interfaces/text` only `application`, `domain`, `shared` |
| `gates` | - | the standard library |

**`shared`, `domain`, `application` and `interfaces/text` are pure.** They never touch a file, a database, a process or the network. A use case that opened SQLite itself would walk past its own port. The check enforces it with a list of the
standard modules that only compute; everything else, and builtins such as `open`, `print` and `eval`, is an error there.

### Rules of the model

1. **A rule lives beside the structure it protects.** "A replacing layer points at its base", "a package graph has no cycle", "an existing identity is never replaced" are in `domain`, once. A use case asks; it does not know the rule again.
2. **What is not understood is kept.** The model carries unknown parts of a file and gives them back. A schema that is read and written without a change is equal byte for byte.
3. **A kind is one folder in `domain` and one in `infrastructure/files`.** One kind does not import another; what they share is in `domain/schema`. So several kinds can be moved at the same time, by different people.
4. **The command line and the server are equal.** Both call the same use case; neither imports the other. What both need lies directly in `interfaces` or in `interfaces/text`.
5. **The index is not the model.** It is a read copy built from it, and it can be deleted at any time.
6. **Words** come from the dictionary of the architecture plan. One thing, one name, in the code and in the documents.

Inside `infrastructure` one adapter does not import another: `files`, `index` and `site` meet only in a use case. For the first copies there are named exceptions; each has the step that removes it.

## Rules of the move

1. **Copy, prove, then change.** Every module first arrives as it is, with its tests, and gives the same results as the original. Only then
   is it refactored. Never both in one commit. A module that mixes the model with files **lands in `infrastructure`**; its model is then taken out
   into `domain`. So the domain never holds mixed code, not even for a day.
2. **The current tree is frozen.** Only a defect that blocks live work is fixed there, and the same fix lands here.
3. **The dependency rule is a test from the first file.** It has no list of tolerated old violations. The temporary ones are named, each with the card that removes it.
4. **Correct before fast.** No optimisation may change the meaning, the completeness or the trustworthiness of an answer. An
   uncertain dependency is shown as uncertain, never dropped.
5. **No features.** A new capability waits until the new server is connected.
6. **No new dependencies.** Standard library, plain functions, dataclasses and small protocols. No container, no plugin loader.

## The one temporary bridge

The index cannot be separated completely in this stage. To describe a schema it calls the readers of objects, pages, rules and processes, and
those move in stage 2. They look a schema up in the table the index made of the descriptors it read; the scan and the cache of the current tree are not used.

So `application/ports` names what the index needs (`kinds`, and `build_item`, which gives an entry and its inputs), and one file, `infrastructure/legacy/kinds.py`, implements it
with the current tree. Four conditions keep the bridge honest:

- it is the only file in `crt_ep` that may import the current tree, which it finds by its place beside `crt-ep`, and the architecture check enforces that;
- it is given the schemas of the workspace and looks for none on the disk, so both sides see the same files at one moment;
- **it returns the inputs of every result, not only the result** (below);
- stage 2 takes one kind after the other out of this file. The choice of the kind and the look-ups move into the building of an entry (`application/index`); nothing else in the index changes.

### The contract of the bridge: every input is reported

Step 5 is correct only if the record of inputs is complete, and the old readers open files on their own. Measured on the largest local
workspace (965 items): 1,008 reads of files that belong to another item, and **490 of them, in 145 items, are invisible** when the readers
share a cache, because the file was opened for an earlier item. So the bridge is designed for this in step 2:

1. An item comes back as `(entry, inputs)`. Inputs are files read, files looked for and **absent**, folders listed, look-ups with their result
   **or their miss**. A fetched parent is a path like any other. A file is read whole when it is opened, so a failure is always one of the opening; two answers about one path are none.
2. No cache of results is shared between items. The price is real: on the two largest real workspaces (2026-12-27) a full build took 19 to 24 % longer than the current tree, most of it by this rule. Since step 5 (2026-12-30, two other real workspaces) it takes 28 % less to 3 % less, and a refresh after one change a third to a quarter of the time, because only the items that change are built. A shared cache may
   return later only if it hands over the inputs together with the value.
3. An independent test: every item is built with all caches dropped, and everything it opened must be in its record.
4. What cannot be recorded is said: such an item is marked and computed again at every change of the workspace.

## The checkpoints

Five points where the work can stop and still be worth something. Each has one command that anyone can run and one page of evidence.

| Checkpoint | After | It proves alone | Evidence |
|---|---|---|---|
| A. The ground | steps 0 and 1 | the rules are enforced, the ground equals the original, the pattern model / files stands on one example | the check, the parity |
| B. The equal index | step 2 | a second index gives the same answers and reports its inputs | answer parity, the completeness test, **the first shadow run** |
| C. The judge | steps 3 and 4 | every wrong answer of today is known by name; the index in its layers, same answers | the list of known differences, the second shadow run |
| D. The correct index | step 5 | no unexplained difference after any change | the list holds only named causes, the hand-written list, the third shadow run |
| E. The stage | step 6 | the cost is known and accepted | the exit of the stage |

At each checkpoint the owner reads the page and decides: go on, change, or stop.

## How the work is reviewed

Slower and sure is the choice. One step is open at a time, and nobody accepts their own work.

1. **The machine.** The architecture check without an error, both test runs, parity. Red means there is nothing to review yet.
2. **An independent reviewer**, a different model from the author's, with `config/agents/REVIEW.md`: layers, cycles, correctness, whether the tests notice broken code, clarity, scope.
3. **The architect** reads the whole change and both reports, and decides.
4. **The owner** commits. The next card that touches the same folder starts from that commit.

A card comes back at most twice. After that the card is wrong, not the author, and it is written again.

At each checkpoint the whole of `crt-ep` is reviewed as one thing, in a new session, by a model that wrote little or nothing of what changed since
the last one: does the picture still match this plan, what grew, what is not
needed. The check compares, but only people see a wrong boundary that breaks no rule.

## The steps

Each step ends with a commit that is complete on its own. A step starts only when the exit of the step before it is met.

### Step 0. The folder

- `pyproject.toml`, the package, the test runner, connected to the root `tests.py` and to CI on Windows and Linux.
- The architecture check. **Errors**, which fail: an edge against the layer table, an import cycle between modules **or
  between folders** (an import inside a function counts), an import of the current tree outside the
  bridge, a `sys.path` edit, an import of a computed name, a private import across packages, mutable module state without an owner. **Warnings**, which are printed and
  counted: a function over 150 lines or 8 parameters, high branching. A number is a reason to look, not a reason to cut a function in two.
- The parity runner: one input, both trees, a byte comparison.

**Exit:** a planted violation of each error fails the check, and one of each warning is printed. A planted difference fails the parity runner. The old suites are still green.

### Step 1. The ground of the model

About 2,100 lines, nearly independent already. One module is split when it is cleaned, because it mixes levels: the file helpers also hold
Creatio's data types and identifiers, and those go to `domain/schema`. Three imports point upward, and they are the design work of this step:

| Import today | In `crt_ep` |
|---|---|
| the diff module takes its parser from the workspace module | the parser moves into the diff module |
| the schema base opens a workspace by itself | the workspace is handed in by the caller |
| filters take an error from the describe layer | the error is about the model ("no such column") and moves to `domain/schema` |

- Pure already, straight to their place: the text helpers to `shared`; the metadata diff, expressions and filters to `domain`.
- Mixed with files, to `infrastructure/files` first: the file helpers, resources, the schema base, SQL scripts, TOON, the C# outline.
- **Then the pattern of the whole platform is made on one example**, the schema base: the model (`domain/schema`) and what reads and writes it (`infrastructure/files`). Every kind of stage 2 follows it, so it is reviewed as a design and not only as code.
- **A use case opens and saves through one port** (`application/ports/schemas.py`: `Repository`, `Opened`) and ends in `application/saving.py`: check, then preview or save. The SQL script has the first one.
- Copy with parity: read and write back every file of the test packages, unchanged; the same TOON, filter and expression results.
- One place each for: the name rule, the default platform version, the platform's constant identifiers, the `project.json` reader. The version and the identifiers
  arrive in `domain/schema/constants.py` with their first user, the object.
- Reading a file reports its encoding in the result; the global list of old encodings goes.
- `graphs`: a small module that knows nothing about Creatio (reachability, order, components, a cycle's path). A package reader keyed
  by UId feeds it. Its callers in push, merge and CI switch when their blocks move.

**Exit:** parity on every test package; the check at zero; no import upward.

### Step 2. The index, copied

- Index, store, workspace scan and the two site passes arrive as they are, behind the bridge. The two defects fixed on 2026-12-25 (inherited
  columns, the cache of a copied workspace) come along with their tests.
- The answers of the current tree on the fixtures and on the synthetic legacy project are saved as the reference.
- The bridge returns the inputs from the first day, although nothing uses them before step 5. Its completeness test is part of this step.
- The new index writes a store file of its own, and each format of it one more, with the number in its name. Two programs that write one file with two formats would rebuild it for each other for ever. The file of an older format stays until somebody deletes it.
- The baseline of the measurements is taken here, on a committed revision and on mains power.

- **The first shadow run**: both indexes read the real local workspaces, read-only. At this point every difference is a defect of the copy.

**Exit:** every answer byte-equal to the reference; the completeness test green; the shadow run without a difference.

### Step 3. The proof

Written **before** the index is taken apart, because it judges everything after.

- *Incremental equals rebuild:* named scenarios and generated sequences, compared after every step. A failing sequence is shortened to its
  smallest form.
- *Detecting* a change and *propagating* it are tested apart, so a failure names its half.
- Today's differences are listed as known. A new one fails the suite; the list may only shrink.

**Exit:** every known difference is on the list; the run takes under four minutes and gives the same result twice. (Planned were 60 seconds; the judge grew to generated sequences and stops, and takes three.)

### Step 4. The index in six parts

- The copy landed in `infrastructure/index` whole. Now it goes to its layers: the `store` and the SQL queries stay; the `scan` goes to `infrastructure/files`, which alone knows how a package lies on the disk; `symbols`, `build`, the `plan` of a refresh, the `coordinator`, the two `passes` and the `queries` become use cases in `application/index`; the text answers go to `interfaces/text`; the rules of identity to `domain/schema`.
- Nothing is improved here: the same answers, the same list of known differences. One that belongs to a way in that no longer exists leaves the list by name.

**Exit:** the answers still byte-equal, the list unchanged, the check at zero, the named exceptions for the first copies gone.

### Step 5. Correctness

In this order:

1. Every cache gets one owner and one written rule. The rules of identity live in one place, as **five separate operations**:

   | Operation | Compares |
   |---|---|
   | physical identity | one artifact: package and schema folder |
   | logical identity | the schema an artifact belongs to: the UId of the base for a replacing layer, the own UId otherwise |
   | resolution | UId or name plus context, to one logical schema, to `ambiguous` or to a miss |
   | search equality | what a person types: no case, several hits allowed |
   | semantic equality | the facts a given consumer reads |

   One place, not one comparison. Case is one rule inside resolution and search, not an identity.
2. The table of names, schemas and C# types, is read from the disk at every refresh that has work. The head of each package keeps the digest of the table its texts were matched with: with another one they are matched again, so a type that
   arrives in an existing file or moves to another one is seen. No package tells another one anything.
3. Each entry records what it was computed from: files, what was not there, lists, look-ups with their results **and their misses**. It is computed again when any of these changed. An entry is made from the disk and never from another entry, so
   one round is all. The culture is that of the whole package and is in its head. The head also keeps the digest of the look at the disk that all its items are in line with; what a head promises stands above `Head` in `application/ports/store.py`.
   A package that is no longer there loses its rows in a call for the workspace, never in one for a package, and only "not found" says that it is not there. Three limits. A package that comes back, and is saved by another process, between
   the last look of such a call and its delete loses its rows, and the next call builds it again. Two processes over one store have to have the same access to the disk, or each makes anew what the other made from what it alone can see. What an item
   is made from is known by the size and time of its files, held against the look once more after the reading. A file that is swapped after the look and is back with its old size and time when it is asked again is not noticed, whether its package is open or closed.
4. An answer that skipped something unreadable says so. This one is also fixed in the current tree. An answer built from other answers inherits
   their gaps, but only those that could change **this** answer: an unreadable page does not make "which processes write this column" partial, an
   unreadable process does. What could not even be recognised counts for every question. An item that is read but for one of its files (`unread`) or its edges
   (`deps_error`) is shown, is called "not read whole", and makes every answer about use partial. An answer about one package has the rows of that package only: `find` and `lookups` say so when others lie beside it, and never "nothing in the workspace".
5. Every reference carries its reason, and an unconfirmed one is shown as uncertain. `uid`, `metadata` (an edge of the item names it; as good as the extractor of its kind) and `type` are confirmed, `literal` and `text`
   are not. The words are in `domain/schema/references.py`, the rule for a type in `domain/csharp/type_places.py`: without a compiler, so a member that has the exact name of a type can be taken for it.
6. The hand-written list of expected dependencies (`tests/index/expected`) is checked after a rebuild. A refresh equals a rebuild by the proof of step 3, so the generated sequences need no list. A row is a pair of items; the columns are not judged.

**Exit:** the list of known differences (`tests/index/known.py`) holds two causes: an edit that keeps size and time, and the last package of a folder that goes, which stays. No unexplained difference from the hand-written list.

### Step 6. Detection and cost

Decided by the owner on 2026-12-31, at checkpoint D. In this order:

1. The answers that checkpoint D found wrong or silent. A question about one package looks at the whole workspace.
2. The store: one statement for all the packages that go, one order of the answers (done, S72-T09). An index by package over the edges won some milliseconds of 16 s on the largest local workspace, and is left out.
3. **Versions.** One number for the layout of the store and the meaning of the extractors, in the name of the store file and nowhere else (done, S72-T09): with another one the store is made anew, about nine seconds once after an update of the kit. The registry of kinds, the platform,
   the culture and the table of names are inputs and stand in the head of a package. A test fails when the source of the extractors changed and nobody looked at the number.
4. A workspace of 25,000 files is measured, and the point where a full rebuild is cheaper. No threshold enters the code before that.

**Not in this stage:** the comparison by content. The index looks at size and time and cannot see an edit that keeps both, and after a pull it builds a package anew. The strict mode comes with the first tool that writes into a project, which needs it.

**Exit:** a package asked for alone is held against the whole workspace, as every call is (done, S72-T17). Each optimisation has a number before and after, and the proof of step 3 is
green. An optimisation without a clear gain is dropped.

## Exit of the stage

1. The proof and the hand-written list are green on Windows and Linux.
2. The architecture check is at zero, with the bridge as its only exception.
3. **The last shadow run**, after those of steps 2, 4 and 5 and after every large change: every difference is explained by a named fix.
4. A refresh is not slower than the baseline of step 2, or the owner has accepted the number. Known so far for 965 items: nothing changed
   175 ms; one item 837 ms before the two fixes of 2026-12-25 and 866 ms after; a full build 9.0 s and 9.9 s. After step 5 (2026-12-30), two real workspaces, current tree / `crt_ep`: one object changed 3.87 and 3.98 s / 1.25 and 1.03 s;
   nothing changed 0.23 and 0.24 s / 0.20 and 0.22 s; a full build 9.1 and 8.6 s / 8.9 and 6.2 s.
5. A refresh that was killed in the middle, a failed write, two refreshes at once and a file edited during the analysis all end in a correct index
   after the next refresh. No reader sees new facts with old inputs without being told: an item whose file changed while it was made is not whole, and the answer says so. A search for a text does not yet: it reads the files itself (the card on the general reads). A refused operation leaves the source files unchanged.
6. An answer that could not read everything says it is partial, and never states "nobody uses it" as a fact.
7. A short review: what the bridge really needed, and what that changes in stage 2.

## What could break the plan

| Risk | Answer |
|---|---|
| The copy is not a copy: another import order, another answer | byte parity before any change |
| The bridge spreads and stage 2 becomes harder | one file, enforced; its list of names is reviewed at the exit |
| The proof shows more defects than step 5 covers | step 5 fixes the listed ones; a new class goes to the owner first |
| The two trees drift apart | the freeze; a fix goes into both the same day |
| The work is not visible to users for a long time | the shadow runs and the new server's own tests give evidence early; blocking defects are still fixed in the current tree |

## Three kinds of "the same"

| Check | Proves | Used |
|---|---|---|
| bytes equal | nothing changed for a reader of the output | copying (steps 1, 2, 4), for deterministic answers |
| facts equal | the same knowledge, in another order or with other generated identifiers | incremental against rebuild; later the generators, where 16 of 26 files already differ in bytes and not in meaning |
| equal to a hand-written list | the knowledge is right | step 5; the only one of the three that finds an error both sides share |

## The new server beside the old one

`crt-ep-mcp` is a server of its own, not a new version of the old one. It grows with the platform; the old server stays as it is, works for everybody, and gets only fixes of blocking defects.

| Part of `crt-ep-mcp` | Where it comes from |
|---|---|
| recipes, code style, platform facts | the texts stay in `creatio-knowledge-base/`, both servers read them; the code that searches them is `application/knowledge` |
| tools for projects: describe, find, dependencies, generate, merge, push | only `crt_ep` |
| what is not ported yet | absent. No tool of the new server calls the old library |

- **The guarantee is the process.** The server starts without the current tree on its path, so an old module cannot be imported by accident. A test calls every tool and looks at the loaded modules.
- **One honest exception.** Until stage 2 the index reads schemas through the bridge. A tool that does is marked `bridged` in the server's overview, and the test allows it by name. The list is empty at the end of stage 2.
- **Nobody connects it until the owner says it is solid.** Until then it runs in tests and in shadow runs beside the old one. So there are never two servers with the same tools in front of an agent.
- **Solid** means: every tool a project needs is there; its answers equal the old server's, or the difference is a named fix; no tool is `bridged`; one real task is done from start to end on a test site; the owner has read the report.
- Tools that only read come first. Tools that write come with a whole kind of schema, never half of one. One exception, by the owner (2027-01-01): the merge may fold objects, pages and rules before the other commands of their kind are here. It keeps lines and makes none, and a check of its own compares before and after.

Then the owner connects the new server and disconnects the old one. That is the switch, and going back is the same step in the other direction.

## Room for what comes later

Nothing of it is built now, but no contract may block it. A node is an opaque identity, not a schema name: a column, a method or an event
can be one later. An edge carries its kind and its data, and two edges between the same nodes are allowed. A reader asks for edges by kind.
A test in the graph module uses nodes that are not schemas.

## Git

Decided by the owner on 2026-12-28. It holds from the first tool that writes into a project; stage 1 connects none.

| What the tool does | Git |
|---|---|
| reads, searches, answers, refreshes the index | not needed; the answers are the same without it |
| writes into a project | **required**. Without a repository the tool refuses, writes nothing and says what to do |
| writes into a file that has changes nobody committed | it stops, names the files and goes on only after the user has said yes |

- **What it is for:** the way back after a bad or a cut-off save, the exact list of what changed, and other people's work kept safe. The platform has no undo of its own, but for one: a merge that was cut off in the middle it takes back itself, and a finished one git does.
- **The platform only reads git.** It never commits, stages, stashes, switches a branch or resets. The user does.
- **The index does not ask git what changed.** Git compares with a commit, the index with what it read last: a file edited twice without a commit looks the same to git both times. Git also does not know what depends on a file.
  Comparing the content costs as much: 0.6 s for the 7,098 files of the largest local project, `git status` 0.8 s, reading everything again 10.5 s (2026-12-28, the files already in the memory of the system).

## After stage 1

New capabilities wait outside this stage, in an order that builds nothing twice:

- **Typed impact on the facts the index already has** can come right after stage 1: it only reads edges.
- **Behavioural edges and rings come after the readers of objects, processes and C# have moved** (stage 2), because they change those readers.

Stage 2 moves the kinds of schemas and removes the bridge: first **one** kind, the object, from the file to the command, to prove the pattern; then the others side by side. Then come site access, delivery, merge, specification and the checks. Each adds its tools to the new server, until it is solid.
