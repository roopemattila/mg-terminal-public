# Automatic update of new filings (scheduled task, once a day).
#
#   1. check_new_filings.py  - new 10-K/20-F/40-F from SEC, prepared into the queue
#   2. claude -p (Haiku)     - reads the queued filings into JSON files
#   3. auto_ingest.py        - checker + backup + storage + export
#
# Log: data/reviewed/work/auto_<date>.log. If the Claude usage quota has
# run out, reading fails and the filings stay in the queue for the next run.
#
#   powershell -ExecutionPolicy Bypass -File scripts\auto_update.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\auto_update.ps1 -DryRun

param([switch]$DryRun)

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Python = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = 'python' }
$Log = Join-Path $Root ("data\reviewed\work\auto_{0}.log" -f (Get-Date -Format 'yyyy-MM-dd'))
New-Item -ItemType Directory -Force (Split-Path $Log) | Out-Null

function Write-Log($text) { "$(Get-Date -Format 'HH:mm:ss') $text" | Out-File -Append -Encoding utf8 $Log }

Write-Log '--- automatic update starting'
if ($DryRun) {
    & $Python scripts\check_new_filings.py --dry-run *>&1 | Out-File -Append -Encoding utf8 $Log
    Write-Log '--- dry run done'
    exit 0
}

& $Python scripts\check_new_filings.py *>&1 | Out-File -Append -Encoding utf8 $Log

$Queue = Join-Path $Root 'data\reviewed\work\queue.json'
$Pending = 0
if (Test-Path $Queue) {
    $Pending = @((Get-Content $Queue -Raw -Encoding utf8 | ConvertFrom-Json) | Where-Object { $_.status -eq 'luettava' }).Count
}
Write-Log "in the queue to read: $Pending"

if ($Pending -gt 0) {
    $env:ELECTRON_RUN_AS_NODE = $null
    $Tools = 'Read,Grep,Glob,Write,Bash(python scripts/review_check.py:*),Bash(grep:*),Bash(sed:*),Bash(head:*),Bash(wc:*),Bash(cat data/reviewed/work/*)'
    $Prompt = 'Read docs/app/auto_read.md and do the task described there.'
    & claude -p $Prompt --model haiku --allowedTools $Tools --permission-mode acceptEdits *>&1 |
        Out-File -Append -Encoding utf8 $Log
    Write-Log "claude exited with code $LASTEXITCODE"
    & $Python scripts\auto_ingest.py *>&1 | Out-File -Append -Encoding utf8 $Log
}
Write-Log '--- done'
