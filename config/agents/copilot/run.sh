#!/usr/bin/env bash
# Run one card with the GitHub Copilot CLI headless: ./run.sh <card> [model]. The log lands in dev/agents/copilot/workspace/<card>.log.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
kit="$(cd "$here/../../.." && pwd)"
card="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
model="${2:-claude-sonnet-5.5}"  # the human (2026-12-01): the strongest model this Copilot account serves (fable and opus ids answer "not available"); auto = Fusion
log="$kit/dev/agents/copilot/workspace/$(basename "${card%.md}").log"
mkdir -p "$kit/dev/agents/copilot/workspace"
kit_win="$(cygpath -w "$kit")"; card_win="$(cygpath -w "$card")"
prompt="Read $(cygpath -w "$kit/config/agents/EXECUTOR.md") and $(cygpath -w "$here/BRIEF.md") first. Then take the card at $card_win: set its Status to doing, do what it says, run its Checks, write the ## Report at the end of the card, stop. Never run a git command that writes (commit, branch, checkout, push, stash, reset, add)."
args=(-p "$prompt" --allow-all-tools --add-dir "$kit_win")
[ -n "$model" ] && args+=(--model "$model")
echo "copilot ${args[*]:1} -> $log"
(cd "$kit" && copilot "${args[@]}" < /dev/null 2>&1) | tee "$log" | tail -20
echo "exit ${PIPESTATUS[0]}"
py -3 "$(cygpath -w "$kit/config/hooks/no_secrets.py")" "$kit_win" | tail -5
