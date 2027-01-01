---
description: Facts for migrating items between Creatio packages and restructuring many packages into a few layers, in any project, each with its evidence and version - one zip against separate installs, what keeps its Id, tables and data, SQL scripts that run again, bindings, dependencies, circles, splitting an object into a pure part and a business part, deleting emptied packages, compile, the order of work, what is not verified. Search phrases - move schema to another package, many packages into layers, five levels, package dependency cycle, delete package keeps data, script runs again, DependsOn not applied.
---
# Migrating between Creatio packages: moves, one zip, scripts, dependencies, objects in two parts, deleting packages

Migration here means moving schemas, data and code from one package to another, up to turning many packages into a few layers. It
does not cover turning Classic pages into Freedom pages or upgrading the platform. No name here is a real one, and no special tool is
needed to use these facts. How several layers of one schema become one is in `merge-facts.md`.

**Evidence:** `run` = done on a site, `sql` = read from the site's database, `source` = read in the platform's code, `files` = package
files only, no site. Sites were 8.2.3 and 8.3.2 on PostgreSQL. `P-...` is the same fact in `platform-facts.md`. Check a fact again before
you rely on it on another version or database.

## Moving a schema

**MV-1 Moved with the old and the new package in one zip, a schema keeps its `Id` and UId, its table and its rows.** Seen for an object, a
lookup, a page, a process that had run and a C# schema. The order of the packages in the zip does not matter: all are loaded, then composed, then
saved. Evidence: run, 8.2.3 (P-2.37).

**MV-2 Installed one by one, the receiving package goes first.** In the other order the platform deletes the schema and creates a new one:
the UId is the same, the `Id` is not, and whatever stored the `Id` is lost. Evidence: run, 8.2.3.

**MV-3 An install replaces the whole set of schemas of the package.** A schema missing in the folder is deleted on the site, without a
question. Never install half a package. Evidence: run, 8.2.3.

**MV-4 The install of a package is one transaction.** One failing reference and nothing of the package is applied. Evidence: run, 8.2.3.

**MV-5 Keep the UId of everything that moves.** Other schemas, bindings and running processes refer to it. Move the resources folder
with the schema. Evidence: run, 8.2.3.

**MV-6 A file whose date did not change may be skipped.** The platform compares `ModifiedOnUtc` in the descriptor for bindings, SQL
scripts, client schemas and the package itself. Change the content, then advance the date. Evidence: run, 8.3 and 8.3.2 (P-2.4, P-2.13, P-2.19).

## Data

**MV-7 Deleting an emptied package loses nothing that was moved out of it before.** Objects, columns in shared objects such as `Contact`,
rows and pages stayed. Evidence: run, 8.2.3 (P-2.37).

**MV-8 The platform does not drop a column it no longer knows.** It stays in the table with its values. Good for a way back, bad for
order: list such columns. Evidence: run, 8.2.3.

**MV-9 A package installed without its `Data` folder loses its bindings on the site; the rows stay.** So leaving the folder out is not the
same as leaving the data alone. Evidence: run + sql, 8.2.3 (P-2.18).

**MV-10 A binding inserts a missing row again,** also one that somebody deleted on the site on purpose. Evidence: run, 8.2.3 (P-2.14).

**MV-11 System setting values in a binding can overwrite production** when the column has `IsForceUpdate`. Check these bindings by hand.
Evidence: run, 8.2.3 (P-2.7).

## SQL scripts

**MV-12 A script moved to another package runs again when the packages are installed one by one,** whatever its UId and date. In one zip
with the old package it did not run again (one trial). Evidence: run, 8.2.3 (P-2.29, P-2.32, P-2.38).

**MV-13 A script with a new UId always runs again.** Evidence: run, 8.2.3 (P-2.31).

**MV-14 So make every script safe to run twice before it moves,** or remove it once it has done its work everywhere.

## Dependencies

**MV-15 Work out the dependencies of all packages as they will be, at once.** Two new dependencies that are harmless alone can form a
circle together. Count also what the moved items refer to: lookups, parents, pages, processes, C# types. Evidence: files.

**MV-16 A changed `DependsOn` is applied only with a new `ModifiedOnUtc` of the package.** The install reports no error when it ignored it.
Read `SysPackageDependency` afterwards. Evidence: run, 8.3.2 (P-2.19).

**MV-17 The site may refuse to change dependencies by hand:** "created by third-party publisher or installed from the file archive".
A row written by SQL works only if `SysPackage.HierarchyLevel` is corrected as well, or the layer order stays the old one. Prefer the
package descriptor. Evidence: run, 8.2.3.

**MV-18 Redirect every package that named the old one.** Other packages on the site, `Custom` among them, can depend on it without being in
your repository. Evidence: run, 8.2.3.

## Many packages into a few layers

**MV-19 The five levels.** A package depends only on levels below its own.

| Level | Holds |
|---|---|
| 1 Objects | the pure object: columns, types, links, indexes |
| 2 Data | lookup values, system settings, SQL scripts |
| 3 Code | C#, client modules, processes with a script or user task |
| 4 Logic | replacing objects with behaviour, pages and their bindings, rules, cases, processes without script |
| 5 Batch (optional) | one-off mass updates |

The reason is the way back: logic can be taken back without losing data that users entered. It is a convention, not a demand of the
platform. Source: https://community.creatio.com/articles/whats-best-architectural-approach-building-package-hierarchy-creatio-project

**MV-20 One object in two packages, on purpose.** Level 1 holds the object as the database holds it. Level 4 replaces the same object and holds
what the application makes of it: required, defaults, masks, change log, rights, events, rules. Objects refer to each other in
circles; as long as all pure objects are in one package, this makes no circle of packages. A convention of the projects these facts come from.

**MV-21 A default value can hide a dependency.** When the default of a lookup column is a record, the object needs the data that brings the
record. With the default in level 4 level 1 stays free of it. Evidence: files.

**MV-22 Bindings that register a page or a process belong with it, in level 4:** sections, details, workplaces, edit pages, case settings,
process folders, rights on processes. In level 2 they refer upward. Evidence: files.

**MV-23 Several packages that all own compiled code are the hard part.** They become one project: type names that exist twice, two
bindings of one interface, paths such as `Files/<OldPackage>/...` in front-end code, references to extra libraries. Look for these before
the move. Evidence: files.

**MV-24 The unit of the work is the schema, not the package.** In a grown project most packages have several parents, so "child into
parent" fits few of them. Fold schema by schema; a package goes when it is empty. Evidence: files.

## The site after an install

**MV-25 A package with C# or script tasks needs its own build after the install.** Until then a new script process answers that it
has to be published, and an event listener does not run. Evidence: run, 8.3.2 (P-2.28, P-2.35).

**MV-26 The OData address of a new object answers 404 for up to a minute.** Wait and ask again. Evidence: run, 8.2.3 and 8.3.2 (P-2.16, P-2.26).

**MV-27 A switched-off process is switched off per site, not in the package.** After a move to another site it is on. Evidence: run, 8.3.2
(P-2.21).

**MV-28 Changes made on the site block the install.** They are marked `IsChanged` in `SysSchema`, `SysPackageSchemaData` and
`SysPackageSqlScript`. Look at what was changed and save it first; only then clear the mark. Evidence: run, 8.3 (P-2.3).

## Deleting the old package

**MV-29 A package that was installed from a file is deleted in two steps:** unlock it, then delete it. With clio: `unlock-package`,
then `delete-pkg-remote`. Without the first step the delete is refused. Evidence: run, 8.2.3.

**MV-30 Removing an application removes every package it lists.** Look at the list before you remove the application of an emptied
package. Evidence: run, 8.3.2 (P-2.34).

**MV-31 The code of a deleted package keeps running until the site restarts.** Evidence: run, 8.3.2 (P-2.36).

## The order of work

1. Write the map: which package each item goes to. Nothing moves before every item has a place.
2. Check the map: circles, references upward, two items of one name in one package, files without a place.
3. Merge the layers that meet in one package (`merge-facts.md`).
4. Try everything on a copy of the site first, with a backup of packages and database.
5. Install old and new packages in one zip. Build, then restart.
6. Compare: schemas and their `Id`, tables, row counts, settings, `SysPackageDependency`, script results.
7. Run the same tests as before, then delete the emptied packages, then run them again.
8. Do the next site with the same files and the same decisions.

## Not verified

- Each property of MV-20 in a replacing object, one by one on a site. Try required, default, mask, change log and rights on a sandbox first.
- One zip on 8.3, with many packages, much data, or a third package that depends on the old one.
- A zip that fails in the middle, and the way back from it.
- In one zip: front-end modules, rules, cases, and sections with their registration.
- Oracle, MS SQL and .NET (Core) sites.
