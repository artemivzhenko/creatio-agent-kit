# Security policy

The kit gives an AI agent tools that read and change a Creatio workspace and, through clio, a live site. A flaw in the
kit is therefore a flaw in what an agent can be made to do with the human's rights. [THREAT-MODEL.md](THREAT-MODEL.md)
names the assets, the actors, the trust boundaries and the controls; this page says how to report a hole in them.

## What to report

- A way to make the kit leak or misuse a credential: the site passwords, tokens or OAuth secrets that live in a local
  `project.json`, in `users.local.json` or in clio's settings; a tool that prints a secret it should keep.
- A way to make a tool write to a site the project does not allow: a bypass of `environment.kind`,
  `environment.mayBreak`, the capability table or the dry run of a writer.
- A tool description, a recipe, a skill, a fact or a tool answer that carries an instruction aimed at the model instead
  of describing the tool or the platform (prompt injection through the kit's own content), including one that passes
  the `tool_defs.py --scan` self-scan.
- A package, a schema file, a workspace index or a site answer that makes a toolkit run code, read or write outside the
  folders and the site it was given.
- A way around the secrets hook (`no_secrets.py`) or the names hook (`no_real_names.py`): a credential or a real name
  that reaches a commit, a card or a published document without a hit.
- A dependency problem the locks do not catch: a package installed outside `requirements.lock`, a lock that does not
  match the code, a script that runs code from an untrusted folder.

Not a vulnerability, report it as an ordinary issue: a site that refuses a call because of its own rights, a failing
test, a missing feature, a wrong fact, a recipe that does not compile.

## Where

Report privately through the repository's **Security** tab on GitHub ("Report a vulnerability", GitHub's private
vulnerability reporting). Only the maintainer reads it. If the tab offers no report form, open a public issue titled
`security contact request` with no details of the flaw; the maintainer answers with a private channel within the time
below. Do not put the steps, the output or a credential into a public issue, a pull request or a discussion.

A report is most useful with:

- the kit commit (`git rev-parse HEAD`) and the output of `py -3 agent_setup.py --doctor`,
- the agent and client in use (Claude Code, Codex, Gemini, Copilot; the model), and the tool families mode,
- the steps, the tool calls and the text the agent read, with every credential and real name replaced,
- what happened and what should have happened.

## Response

| Step | Within |
|---|---|
| Acknowledgement of the report | 7 days |
| First assessment: accepted, not a vulnerability, or more information needed | 14 days |
| A fix on `main`, or a written reason why none is coming | 90 days |
| Public note in the commit message and in `COMPATIBILITY.md`, with credit to the reporter unless they decline | with the fix |

The kit is maintained by one person in their own time; the days above are commitments, not averages. A report that
shows a site credential leaking or a write to a site the project forbids is handled first.

## Supported versions

Only the current `main` branch and the latest release tag on it. Releases are numbered from 1.1.0 (`v<major>.<minor>.<patch>`; `alpha-kit` before them) and none is signed: a clone is trusted
because of where it was cloned from, not because of a signature. Pin the commit you adopt in your own notes, run
`agent_setup.py --doctor` after every pull, and read the diff of `skill/*` and `mcp-server/families.py` the way you read
code: those files are text the model obeys.

## What the kit promises and what it does not

The controls that exist, each with its file, and the ones that do not (signed releases, a dependency audit in CI, a
sandbox for agent-written code, isolation of the credential from the agent, identities for the loop's roles) are listed
in [THREAT-MODEL.md](THREAT-MODEL.md). A report about a missing control is welcome as a design issue, not as a
vulnerability.

## Hardening when you adopt the kit

- Declare `environment.kind` honestly: a production site is never `dev` or `test`; keep `mayBreak` false except on a
  throwaway site.
- Keep `project.json` and `users.local.json` outside every repository; the README section "What is not in the
  repository" lists what stays out. Run the secrets hook before every commit (`precommit_check` does).
- Treat a package of unknown origin, a workspace you did not build and a site answer as hostile input: index them, do
  not run them.
- Review a recipe, a skill or a fact you did not write before the agent reads it.
- Install the two virtual environments from the locks only (`bootstrap.ps1`, `update.ps1`); `--doctor` reports
  `dependencies: locked` or the packages that drifted.

## License

MIT, see [LICENSE](LICENSE). The kit is fully open: the knowledge base, the facts, the rules and the tools are in this
repository under the same license, nothing is kept back.
