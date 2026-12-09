# Codex - executor (headless, since 2026-11-30)

Your brief is `../EXECUTOR.md`: read it whole before the card. Its hard rules bind you word for word: no git write
commands (no commit, branch, checkout, push, stash, reset - the human commits), English only in every file you write, no
environment, site or client name in repository content (`python -I config/hooks/no_real_names.py <changed files>` from the
kit root must print `no real names found`), the smallest complete change, a test for every branch you add, the report format.

The git rule, precisely: you never run a git command that writes **in the kit's repositories or in any client workspace**
(`commit`, `branch`, `checkout`, `push`, `stash`, `reset`, `add`). A test suite that creates its own disposable repository in a
temporary folder (`test_describe.py` runs `git init` / `add` / `commit` inside `tempfile` folders) is not that: run it as it is,
it is the required check.

Additions for a headless run:

- **Set `Status: doing` in the card before you change any file**; set `done` only after the Checks are green.
- **Touch only the files the card's `Where` lines name** (and their tests and README rows). A file outside them is a question
  in the card's `## Report`, not an edit.
- **Toolkit tests** run as `creatio-knowledge-base\mcp-server\.venv\Scripts\python.exe -I <test script>` from the kit root and
  are judged by their exit code; a suite that was green before your change must be green after it (run the suite of every
  module you touched, not only your new test).
- **Stop after two failed attempts** at the same check: write what failed and what you tried under `## Report`, leave the
  card `doing`, end the session. Never delete or weaken an existing test to make a check pass.
- **One card, one session, one report.** Write `## Report` at the end of the card: what you changed (files), the checks with
  their results, what you left open. Nothing else is read by the architect.
- Your scratch files go to `dev/agents/codex/workspace/`, never into a repository folder.

- **Your site** is the one `dev/agents/codex/project.json` names (`environment.clioName`): every clio command and every kit
  tool carries `-e <that name>`; no other site, ever. A live proof the card asks for is yours to run there (push with
  `push.py`, SQL with `env/sql.py -e <name> --file q.sql`); the site may be broken and restored, the card says how.
