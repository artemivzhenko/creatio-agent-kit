---
description: Facts for merging replacing layers of Creatio schemas in any project, each with its evidence and version - layer order and HierarchyLevel, what a diff is relative to, objects, Freedom and Classic pages, business rules, data bindings, captions, what a merge loses without an error, the checks before and after, what is not verified. Search phrases - merge packages, collapse replacing schemas, layer order, siblings, conflict of two layers, IsForceUpdate, callParent, BRS1, CS0115.
---
# Merging replacing layers in Creatio: layer order, conflicts per kind, silent losses, checks

A *layer* is one replacing copy of a schema in one package. A *merge* turns several layers into one. These facts hold for any
project: no name here is a real one (`UsrA`, `UsrB`), and no special tool is needed to use them. How to move whole items
between packages and what the install does with them is in `migration-facts.md`.

**Evidence** says how a fact is known: `run` = done on a site, `sql` = read from the site's database, `source` = read in the
platform's code, `files` = replayed on package files only, no site. Sites were 8.2.3 and 8.3.2 on PostgreSQL. `P-...` is the same fact in
`platform-facts.md`. Check a fact again before you rely on it on another version or database.

## The rule a merge has to keep

**MG-1 A merge is right when every package still sees the same result as before.** Compare the effective schema (the base with all
layers applied), not the files. Look at it from each package that stays, not only from the top one: if `UsrA` sets 0, `UsrB` above
it sets 1 and `UsrC` sees only `UsrA`, then folding `UsrB` down into `UsrA` changes `UsrC` from 0 to 1. Evidence: files.

**MG-2 Every difference is either a decision somebody made and wrote down, or a mistake.** Write a decision per property with the
values it was made for. When a value changes later, the decision has to be made again. Evidence: files.

## The order of the layers

**MG-3 Layers are flat and sorted by `SysPackage.HierarchyLevel`.** Each replacing copy points at the base schema, not at the layer
below it. The level is the longest chain of `DependsOn`; ties go by `SysPackage.Position`, then by package name in ordinal order.
Evidence: source, 8.3.2.

**MG-4 Two packages that do not depend on each other still have an order on the site, by name.** From files alone it is a guess when
part of the packages is missing. Read the site's order, or ask a person: if both layers set the same property, the result hangs on it.
Evidence: source, 8.3.2.

**MG-5 `Custom` is applied last and is never in git.** A copy there hides every change of a package. Look for it in `SysSchema` before
any merge. Evidence: run + source, 8.3 (P-2.1).

**MG-6 The body of a client schema on the site is the base copy first, then all replacing copies by `HierarchyLevel`, then name.**
Evidence: run, 8.3.2 (P-2.25).

**MG-7 A new dependency can change the winner.** When the target package gains a `DependsOn`, its level rises and its layer can move
past another one. Work out the order twice: with the packages of today and with the packages after the merge. Evidence: run, 8.3.2.

**MG-8 A layer between the merged ones is the usual trap.** If `UsrA` and `UsrC` are merged into `UsrA` and `UsrB` stands between them
and touches the same property, `UsrB` wins afterwards where `UsrC` won before. It is harmless only when they touch different
things. Merging up into the topmost package of the layers avoids this, and no package gains a dependency. Evidence: files; the stop was
met in real folds.

**MG-9 A diff is made against all layers below it, not against the base.** So the diffs put one after another in the order of MG-3 give
the same result as the platform. In any other order they do not. Evidence: source, 8.3.2.

## Objects

**MG-10 Removing a layer does not drop its columns from the table.** Column and values stay, and come back when a layer defines the
column again with the same name, UId and type. The danger is the other way round: a column the merge forgot stays in the table and
nobody sees it. Compare the table with the effective schema. Evidence: run, 8.2.3.

**MG-11 Keep the UId of every column.** Two layers that add a column of one name with two UIds are a conflict for a person.
Evidence: files.

**MG-12 Two layers often change the same property of an inherited column** (type, length, required, caption). It is the most frequent
conflict in large projects and easy to miss, since no element collides. Setting and removing a property are both changes: in another
order they give another result. Evidence: files.

**MG-13 Two lines are ignored by the platform in every layer but the top one:** adding the events process (`EG1` with `C2`) and
removing an event flag (`D20.FA*`). Leave them out of the lower layers when you join diffs. Evidence: source, 8.3.2.

**MG-14 After the lower layers are gone, the top package may fail to compile with CS0115 or CS0111** in `<Object>Schema.<Package>.cs`:
its generated source still overrides columns of layers that no longer exist. Advance `ModifiedOnUtc` in the descriptor of the merged
schema and install the package again. Evidence: run, 8.2.3.

**MG-15 Data bindings name the UId of the base object, not of a layer,** so removing layers leaves them as they are. Evidence: files (all
17 bindings of multi-layer objects in one large workspace).

**MG-34 A replacing copy switches the events of the object on again.** The object's own copy counts as a layer in MG-13. An object made by
an older designer has `- D20.FA4` and so on, which takes away the events its parent raises. As soon as any replacing copy stands above
it, even an empty one, these lines are ignored and the object raises `Inserting`, `Inserted`, `Saving`, `Saved`, `Validating`, `Deleting`
and `Deleted` into its event process. Usually nobody listens. An event process that has a start message of such a name begins to run.
Evidence: run + source, 8.3.2.

**MG-35 `= MetaData.Schema.D20.FA4 false` is never ignored,** wherever its layer stands; `- MetaData.Schema.D20.FA4` counts only in the
top one. So rewrite the second into the first in a copy that stops being the top one. Leave the lines alone where a replacing copy was
there already: the events are on today. Evidence: run, 8.3.2.

**MG-36 How an object behaves can stand in a replacing copy alone.** Required, default (constant and current time), mask, format, multiline,
sensitive, usage, copy, simple list, change log of object and column, the rights by operation, column and record with the deny rights,
deactivation, portal, live editing, owner and colour column: moved from the own copy into a replacing one, the runtime schema, the table,
its `Right` and `Log` tables, constraints and rows are the same, for an object that was there and for a new one. What a page draws was not
looked at. Evidence: run + sql, 8.3.2.

**MG-37 An element of the event process runs only from the copy it says it belongs to.** When a listener moves from one copy to another, `A3`
of each element has to be the UId of the event process (`EG1.UId`) of its new copy. Otherwise the platform takes it for inherited, writes
no code for it, and nothing says so: the package installs and the script never runs. `EG1.BK8` of a copy that stays may name the event
process of one that went: the script ran all the same, and nothing else about it was looked at. Evidence: run, 8.3.2.

**MG-38 A child never gets what its parent takes away from the events.** The top copy of MG-13 is that of the whole row, parents and child
together. An object that inherits from `UsrOrder` raises all seven events although `UsrOrder` has `- D20.FA12` and the rest and raises none
itself; a first replacing copy above `UsrOrder` changes nothing for the child. `= D20.FA12 false` is another matter: it is never ignored
(MG-35), so writing it in the place of the `-` line switches the event off in every child that does not say it itself. Evidence: run +
source, 8.3.2.

## Freedom UI pages

**MG-16 The platform applies the page diffs in layer order; `insert` puts the element at `index`, or at the end.** Two inserts at the
same index end in reversed order, so the order of the operations matters, not only their content. Evidence: source, 8.3.2; files.

**MG-17 Two elements in one grid cell both survive.** The grid moves one of them when it draws the page, without a message. Keep both
inserts as they are, in layer order; do not "repair" the coordinates. Evidence: source, 8.3.2.

**MG-18 Handlers, converters, validators and arguments are easy to lose.** If the target page lacks the marked section for them, a tool
may have nowhere to write and say nothing. Count them before and after. Evidence: files.

**MG-19 Choose per property, not per element.** If one layer sets a caption and another the caption and `visible`, only the caption is
a conflict. Taking one whole side loses `visible`. Evidence: files.

## Classic pages

**MG-20 Methods with `callParent` cannot be joined as text.** If the lower method returns a value and the upper one calls `callParent`
without using it, the joined method suddenly returns something. The same goes for a `callParent` inside a callback, and for local names used
in both. Such methods need a person. Evidence: files.

**MG-21 `attributes`, `messages`, `mixins` and `details` also have an order.** Two layers that set the same attribute are a conflict, just
as in `diff`. Evidence: files.

## Business rules

**MG-22 A rule is one definition and any number of patches.** One layer holds the rule itself, the others hold single changes on paths
below it. Never drop the layer with the definition because another layer "won": the patches describe nothing without it. Keep the
definition and apply the patches in layer order; on one path the last one wins. Evidence: files; folded rules worked on 8.2.3 and
8.3.2.

**MG-23 The list `BRS1` is also the order of the rules.** Two partial lists joined in a wrong way move a rule ahead of another one.
Compare the order, not only the set. Evidence: files.

**MG-24 A rule removed in one layer and changed in another is a real conflict.** Following the layer order gives the behaviour of
today. Evidence: files.

**MG-25 On 8.2.3 merged rules are served only after a restart of the site,** although the designer shows them at once. Evidence: run,
8.2.3.

## Data bindings

**MG-26 The value of the upper package reaches an existing row only when the column has `IsForceUpdate`.** Without it the site keeps
what it has. Evidence: run, 8.2.3 (P-2.7).

**MG-27 Two bindings of one object can be joined only when the install type and the `IsForceUpdate` of every shared column are equal.**
The flag belongs to the whole binding: with different flags some rows would suddenly be overwritten, or no longer be updated. Keep two
bindings otherwise. Evidence: files.

**MG-28 Join rows by their key, and each culture on its own.** The same row with different values in both bindings is a decision.
Evidence: files.

## Captions and files

**MG-29 A package may hold resources for a schema it does not contain,** for example a translation. That is normal and has to go with the
merge. A layer whose only content is a caption is not an empty layer. Look at every culture before you delete it. Evidence: files.

**MG-30 Replace a package or schema UId only in the fields that say who owns something.** A blind text replacement also changes default
values and strings that happen to hold the same UId. Evidence: files.

**MG-31 Every file needs a place: moved, joined, or dropped on purpose.** Pictures and other binary files in `Files/` are what scripts
forget, because they read only text. Evidence: files.

## What is not merged

**MG-32 Processes and cases (DCM) are not merged as layers.** A replacing version of a process is a schema of its own, with its own name
and UId, and running instances point at it. Evidence: run + sql, 8.3.2 (P-2.24).

**MG-33 A layer that other rows point at cannot be removed.** Several tables refer to `SysSchema.Id` without cascade (process logs, edit
pages and others). The install then fails with `23503` and nothing of the package is installed. Count the references before the install.
Evidence: run, 8.2.3.

## Before and after

Before:

1. Back up every package that is touched, and the database when rows can change.
2. Read the order of the layers from the site, `Custom` included.
3. Save the effective state of every schema to be merged, from each package that stays.
4. Run the tests. A red test now is a reason to stop, or it proves nothing later.

After:

1. Compare the effective state: only written decisions may differ.
2. Compare the table columns and the number of rows.
3. Compare the order of rules and elements, and count handlers, methods and captions.
4. Check that the packages have no circle and that nothing is referred to that the package cannot see.
5. Run the same tests. Look at the pages in a browser: files cannot show what the platform draws.

## Not verified

- Oracle, MS SQL, .NET (Core) sites, and versions other than those named with each fact.
- A merge on a site with a lot of data, and the way back from an install that failed halfway.
- Merging related-page add-ons on a site.
- That the order of MG-3 is the same when the feature `UseNewSchemaHierarchyFolding` is off.
