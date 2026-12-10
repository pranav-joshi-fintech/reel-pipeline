<#
.SYNOPSIS
  Edit a folder of clips + an instructions .txt/.md into a vertical reel (out\reel.mp4).

.EXAMPLE
  ./run.ps1 jobs\my-video              # plan with Claude, render
  ./run.ps1 jobs\my-video -NoClaude    # defaults only: cut silences, captions, mix
  ./run.ps1 jobs\my-video -Plan jobs\my-video\out\plan.json   # re-render after editing the plan
  ./run.ps1 -Sample                    # generate jobs\sample (facecam + screen recording) to try it
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)][string]$Job,
    [switch]$NoClaude,
    [string]$Model,
    [string]$Plan,
    [switch]$Sample
)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Venv = Join-Path $Root '.venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:PYTHONUNBUFFERED = '1'

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host '==> Installing ffmpeg (winget)'
    winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw 'ffmpeg still not found: open a new terminal and rerun.' }
}

$req = Join-Path $Root 'requirements.txt'
$stamp = Join-Path $Venv ('.req-' + (Get-FileHash $req).Hash.Substring(0, 12))
if (-not (Test-Path $stamp)) {
    Write-Host '==> Setting up Python environment (first run downloads a few hundred MB)'
    if (-not (Test-Path $Py)) { python -m venv $Venv; if ($LASTEXITCODE) { throw 'python -m venv failed (need Python 3.10+)' } }
    & $Py -m pip install --quiet --upgrade pip
    & $Py -m pip install --quiet -r $req
    if ($LASTEXITCODE) { throw 'pip install failed' }
    New-Item -ItemType File -Force $stamp | Out-Null
}

if ($Sample) {
    $Job = Join-Path $Root 'jobs\sample'
    & $Py (Join-Path $Root 'scripts\make_sample.py') $Job
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
if (-not $Job) { Get-Help $PSCommandPath -Examples; exit 1 }

$cmd = @((Join-Path $Root 'reel.py'), $Job)
if ($NoClaude) { $cmd += '--no-claude' }
if ($Model) { $cmd += @('--model', $Model) }
if ($Plan) { $cmd += @('--plan', $Plan) }
& $Py @cmd
exit $LASTEXITCODE
