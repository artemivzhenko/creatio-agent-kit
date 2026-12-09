# Generators certified by round trip

Written by `dev/measure/roundtrip.py` (S55-T06): each generator's artifact is built by its toolkit into a disposable
package `UsrRoundTrip`, pushed to the 8.3.2 test site, pulled back (`clio pull-pkg`), compared byte for byte and in schema
terms (`describe.py diff` of the sent folder against the read-back one), then the package is removed. A kind is
`certified` when the schema-terms diff is empty; `byte` names the files the site rewrote and how. `readback` is
`push.py verify` (the site's metadata and served body against the working copy) and, for the object, `objects.py probe`
(the table).

| kind | generator | items | byte | semantic | readback | platform | date | status |
|---|---|---|---|---|---|---|---|---|
| object | scaffold entity (objects) | UsrRtOrder | same | same | UsrRtOrder: same; table: 15 ok, 0 not matching (use --all to list the ok ones) | 8.3.2 | 2026-12-09 | certified |
| page-freedom | scaffold entity --pages (pages) | UsrRtOrder_FormPage, UsrRtOrder_ListPage | same | same | UsrRtOrder_FormPage: same, served (2 of 2 members); UsrRtOrder_ListPage: same | 8.3.2 | 2026-12-09 | certified |
| page-classic | classicui new | UsrRtOrderPage | same | same | UsrRtOrderPage: same | 8.3.2 | 2026-12-09 | certified |
| process | proc.py new + param | UsrRtProcess | same | same | UsrRtProcess: same | 8.3.2 | 2026-12-09 | certified |
| rule | rules.py new + add | UsrRtOrder_FormPageBusinessRule | same | same | UsrRtOrder_FormPageBusinessRule: same | 8.3.2 | 2026-12-09 | certified |
| usertask | usertask.py new | UsrRtUserTask | same | same | UsrRtUserTask: same | 8.3.2 | 2026-12-09 | certified |
| dcm | dcm.py new | UsrRtOrderCases | same | same | UsrRtOrderCases: same | 8.3.2 | 2026-12-09 | certified |
| data | scaffold entity --lookup (data) | Data/UsrRtStatus | same | same | Data/UsrRtStatus: rows: [ { "n": 10 } ] | 8.3.2 | 2026-12-09 | certified |
| sql | sqlscripts.py new | SqlScripts/UsrRtProbePostgreSql | same | same | SqlScripts/UsrRtProbePostgreSql: probe: UsrRoundTrip: engine 2, install 1, needs install false, changed false, modified 2026-12-09 10:35:59, body equals the file True | 8.3.2 | 2026-12-09 | certified |
| source | scaffold source | UsrRtService | same | same | UsrRtService: same | 8.3.2 | 2026-12-09 | certified |

## Notes

- push: rift: skipped | package schemas: ok | stale bin: n/a (not an assembly package) | bindings: ok | dependencies: skipped (the package is not committed) | foreign files: skipped | sql dates: skipped - no committed base for UsrRoundTrip | process dates: not needed | clear IsChanged: ok (SysSchema, SysPackageSchemaData, SysPackageSqlScript, SysLocalizableValue of the package's schemas) | push-pkg: ok | script compile: not needed | compilation log: ok | compile-package: not needed | baseline: skipped | site matches package: ok (scripts 1/1, indexes 0/0, rights 0/0) | pushed UsrRoundTrip to dev in 153 s | details: C:\Users\User\AppData\Local\Temp\creatio-push\push-UsrRoundTrip-20261209-123602.log
- remove: unlock-package: [INF] - Done | delete-pkg-remote: [INF] - Done delete-pkg-remote | SysPackage rows: [ { "n": 0 } ]

## Complex scenario

The three complex shapes (S55-T06, S68-T02-F1), one `roundtrip.py --scenario complex` run on the same site and day:

| kind | generator | items | byte | semantic | readback | platform | date | status | Scenario |
|---|---|---|---|---|---|---|---|---|---|
| page-freedom | pages.py new + add-field | UsrRtShared_FormPage | same | same | UsrRtShared_FormPage: same, served (3 of 3 members) | 8.3.2 | 2026-12-09 | certified | complex (shared-cell) |
| process | proc.py element + script | UsrRtScript | same | same | UsrRtScript: same | 8.3.2 | 2026-12-09 | certified | complex (script-task) |
| rule | rules.py new + disable | UsrRtBase_FormPageBusinessRule | same | same | UsrRtBase_FormPageBusinessRule: same | 8.3.2 | 2026-12-09 | certified | complex (replacing-rule-patch) |
