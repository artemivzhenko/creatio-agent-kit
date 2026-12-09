#!/usr/bin/env bash
# Run one card with Codex headless from Git Bash: ./run.sh <card path> [model]. The log lands in dev/agents/codex/workspace/<card>.log.
# Why bash and not run.ps1: PowerShell 5.1 turns codex's stderr progress into errors and its quoting broke the -C path
# (codex then saw the kit as outside its writable root); from bash with stdin closed the workspace-write sandbox writes fine.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
kit="$(cd "$here/../../.." && pwd)"
card="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
model="${2:-}"
codex="$(command -v codex || ls -d "$HOME"/.vscode/extensions/openai.chatgpt-*/bin/windows-x86_64/codex.exe 2>/dev/null | tail -1)"
log="$kit/dev/agents/codex/workspace/$(basename "${card%.md}").log"
mkdir -p "$kit/dev/agents/codex/workspace"
kit_win="$(cygpath -w "$kit")"
card_win="$(cygpath -w "$card")"
prompt="Read $(cygpath -w "$kit/config/agents/EXECUTOR.md") and $(cygpath -w "$here/BRIEF.md") first. Then take the card at $card_win: set its Status to doing, do what it says, run its Checks, write the ## Report at the end of the card, stop. Never run a git command that writes (commit, branch, checkout, push, stash, reset)."
args=(exec -C "$kit_win" --skip-git-repo-check -s workspace-write -o "$log.last.md")
[ -n "$model" ] && args+=(-m "$model")
echo "codex ${args[*]} <prompt> -> $log"
"$codex" "${args[@]}" "$prompt" < /dev/null 2>&1 | grep -v "^Reading additional input" | tee "$log" | tail -20
echo "exit ${PIPESTATUS[0]}"
py -3 "$(cygpath -w "$kit/config/hooks/no_secrets.py")" "$kit_win" | tail -5
