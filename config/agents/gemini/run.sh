#!/usr/bin/env bash
# Run one card with the Antigravity CLI (agy.exe, the Gemini subscription's CLI since 2026-06) headless: ./run.sh <card> [model] [conversation id]. The log lands in dev/agents/gemini/workspace/<card>.log.
# The classic Gemini CLI refuses the individual subscription login; agy signs in with the Google account of the subscription.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
kit="$(cd "$here/../../.." && pwd)"
card="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
model="${2:-gemini-4-neon-high}"  # the human (2026-12-05): Gemini takes complex cards only, on Neon; xhigh by hand for the hardest
agy="$HOME/.gemini/bin/agy.exe"
log="$kit/dev/agents/gemini/workspace/$(basename "${card%.md}").log"
mkdir -p "$kit/dev/agents/gemini/workspace"
kit_win="$(cygpath -w "$kit")"; card_win="$(cygpath -w "$card")"
prompt="Read $(cygpath -w "$kit/config/agents/EXECUTOR.md") and $(cygpath -w "$here/BRIEF.md") first. Then take the card at $card_win: set its Status to doing, do what it says, run its Checks, write the ## Report at the end of the card, stop. Never run a git command that writes (commit, branch, checkout, push, stash, reset, add)."
# --dangerously-skip-permissions: the human (2026-12-05 01:20) - headless runs auto-denied site commands (clio, the kit tools); the
# executor is confined by its brief (its own site only, no git writes) rather than by the CLI's prompts.
args=(-p "$prompt" --add-dir "$kit_win" --dangerously-skip-permissions)
[ -n "$model" ] && args+=(--model "$model")
[ -n "${3:-}" ] && args+=(--conversation "$3")  # the author corrects a card in the conversation it was written in: `agy conversations list`
echo "agy ${args[*]:1} -> $log"
(cd "$kit" && "$agy" "${args[@]}" < /dev/null 2>&1) | tee "$log" | tail -20
echo "exit ${PIPESTATUS[0]}"
py -3 "$(cygpath -w "$kit/config/hooks/no_secrets.py")" "$kit_win" | tail -5
