#!/usr/bin/env bash
# One turn of a standing reviewer: ./run.sh <architect|mathematician|mathematician-stand-in> <task file>
# The first turn starts the conversation and gives it its role; every later one continues it. The id is in dev/agents/reviewers/<role>.id:
# delete it to begin a new conversation, which goes on from the reviewer's notes.
set -u
here="$(cd "$(dirname "$0")" && pwd)"; kit="$(cd "$here/../../.." && pwd)"
role="${1:?role}"; task="$(cygpath -w "$(cd "$(dirname "${2:?task file}")" && pwd)/$(basename "$2")")"
[ -f "$task" ] || { echo "no task file $task"; exit 2; }
case "$role" in architect) brief=ARCHITECT.md ;; mathematician|mathematician-stand-in) brief=MATHEMATICIAN.md ;; *) echo "no role $role"; exit 2 ;; esac
state="$kit/dev/agents/reviewers"; mkdir -p "$state"; idfile="$state/$role.id"; log="$state/$role.log"
id="$(cat "$idfile" 2>/dev/null)"
turn="Your next task is the file $task. Read it and the code it names again, do it, write your review where it says and bring your notes up to date. Then answer with the verdict and one line per finding."
[ -n "$id" ] || turn="Read $(cygpath -w "$here/$brief"): it is your role in this conversation, for this task and all later ones. $turn"
code() { (cd "$kit" && git status --porcelain; git ls-files -m -o --exclude-standard | sort | xargs -r -d '\n' sha256sum; git rev-parse HEAD) 2>/dev/null | sha256sum; }  # dev/ is ignored by git
before="$(code)"; cd "$kit" || exit 1
case "$role" in
architect|mathematician-stand-in)  # the stand-in: Fable with the mathematician's role, in a conversation of its own
  claude="$(command -v claude || ls -d "$HOME"/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe | sort -V | tail -1)"
  new=""; [ -n "$id" ] || { new=1; id="$(python -c 'import uuid; print(uuid.uuid4())')"; }
  "$claude" -p "$turn" --model claude-fable-5-2 $([ -n "$new" ] && echo --session-id "$id" || echo --resume "$id") --strict-mcp-config --permission-mode acceptEdits \
    --allowedTools Read Grep Glob Bash Write Edit --disallowedTools "Bash(git add:*)" "Bash(git commit:*)" "Bash(git push:*)" "Bash(git checkout:*)" "Bash(git stash:*)" "Bash(git reset:*)" < /dev/null > "$log" 2>&1
  done=$? ;;
mathematician)
  codex="$(command -v codex || ls -d "$HOME"/.vscode/extensions/openai.chatgpt-*/bin/windows-x86_64/codex.exe | sort -V | tail -1)"
  "$codex" exec $([ -n "$id" ] && echo resume "$id") --skip-git-repo-check -m gpt-6.3-astra --effort high -c sandbox_mode=workspace-write "$turn" < /dev/null > "$log" 2>&1
  done=$?; id="${id:-$(sed -n 's/^session id: //p' "$log" | head -1)}" ;;
esac
tail -40 "$log"
[ "$done" = 0 ] && [ -n "$id" ] && echo "$id" > "$idfile"
[ -n "$id" ] || echo "WARNING: no conversation id found in $log; the next turn starts a new conversation"
[ "$before" = "$(code)" ] && echo "code unchanged" || echo "WARNING: something outside dev/ changed during the review"
exit "$done"
