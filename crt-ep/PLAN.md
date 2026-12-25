# crt-ep: plan of stage 1

`crt-ep` is the engineering platform for Creatio that replaces the library under this kit. It grows here, beside the current tree,
and takes the code over block by block. The Python package is `crt_ep`.

Status: plan, 2026-12-25. No code yet.

## What stage 1 delivers

A foundation other blocks can stand on: **the folder with an enforced dependency rule, the kernel, and a workspace index that is
provably correct after every change.**

At the end of the stage:

1. `crt_ep.kernel` and `crt_ep.index` exist, installed with `pip install -e`, with no import that points upward.
2. After every step of any supported sequence of changes the incremental index equals a full rebuild.
3. The dependencies the index finds on the test workspace equal a list written by hand, not by the code under test.
4. The answers are the same as the current tree's, except where a named defect was fixed.

What stage 1 does **not** deliver: nothing changes for users of the kit. The MCP servers and the command line tools stay on the
current tree until every block is ported and one switch is made.

## Why these three blocks first

Everything else reads through them. Generators, merge, push and the checks all ask the index what exists and what depends on what. If the
index is wrong, each of them is wrong in its own way. Today, in 300 random changes, the index missed 46 items that had to be read again (49 before the fixes of 2026-12-25),
and 19 of 20 change sequences ended up different from a rebuild at some step. A model that records what each result was computed
from missed none.

## The layers

```
crt-ep/
  PLAN.md
  pyproject.toml
  crt_ep/
    kernel/
      algorithms/   graphs
      base/         files, text, errors
      formats/      TOON, C# outline
      creatio/      platform constants, metadata diff, expressions, filters, resources, schema base, SQL scripts, packages
    index/      scan, symbols, build, store, read, answers, coordinator, workspace, ports
    site/       only what fills the index from a site or a local installation
    gates/      the check of this folder's own architecture
  tests/
  parity/       the current tree and crt_ep on the same input
```

Further layers (kinds, delivery, merge, spec, testing, knowledge, doors) are added by their own stages, not as empty folders now.

| Layer | May import |
|---|---|
| `kernel` | the standard library; inside it only the edges below |
| `kernel.algorithms` | nothing of the platform: no Creatio word, no file, no format |
| `kernel.base` | nothing of the platform |
| `kernel.formats` | `kernel.base` |
| `kernel.creatio` | the other three |
| `site` | `kernel`; its two index passes also `index.store` |
| `index` | `kernel`; the kinds of schemas only through `index/ports.py` |
| `gates` | the standard library |

A module enters `kernel` only when two layers above it need it and it decides nothing about an application. "Several places use it" is not
enough: such code belongs to the layer whose knowledge it holds.

Inside `index/`: `build` never sees the store, `store` never sees the meaning of a row, `read` never refreshes, and only `coordinator`
knows the order of a refresh.

## Rules of the move

1. **Copy, prove, then change.** Every module first arrives as it is, with its tests, and gives the same results as the original. Only then
   is it refactored. Never both in one commit.
2. **The current tree is frozen.** Only a defect that blocks live work is fixed there, and the same fix lands here.
3. **The dependency rule is a test from the first file.** It has no list of tolerated old violations. The one temporary exception is named below.
4. **Correct before fast.** No optimisation may change the meaning, the completeness or the trustworthiness of an answer. An
   uncertain dependency is shown as uncertain, never dropped.
5. **No features.** A new capability waits for the switch.
6. **No new dependencies.** Standard library, plain functions, dataclasses and small protocols. No container, no plugin loader.

## The one temporary bridge

The index cannot be separated completely in this stage. To describe a schema it calls the readers of objects, pages, rules and processes, and
those move in stage 2. They also open the current tree's own workspace scan, which has its own cache.

So `index/ports.py` names what the index needs (`kinds`, and `build_item`, which gives an entry and its inputs), and one file, `index/legacy_kinds.py`, implements it
with the current tree. Four conditions keep the bridge honest:

- it is the only file in `crt_ep` that may import the current tree, and the architecture check enforces that;
- the coordinator drops the old workspace cache together with its own, so that both see the same files;
- **it returns the inputs of every result, not only the result** (below);
- stage 2 replaces the file and changes nothing else in `index/`.

### The contract of the bridge: every input is reported

Step 5 is correct only if the record of inputs is complete, and the old readers open files on their own. Measured on the largest local
workspace (965 items): 1,008 reads of files that belong to another item, and **490 of them, in 145 items, are invisible** when the readers
share a cache, because the file was opened for an earlier item. So the bridge is designed for this in step 2:

1. An item comes back as `(entry, inputs)`. Inputs are files read, files looked for and **absent**, folders listed, look-ups with their result
   **or their miss**, a fetched parent present or absent.
2. No cache of results is shared between items. The price was within the noise of a full build (11.5 s against 9.9 to 12.0 s). A shared cache may
   return later only if it hands over the inputs together with the value.
3. An independent test: every item is built with all caches dropped, and everything it opened must be in its record.
4. What cannot be recorded is said: such an item is marked and computed again at every change of the workspace.

## The checkpoints

Five points where the work can stop and still be worth something. Each has one command that anyone can run and one page of evidence.

| Checkpoint | After | It proves alone | Evidence |
|---|---|---|---|
| A. The ground | steps 0 and 1 | the rules are enforced, the kernel equals the original | the check, the kernel parity |
| B. The equal index | step 2 | a second index gives the same answers and reports its inputs | answer parity, the completeness test, **the first shadow run** |
| C. The judge | steps 3 and 4 | every wrong answer of today is known by name; six parts, same answers | the list of known differences, the second shadow run |
| D. The correct index | step 5 | no unexplained difference after any change | the list is empty but for the fast mode, the hand-written list, the third shadow run |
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
  bridge, a `sys.path` edit, a private import across packages, mutable module state without an owner. **Warnings**, which are printed and
  counted: a function over 150 lines or 8 parameters, high branching. A number is a reason to look, not a reason to cut a function in two.
- The parity runner: one input, both trees, a byte comparison.

**Exit:** a planted violation of each error fails the check, and one of each warning is printed. A planted difference fails the parity runner. The old suites are still green.

### Step 1. The kernel

About 2,100 lines, nearly independent already. One module is split when it is cleaned, because it mixes levels: the file helpers also hold
Creatio's data types and identifiers, and those go to `creatio/`. Three imports point upward, and they are the design work of this step:

| Import today | In `crt_ep` |
|---|---|
| the diff module takes its parser from the workspace module | the parser moves into the diff module |
| the schema base opens a workspace by itself | the workspace is handed in by the caller |
| filters take an error type from the describe layer | the error type moves to `kernel/base/errors.py` |

- Copy with parity: read and write back every file of the test packages, unchanged; the same TOON, filter and expression results.
- One place each for: the name rule, the default platform version, the platform's constant identifiers, the `project.json` reader.
- Reading a file reports its encoding in the result; the global list of old encodings goes.
- `graphs`: a small module that knows nothing about Creatio (reachability, order, components, a cycle's path). A package reader keyed
  by UId feeds it. Its callers in push, merge and CI switch when their blocks move.

**Exit:** parity on every test package; the check at zero; no import upward.

### Step 2. The index, copied

- Index, store, workspace scan and the two site passes arrive as they are, behind the bridge. The two defects fixed on 2026-12-25 (inherited
  columns, the cache of a copied workspace) come along with their tests.
- The answers of the current tree on the fixtures and on the synthetic legacy project are saved as the reference.
- The bridge returns the inputs from the first day, although nothing uses them before step 5. Its completeness test is part of this step.
- The new index writes a store file of its own. Two trees that write one file with two formats would rebuild it for each other for ever.
- The baseline of the measurements is taken here, on a committed revision and on mains power.

- **The first shadow run**: both indexes read the real local workspaces, read-only. At this point every difference is a defect of the copy.

**Exit:** every answer byte-equal to the reference; the completeness test green; the shadow run without a difference.

### Step 3. The proof

Written **before** the index is taken apart, because it judges everything after.

- *Incremental equals rebuild:* named scenarios and generated sequences, compared after every step. A failing sequence is shortened to its
  smallest form.
- *Detecting* a change and *propagating* it are tested apart, so a failure names its half.
- Today's differences are listed as known. A new one fails the suite; the list may only shrink.

**Exit:** every known difference is on the list; the run takes under 60 seconds and gives the same result twice.

### Step 4. The index in six parts

- `scan`, `symbols`, `build`, `store`, `read` and `coordinator`, plus the text answers.
- Nothing is improved here: the same answers, the same list of known differences.

**Exit:** the answers still byte-equal, the list unchanged, the check at zero for `index/`.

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
2. The symbol table comes from the store and has a fingerprint, so a new type inside an existing file is seen.
3. Each entry records what it was computed from: files, look-ups with their results **and their misses**, a fetched parent present or
   absent, the culture. It is computed again when any of these changed. The record is saved even when the result stayed equal.
4. An answer that skipped something unreadable says so. This one is also fixed in the current tree. An answer built from other answers inherits
   their gaps, but only those that could change **this** answer: an unreadable page does not make "which processes write this column" partial, an
   unreadable process does. What could not even be recognised counts for every question.
5. Every reference carries its reason, and an unconfirmed one is shown as uncertain.
6. The hand-written list of expected dependencies is checked after a rebuild and after every generated sequence.

**Exit:** the list of known differences holds only the limit of the fast mode (step 6). No unexplained difference from the hand-written list.

### Step 6. Detection and cost

- Two modes. *Fast* looks at size and time and cannot see an edit that keeps both. *Strict* compares content, for operations that write.
- After that, in the order of measured gain: the culture from file names, saving only the changed entries, the scan of a 25,000-file workspace.
- **Versions.** The store keeps five things apart and re-computes when one differs: the layout of the store, the meaning of the extractors, the rules
  of resolution, the content of the platform catalogue, the project settings the index reads. A test fails when the source of the
  extractors or of the resolution changed and its version did not.
- The point where a full rebuild is cheaper is measured again. No threshold enters the code before that.

**Exit:** the strict mode finds the edit the fast one misses. Each optimisation has a number before and after, and the proof of step 3 is
green. An optimisation without a clear gain is dropped.

## Exit of the stage

1. The proof and the hand-written list are green on Windows and Linux.
2. The architecture check is at zero, with the bridge as its only exception.
3. **The last shadow run**, after those of steps 2, 4 and 5 and after every large change: every difference is explained by a named fix.
4. A refresh is not slower than the baseline of step 2, or the owner has accepted the number. Known so far for 965 items: nothing changed
   175 ms; one item 837 ms before the two fixes of 2026-12-25 and 866 ms after; a full build 9.0 s and 9.9 s.
5. A refresh that was killed in the middle, a failed write, two refreshes at once and a file edited during the analysis all end in a correct index
   after the next refresh. No reader ever sees new facts with old inputs. A refused operation leaves the source files unchanged.
6. An answer that could not read everything says it is partial, and never states "nobody uses it" as a fact.
7. A short review: what the bridge really needed, and what that changes in stage 2.

## What could break the plan

| Risk | Answer |
|---|---|
| The copy is not a copy: another import order, another answer | byte parity before any change |
| The bridge spreads and stage 2 becomes harder | one file, enforced; its list of names is reviewed at the exit |
| The proof shows more defects than step 5 covers | step 5 fixes the listed ones; a new class goes to the owner first |
| The two trees drift apart | the freeze; a fix goes into both the same day |
| The work is not visible to users for a long time | early internal use, below; blocking defects are still fixed in the current tree |

## Three kinds of "the same"

| Check | Proves | Used |
|---|---|---|
| bytes equal | nothing changed for a reader of the output | copying (steps 1, 2, 4), for deterministic answers |
| facts equal | the same knowledge, in another order or with other generated identifiers | incremental against rebuild; later the generators, where 16 of 26 files already differ in bytes and not in meaning |
| equal to a hand-written list | the knowledge is right | step 5; the only one of the three that finds an error both sides share |

## Internal use before the switch

There is one public switch, at the end. Before it, a finished part is used by the team, with a command of its own, read-only, and no flags in the
server:

| When | What |
|---|---|
| from step 2 on | shadow runs |
| end of stage 1 | the new index answers `python -m crt_ep.index` for the team |
| stage 2 | the new `describe` beside the old one on real tasks, differences collected |
| each later stage | its part the same way, first where it only reads |

## Room for what comes later

Nothing of it is built now, but no contract may block it. A node is an opaque identity, not a schema name: a column, a method or an event
can be one later. An edge carries its kind and its data, and two edges between the same nodes are allowed. A reader asks for edges by kind.
A test in the graph module uses nodes that are not schemas.

## After stage 1

New capabilities wait outside this stage, in an order that builds nothing twice:

- **Typed impact on the facts the index already has** can come right after stage 1: it only reads edges.
- **Behavioural edges and rings come after the readers of objects, processes and C# have moved** (stage 2), because they change those readers.

Stage 2 moves the kinds of schemas and removes the bridge. Then come site access, delivery, merge, specification and the checks, the doors, and one switch.
