# Run one card with the Gemini CLI headless: .\run.ps1 <card path> [-Model <name>]. Needs GEMINI_API_KEY in the environment
# (the Code Assist login of an individual account is refused by the CLI). The log lands in dev\agents\gemini\workspace\<card>.log.
param(
    [Parameter(Mandatory = $true)][string]$Card,
    [string]$Model
)
$ErrorActionPreference = "Stop"
if (-not $env:GEMINI_API_KEY) { Write-Error "GEMINI_API_KEY is not set (an AI Studio key); the CLI refuses the individual Code Assist login"; exit 1 }
$root = Split-Path -Parent $PSScriptRoot                     # config/agents/
$kit = Split-Path -Parent (Split-Path -Parent $root)        # the kit root
$cardPath = (Resolve-Path -LiteralPath $Card).ProviderPath
$prompt = "Read $root\EXECUTOR.md and $PSScriptRoot\BRIEF.md first. Then take the card at ${cardPath}: set its Status to doing, do what it says, run its Checks, write the ## Report at the end of the card, stop. Never run a git command that writes (commit, branch, checkout, push, stash, reset)."
$log = Join-Path "$kit\dev\agents\gemini\workspace" ([System.IO.Path]::GetFileNameWithoutExtension($cardPath) + ".log")
New-Item -ItemType Directory -Force (Split-Path $log) | Out-Null
$env:GEMINI_CLI_TRUST_WORKSPACE = "true"
Push-Location $kit
try {
    $args = @("-p", $prompt, "--approval-mode", "yolo")
    if (-not $Model) { $Model = "gemini-3.8-flash" }  # 2026-12-01: the 2.5 models are closed to new keys; 3.1-pro needs a paid tier
    $args += @("-m", $Model)
    "gemini --approval-mode yolo <prompt>  -> $log"
    & gemini @args 2>&1 | Tee-Object -FilePath $log
    "exit $LASTEXITCODE"
} finally { Pop-Location }
