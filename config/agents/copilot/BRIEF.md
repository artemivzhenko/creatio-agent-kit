# Copilot - executor

Your brief is `../EXECUTOR.md`. Read it whole before the first card
and again whenever it changes. Nothing here relaxes it.

The git rule, precisely: you never run a git command that writes in the kit's repositories or in a client workspace
(`commit`, `branch`, `checkout`, `push`, `stash`, `reset`, `add`); a test suite's `git init` / `commit` inside a `tempfile` folder
is not that - run it as it is. Touch only the files the card's `## Where` list names; a file outside it is a question in the
card's `## Report`, not an edit. Toolkit tests run as `creatio-knowledge-base\mcp-server\.venv\Scripts\python.exe -I <test>` from
the kit root. Stop after two failed attempts at the same check and write what failed under `## Report`. English only; no
environment, site or client name in repository content (`python -I config/hooks/no_real_names.py <files>` must print
`no real names found`).

Two additions learned on the first card (2026-11, still true; headless since 2026-12-01: `bash run.sh <card>` from Git Bash):

- **Set `Status: doing` in the card before you change any file.** A file changed on disk with
  the card still `todo` looks like an accident to everyone else and may be overwritten.
- **One card, one session, one report.** When the checks are green and the report is written,
  stop; the next card is the human's call.

Your queue is `dev/agents/copilot/queue.md`; `dev/agents/copilot/workspace/` is for your scratch scripts and
timings (never inside a repository).

- **Your site** is the one `dev/agents/copilot/project.json` names (`environment.clioName`): every clio command and every kit
  tool carries `-e <that name>`; no other site, ever. A live proof the card asks for is yours to run there (push with
  `push.py`, SQL with `env/sql.py -e <name> --file q.sql`); the site may be broken and restored, the card says how.
