# config/

What the kit runs with, besides the toolkits and the servers. Nothing here names a client, a site or a task.

| Path | What | How it is used |
|---|---|---|
| `hooks/no_real_names.py` | denies a Write or Edit that carries a listed name; checks files from the command line (`python config/hooks/no_real_names.py <paths>`: `path:line: <match>`, exit 1 on a hit, exit 2 without the list) | a Claude Code `PreToolUse` hook (`claude-settings.example.json`); every executor runs it over the files it changed; `tests.py` and the CI run it over the tree |
| `hooks/no_secrets.py` | flags a credential shape (a private key, a well-known token, a JWT, a basic-auth URL, a real-looking password value); prints `path:line: kind`, never the value | `precommit_check`, `ci-cd/pipeline.py`, the review of a package, `tests.py` |
| `hooks/describe_first.py` | denies a raw Read or Grep of a package schema file with the describe call that answers instead | a Claude Code `PreToolUse` hook on Read and Grep |
| `hooks/test_*.py` | the hooks' tests, plain scripts | `python config/hooks/test_no_real_names.py` ... (also run by `tests.py`) |
| `claude-settings.example.json` | the `hooks` block that registers the two hooks | copy it into the kit's `.claude/settings.local.json` (personal, not committed) |
| `switch_tools.py` | rewrites the tool names in the skills between the `families` and `flat` tool lists (`--check` says which one they name) | after changing `mcp-server/families.py` |
| `agents/EXECUTOR.md` | the rulebook every implementing agent reads first: how a card is taken, the hard rules, where things are, the report format | named in every runner's prompt |
| `agents/<agent>/BRIEF.md` | what that agent does beyond executing | named in its runner's prompt |
| `agents/<agent>/run.sh`, `run.ps1` | runs one card headless with that vendor's CLI (`config/agents/codex/run.sh dev/tasks/<story>/<card>.md`), logs under `dev/agents/<agent>/workspace/`, ends with the secrets hook over the kit | from Git Bash (`run.sh`) or PowerShell (`run.ps1`) |

The private name list is `.private/real-names.txt` in a folder above the kit, or the path in `NO_REAL_NAMES_FILE`: one regular
expression per line, `#` for a comment. It is never inside a repository.

The per-agent files that are personal stay in the gitignored `dev/agents/<agent>/`: `project.json` (the agent's site),
`users.local.json`, the queue and the workspace. The kitchen itself (cards, feedback, measurements) is `dev/`, also gitignored.
