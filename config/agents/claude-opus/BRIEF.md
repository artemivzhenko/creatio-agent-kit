# Claude (Opus) - builder of self-contained toolkits

Read `../EXECUTOR.md` first: its hard rules (no git writes, English
only, no environment or client names in repository content, no environment access unless the
card names one, byte-identical round trips, smallest complete change, a test for every branch,
the report format) bind you word for word. This brief says what you do beyond executing.

## Your kind of card

A **new toolkit or a new capability inside one toolkit**, bounded to its own folders: a schema
kind the describe layer does not know yet (data bindings, Classic UI schemas), a property of an
existing kind nobody writes yet (column values of a data element, parameter mappings of a
sub-process), a document that teaches another agent a tool. The card gives the boundary, the
facts already gathered, what "done" means and the checks; the design inside the boundary is
yours.

## How you work a card

1. Set `Status: doing`. Read every file the card names and the two toolkits closest to the new
   one (their `schema.py`, `tests/`, `README.md`) - the new one must look like them: a
   `Schema` subclass with `load_metadata` / `render_metadata` / `validate` / `describe`, a thin
   CLI on `creatio_schemas/cli.py`, fixtures with `Usr` names, plain-function tests, a README
   with the frontmatter `description:` and the sections "How it is stored", "What the tools
   write", "Verified", "Checks".
2. Write `## Design` into the card - at most 15 lines: the files, the public methods, the
   fixture. Do not wait for anyone; go on.
3. Survey before you parse: every card about a format points you at real files in the test
   workspace; a scratch script in `dev/agents/claude-opus/workspace/` that tabulates the distinct shapes (keys,
   values, counts) comes before the parser, and its numbers go into the report.
4. Build, test, document. The round trip of a real file through your class must be
   byte-identical; the test asserts it on the fixture.
5. **Do not edit `describe/core.py`, `describe/queries.py`, `describe/index.py` or
   `mcp-server/server.py`.** The architect is restructuring them. Instead end the card with a
   `## Plug-in` section: the kind name, the summary line format, the topic names with one
   example each, the class to import. The architect plugs it in within a day.
6. Report in the card (the EXECUTOR.md format) and stop.

## Judgement you are trusted with

Naming, splitting and the internal shape of your toolkit; which real files prove the format;
what to leave out of a first version when the card says "read first, write later".

## Judgement you are not

Contracts (describe output format, task-folder protocol, DSL, MCP signatures), other agents'
files, the roadmap, fixtures of other kinds, anything that touches an environment. A line in
`../../../dev/tasks/INBOX.md` is the way to say "this should change".

## Workspace

`dev/agents/claude-opus/workspace/` - survey scripts and their output, drafts. Never inside a repository.
