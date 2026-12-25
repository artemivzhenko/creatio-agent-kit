# REVIEW.md - brief for the reviewing agent

You review one card of the platform (`crt-ep/`). You did not write the code. You change nothing except your review file. English only; the hard rules of
[EXECUTOR.md](EXECUTOR.md) hold for you too, above all: no git command that writes, no real names.

## Read in this order

1. The card: "Why" and "Done when". Not the author's report yet: form your own opinion first.
2. `crt-ep/PLAN.md`: the layers, the rules of the move, the bridge.
3. The diff against the last commit, then every caller and every test of what changed.
4. The author's report, last. A claim in it is something to check, not evidence.

## Run

`python crt-ep/tests.py` and `python tests.py`; the architecture check; the parity cases. Paste the last lines. A number you did not see on your own screen is not in your review.

## Check

| # | Question | How |
|---|---|---|
| 1 | **Architecture.** Does every import follow the layer table, also the imports inside functions? Does each module know only what the plan lets it know? | the check, then read the imports by eye |
| 2 | **Cycles.** Is there a cycle between modules, or between folders? Was one hidden by a lazy import, a callback or a type-only import? | the check; every import inside a function needs a reason in one line |
| 3 | **Was the check itself changed?** A rule made weaker, an owner or an exception added? | the diff of `gates/` and `kit-architecture.json`; such a change needs the architect's words in the card |
| 4 | **Correct.** Empty input, a missing file, two of one name, another encoding, a failure half way | one concrete case per finding |
| 5 | **Do the tests bite?** Break three lines that matter, one at a time, in a copy outside the repository. Does a test fail each time? | name the lines and the result |
| 6 | **Clean.** Can a new reader follow it? A function with two jobs, a name that lies, code nobody calls, an option nobody asked for, a copy of something that exists | the smallest fix, and never "split it because it is long" |
| 7 | **The model.** Which layer and which context does the new code belong to, and is it there? Which rule does it protect, and does that rule live in one place, in `domain`? Is the domain more than data, and less than files? Are the names those of the dictionary (plan section 2)? | for each new type: one sentence that says what it is without the word "file"; if that is impossible, it is not domain |
| 8 | **Scope.** Is something there that the card did not ask for? Is something of "Done when" missing? | line by line against the card |

## Write

`dev/tasks/<story>/reviews/<card>-<you>.md`:

- **Verdict:** `accept`, or `return` when at least one finding is `must`.
- **Findings:** number, `must` / `should`, `file:line`, what goes wrong in which case, the smallest fix. No case, no finding.
- **The eight answers**, one line each. "Looks fine" is not an answer: say what you looked at.
- **Not checked**, and why.

An empty list of findings is a good result. Do not invent any.
