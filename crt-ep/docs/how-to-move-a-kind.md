# How to move a kind

A kind is one sort of schema: an object, a process, a page. In the current tree each is a class that reads its folder, holds the text of its files,
looks up other schemas and saves itself. Here it is three things: a **model** that knows no file, **files** that become the model and come from it,
and **words** about it. The SQL script is the finished example. What a script cannot show stands on the base `Schema`, which the other kinds share.

| Part | SQL script | A kind built on `Schema`, for example the object |
|---|---|---|
| model, views, changes | `domain/sqlscript/model.py` | `domain/object/model.py`, with more modules beside it when it grows |
| rules | `domain/sqlscript/rules.py` | `domain/object/rules.py` |
| files | `infrastructure/files/sqlscript/reader.py` | `infrastructure/files/object/reader.py` |
| repository | `scripts(package)` returns `FileRepository(package, read_script, stored_script)` | `FileRepository(package, read_entity, stored_entity)`; a kind that is a `Schema` and nothing more binds `suffix` with `partial` on `read_schema` and `stored_schema` |
| use case | `application/sqlscript/change.py` | `application/object/change.py` |
| words | `interfaces/text/sqlscript.py` | `interfaces/text/object.py` |
| door | none yet: stage 1 offers nothing that writes | one `Action` per command in `interfaces/actions.py`; `interfaces/cli` and `interfaces/mcp` build from that table |

## The steps

1. **Copy and prove.** The module arrives as it is, in `infrastructure/files/<kind>/`, with its tests and a parity case. That is a hand-over of its own.
2. **Close the net.** Break the copy in a folder outside the repository, one line at a time. What no test notices gets a test before anything moves.
3. **The model.** Take out what needs no file: the tree or trees, the views, the changes. The keys of the format go into the `model.py` of the kind.
4. **The rules.** `validate()` becomes `check(...)`. It begins with `check_identity(name, identity)`: a valid name, the same in the folder and the descriptor, and a UId. What several kinds ask is in `domain/schema/rules.py`; the kind says in its own words what it means.
5. **The files.** The kind gets its line in `kit-architecture.json`: `infrastructure.files.<kind>` is the line of `infrastructure.files.*` with `domain.<kind>` added, as `infrastructure.files.sqlscript` has it.
   Without it the check lets the folder import no kind. Then a function `files(model)` and a reader. Add the repository line pairing the reader and constructor, as in `scripts(package)`.
6. **The words and the use cases.** `describe()` goes to `interfaces/text`; what a command did in steps goes to `application/<kind>` and ends in `finish`.
7. **The old class goes** from `crt_ep`; the current tree keeps its own. Each claim of the old tests stands in a new one, or the report says why it no longer applies.
8. **Parity again,** with the new functions. A difference on purpose is an exact expected value (`parity/sides.py`, `Current`), counted, never a skipped input.

## The rules of the pattern

- **The tree is the truth.** It keeps every key, known or not, in its order. Do not translate it into fields.
- **A view reads, a function changes.** A view is a property or a frozen dataclass made when asked. A change is a function named after what it does. It changes the model
  in place and returns nothing, or what the caller cannot know.
- **The keys of the format** (`D2`, `S4`, `DBEngineType`) stand in the `model.py` of the kind and nowhere else.
- **Nothing is made up inside.** An identifier is an argument, or a function when the number of them depends on the input (`filters.build(..., new_id=...)`).
  The time goes to `save`. The check refuses `uuid4()` and `datetime.now()` in the pure layers.
- **No path, no connection and no look-up object goes into the domain,** also when the check cannot see it. Hand in the facts.
- **The outer text of a file has `\n` in the model.** A string inside JSON or XML keeps its own line ends: they are data. A text that mixes both stays as it is.
- One kind does not import another. All may import `domain/schema`, `domain/package`, `domain/expressions` and `domain/csharp`.
- How a kind enters the index without the bridge is not written yet: that is the first card of stage 2, before any kind moves.
- A reader that hands a list or an object on where a text is meant costs its item, and no other (`_no_text` in `application/index/build.py`). An extractor that raises makes every answer about use partial, in the whole workspace, until it is mended.
- A kind that leaves the bridge merges its edges by `folded` names, or an item that spells an object in two ways is its dependent twice, and gives every edge a name: the store does not take one without.

## Seven questions the script does not answer

### 1. A class of its own, or `Schema`?

Use `Schema` itself when the kind has no file beyond the four of the base (process, rules, DCM). A kind with a file of its own holds a `Schema` beside it and does not inherit it:
`UserTask(schema: Schema, source: str)`, and in the same way the object, `Entity(schema: Schema, source: str | None)`, because of its `<Name>.cs`. The functions take the model of the kind:

```python
def columns(entity: Entity, parent: dict | None) -> list[Column]: ...
def set_required(entity: Entity, parent: dict | None, name: str, on: bool) -> None: ...
```

`schema.metadata` is a `dict` (the whole tree) or a `SchemaDiff` (the lines a layer adds to its parent). Do not branch on that in the kind: `effective(schema, parent)`
reads either and gives the tree the platform sees, with the lines that found no place; `set_value(schema, parent, path, value)` writes into the tree or as a line of the diff.
For the items of a list, `SchemaDiff` has `added_items`, `add_item` and `remove_item`.

Two things are not there yet and come with the object, beside `set_value` in `domain/schema/model.py`: deleting a value (`set_value(..., None)` writes a null, it does not remove the key),
and adding, changing and removing the items of a list in a whole tree. The kind does not reach into `metadata["MetaData"]["Schema"]` for them. The object also settles what a parent nobody
could read means: today `None` counts as an empty one.

### 2. More files than the base has?

`schema_files(schema, suffix)` gives the parts of the base: the descriptor, the metadata, `properties.json` when the model has properties, and one resource file for each culture.
The suffix is the end of the resource folder (`Entity`, `Process`, `ClientUnit`, `ProcessUserTask`) and belongs to the reader of the kind. A kind adds its own:

```python
def task_files(task: UserTask) -> dict[str, Part]:
    return schema_files(task.schema, "ProcessUserTask") | {f"Schemas/{task.schema.name}/{task.schema.name}.cs": Part(TEXT, task.source)}
```

`files` is asked at every save, so a culture added since the reading gets its file. A file that was read and is no longer named refuses the save: nothing is deleted.
A file that is on disk and was not read refuses it as well. So a reader reads every file its `files` can name.
A file that is not always there needs one rule: read and not changed, nothing is written. The object's `<Name>.cs` is empty and written with a new schema only: a new `Entity` has `source=""`,
one read without the file has `None`, and `files` names the file unless it is `None`. A script read without its `.sql` file gets one with its first body (`stored_script`).

A new sort of file is a `Format`: `parse`, `render(value, source)`, and `content` when the model does not hold all such a file can say. Give `render` the source and take the layout from it.

### 3. A new schema?

`new_...` in the domain makes the model, with the UId handed in and `ModifiedOnUtc` empty. `stored_schema(package, schema, suffix)` without sources makes it ready to be saved.
`Stored.folder` is the folder that must not exist yet (`Schemas/<Name>`). The other files are safe as well, because a file on disk that was not read is never written over.

```python
stored = scripts(package).new(new_script("UsrDemo", uid, "select 1;"))
stored.save(now)
```

### 4. The date and the dry run?

A kind does nothing for either. The descriptor is `<folder>/descriptor.json`. `stored.changes(now)` lists what a save would write, with the stamp in the descriptor when anything differs;
`stored.diff(now)` shows it, `stored.save(now)` writes it and puts the new date into the model. For that the part of the descriptor must hold the tree of the model, not a copy.

### 5. Who asks the rules, and with which facts?

The use case takes a `Repository[SqlScript]` from `application/ports/schemas.py`. The caller supplies `scripts(package)`.
In `application/sqlscript/change.py` the body change alone looks like this:

```python
opened = repository.open(name)
if body is not None:
    set_body(opened.model, body)
return finish(opened, check, now, dry_run)
```

`finish` in `application/saving.py` returns the problems and stops on errors. Otherwise it returns the preview from `opened.diff(now)`
for a dry run or the package-relative paths from `opened.save(now)`. Both call `Stored.changes`, which checks the descriptor UId
against the original with `check_uid_unchanged`. A new model has no original.

The facts are plain data the use case got from the index, a site or another reader: the parent's tree, `{object: columns}`, `{uid: name}`. Where the old class did
`self.workspace.find(...)`, the new function has an argument. When a change needs a UId of another schema, the door finds it first and hands it in: `script_uids(packages, name)` reads every matching descriptor and raises if any is unreadable.
It returns sorted, distinct logical UIds. Two layers of one schema are one logical UId and cause no ambiguity.
A new kind gets no search over all packages of its own: it asks the index (`Facts.named`, `WorkspaceFiles.schemas`). Asking the index is a refresh, and a refresh loads the bridge: such an action is `bridged` until the last kind has moved. `script_uids` goes when the first kind after the SQL script moves.
The caller decides. An empty list is a miss, one UId goes to `add_dependency`, and with several the caller asks and writes nothing.

A **`ValueError`** says that the caller asked for something that does not exist: an unknown engine, a bad name. The model stays as it was. A **`Problem`** says that the model as it stands
breaks a rule, whoever made it so; an advisory one stops nothing. **`UnreadableFile`** names a file that cannot be read whole. A new model whose folder is there already is a `FileExistsError`. **`RefusedSave`** names a file a save would harm, also one that
is not on disk any more as it was read; nothing was written. An `OSError` from a save that stopped between two files says which are written; save the same `Stored` again and the rest follows.

If the process stops between replacements, the next dry run or save detects a leftover `.saving` file and refuses to proceed.
Reading still works. The interruption is found, not repaired: compare the pending file with the one it was meant for, then put it in its place or delete it. After the last replacement there is nothing to find because nothing is missing.

### 6. Names of other schemas in the words?

A text renderer looks nothing up. It gets what it shows: `describe(script, problems)`; for an object also `{uid: name}` of the objects its lookups lead to, and where the parent came from.
A name it was not given is shown as the UId.

### 7. A schema in another package?

Nothing here needs one yet. The first kind whose parent lies in another package gets its repository from `infrastructure/files/workspace.py`, which knows all packages; it makes no scan of its own.

### 8. Tables and templates?

A small table is Python data in the domain, as the data types in `domain/schema/constants.py`. A large one, such as the stock objects, stays a file that `infrastructure` reads and hands in.
A caption that stands in two places is changed by one function: `set_caption(schema, text, cultures)` writes the resource string and, for en-US, the descriptor.
A new schema has no culture yet: name one, or it is a `ValueError`.

## The door

Both doors — the command line (`interfaces/cli`) and the MCP server (`interfaces/mcp`) — are built from one table in `interfaces/actions.py`.
A new capability is one `Action(name, tool, verb, source, description, answer)` in its context; neither door gets code of its own for it.

- **Arguments** of `answer(call, cut, ...)` are `str`, `int` or `bool`. One without a default is required and is a `str`. The first argument is positional on the command line, the others are `--options`; the server merges arguments per `tool` and dispatches on `action=<verb>`.
- **Hints and caps** come from the door through `call` and `cut` (`crt_ep.interfaces.text`). A hint is written once (`call("package", f"{folder!r}, kind='error'")` with `/` in paths, `call(None, "limit=0")`), so the command line prints a command runnable in bash, PowerShell and `cmd` (`crt-ep index package --kind error ...`, `--limit 0`) and the server prints a tool call (`describe("package", ..., kind='error')`, `limit=0`). The action name passed to `render(action, lines, cut)` must be `Action.name`. Server character caps live in `CAPS` in `interfaces/mcp/__main__.py` (any action not listed uses `DEFAULT_CAP`, 6,000 characters, with the full lines in a `details:` file). No name of a command or tool of the current tree belongs in `crt_ep` outside `infrastructure/legacy/`.
- **Three states of an answer.** An answer that met something unreadable or unseen says so in its first line (`text.stale`) and never states absence (`"none"`, `"nothing"`, `"no schema named"`) below it. An answer about users or bindings that was asked of one package says that it is of it alone (`ALONE`), for the rows of the others are not in it.
- **Contexts are independent.** One context failing to build (for example, no knowledge base) leaves that context out with one message from the door; the other contexts still run. A bridged context is always offered at start and answers with an error naming what is missing when called without the current library.
- **Bridged actions.** While an action still reads through the legacy bridge, its `source` is `"bridged"`, its body imports the bridged module lazily (so starting either door loads nothing of the current tree), and its server tool is listed in `BRIDGED` in `tests/interfaces/test_nothing_old.py`. `BRIDGED` and the server instructions name whole tools today and become `(tool, verb)` pairs with the first kind that moves off the bridge. Extend `tests/interfaces/test_doors.py` (parity between CLI and MCP, plus runnable hints for both doors) and `BRIDGED` for every new action.

Example — `find` from the `index` context (`interfaces/actions.py`, `interfaces/index.py`, `interfaces/text/index.py`):

```python
def _index_door():
    from crt_ep.interfaces import index  # bridged: loaded on the first call, not at start
    return index

def find_schema(call: Call, cut: Cut, path: str, schema: str, limit: int = DEFAULT_LIMIT, offset: int = 0) -> str:
    return _index_door().find_schema(path, schema, limit=limit, offset=offset, call=call, cut=cut)

Action("find", "find", "schema", "bridged",
       "where a schema lives and what touches it: package, kind, files, bindings, what it depends on and who uses it",
       find_schema)
```

In `interfaces/text/index.py`, `whereabouts(..., call)` passes `call` (with no default) to `page` (which formats `next:` and `limit=0` with `call(None, ...)`) and `_skipped_line` (which formats the unreadable-items hint with `call("package", f"{folder!r}, kind='error'")`), and `render("find", lines, cut)` from `crt_ep.interfaces.text` hands the finished text to the door's `cut`.

## Its tests

- The model, the changes and every rule: made in memory, no file (`tests/domain/test_sqlscript.py`).
- The same model from memory and from a folder is equal and gives the same answers. This is what the pattern is for (`test_the_same_script_from_memory_and_from_a_folder`).
- Read and not changed, nothing is written; changed and changed back, the same.
- What a save does to a file is tested once for all in `tests/infrastructure/test_store.py`. A kind with a format of its own adds its cases there: what is kept, what is refused.

## Done

- The kind is in the places in the table, and the old class is gone from `crt_ep`.
- `python crt-ep/tests.py` is green, the check has no exception, and each difference from the current tree has a name and a count.
- The row of `dev/architecture/PORTING.md` says `refactored`.
