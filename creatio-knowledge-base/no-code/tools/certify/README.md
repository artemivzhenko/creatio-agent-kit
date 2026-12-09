---
description: Generator certification - the matrix of generator kinds by platform build, keyed by the generator's source hash and the build; status, check (fails on stale cells), render into COMPATIBILITY.md, hashes, record of a live round-trip run.
---

# Generator certification

Run from the toolkit folder.

```text
py -3 certify/certify.py status [--project <project.json>]
py -3 certify/certify.py check [--project <project.json>]
py -3 certify/certify.py render [--project <project.json>]
py -3 certify/tests/test_certify.py
```

The default view uses the 8.3.2 baseline. Pass a project to use its declared
`environment.platformVersion` exactly. A declared build without evidence shows
`never`. An unspecified project build shows `stale (build unknown)` for kinds with
prior evidence. `check` fails on stale cells and requires certified complex evidence for Freedom pages, processes and rules.
The self-test prints the stale cells of the repo's own
records and fails on them only with `CERTIFY_STRICT=1` (a release check): a generator edit does not turn
the default suite red.

## Record a manual run

Run `dev/measure/roundtrip.py` with `--workdir` (it keeps the sent and read-back packages
there), then write the evidence JSON and run:

```text
py -3 certify/certify.py record --project <project.json> --evidence <evidence.json> --compare <sent package> <readback package>
```

This command compares local folders (with `creatio_schemas/compare.py`, `byte_compare` and `tool`; the kit never imports from `dev/`) and writes one record per supplied kind and scenario under
`dev/certification`. It returns success when every required cell is certified.
Regenerate the compatibility table with `render` after recording the results.

The evidence JSON has a `site_fingerprint` field containing a SHA-256 digest and a
`cells` object keyed by generator kind. The record step takes the
source hash itself, at the run, and stamps `evidence.runBy: roundtrip.py` and
`evidence.sourceHashAt: run`; `check` reports a record without them as
`imported (not certified)` and fails. The evidence JSON also has `runBy` (`roundtrip.py`).
Each cell supplies the `scenario`, an `items` list of names from the packages, an `installed` boolean,
and a `readback` summary. Use generic artifact names and keep site identifiers out
of evidence. Set `runtime` to the result of an executed case when available. For
Classic UI, supply runtime evidence only after an `.act` case renders the page.

Scenarios are `create`, `modify`, `replace`, `localise` and `complex`. A `complex` scenario
carries the matching `shape` field for the following kinds. Use
`roundtrip.py --scenario complex --kinds page-freedom,process,rule` to build and compare all three.

| Kind | Shape | Artifact to send and read back |
| --- | --- | --- |
| rule | `replacing-rule-patch` | A replacing rule layer that patches a rule defined in a lower layer |
| page-freedom | `shared-cell` | A page containing two distinct inserts at the same grid coordinates |
| process | `script-task` | A process with a script task and its script body |

The records of the 8.3.2 baseline come from `roundtrip.py` runs; the hash is the source at the run.
