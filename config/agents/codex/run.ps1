# Run one card with Codex headless: .\run.ps1 <card path> [-Model <name>]. The log lands in dev\agents\codex\workspace\<card>.log.
param(
    [Parameter(Mandatory = $true)][string]$Card,
    [string]$Model
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot                     # config/agents/
$kit = Split-Path -Parent (Split-Path -Parent $root)        # the kit root
$cardPath = (Resolve-Path -LiteralPath $Card).ProviderPath
$codex = Get-Command codex -ErrorAction SilentlyContinue
if ($codex) { $codex = $codex.Source } else {
    $codex = Get-ChildItem "$env:USERPROFILE\.vscode\extensions\openai.chatgpt-*\bin\windows-x86_64\codex.exe" | Select-Object -Last 1 -ExpandProperty FullName
}
$prompt = "Read $root\EXECUTOR.md and $PSScriptRoot\BRIEF.md first. Then take the card at ${cardPath}: set its Status to doing, do what it says, run its Checks, write the ## Report at the end of the card, stop. Never run a git command that writes (commit, branch, checkout, push, stash, reset)."
$log = Join-Path "$kit\dev\agents\codex\workspace" ([System.IO.Path]::GetFileNameWithoutExtension($cardPath) + ".log")
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
$args = @("exec", "-C", "`"$kit`"", "--skip-git-repo-check", "-s", "workspace-write", "-o", "`"$log.last.md`"")
if ($Model) { $args += @("-m", $Model) }
$args += "`"$prompt`""
"codex $($args[0..($args.Count-2)] -join ' ') <prompt>  -> $log"
# Start-Process: PowerShell 5.1 turns a native stderr line into a terminating error under 2>&1; codex prints its progress there.
$p = Start-Process -FilePath $codex -ArgumentList $args -NoNewWindow -Wait -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
Get-Content $log -Tail 20
"exit $($p.ExitCode)"
