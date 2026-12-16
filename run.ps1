<#
.SYNOPSIS
  Edit a folder of clips + instructions into a directed vertical reel (<job>\out\reel.mp4).

.DESCRIPTION
  Perception (transcript, face track, screen activity, OCR) -> a director plan written by Claude -> a frame-exact
  Remotion render -> automatic checks + Claude critic -> revised plan, for -Passes rounds.

.EXAMPLE
  ./run.ps1 jobs\my-video                        # Claude directs and critiques (needs `claude` signed in)
  ./run.ps1 jobs\my-video -Plan jobs\my-video\plan.json   # render a plan you (or an agent) wrote
  ./run.ps1 jobs\my-video -NoLLM                 # perception + brief only: writes out\director\brief.md, then stops
  ./run.ps1 jobs\my-video -Auto                  # the built-in automatic director (no Claude needed)
  ./run.ps1 jobs\my-video -Preview               # half-resolution render, for quick looks
  ./run.ps1 jobs\my-video -Format landscape      # 16:9 for YouTube (default: from the instructions, else 9:16)
  ./run.ps1 jobs\my-video -Blur                  # soften the room behind the speaker
  ./run.ps1 -Sample react-usestate               # generate a synthetic test job (see testgen\scenarios.py; "all" for every one)
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)][string]$Job,
    [string]$Plan,
    [switch]$NoLLM,
    [switch]$Auto,
    [int]$Passes = -1,
    [string]$Model,
    [switch]$Preview,
    [ValidateSet('portrait', 'landscape')][string]$Format,
    [switch]$Blur,
    [string]$Sample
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
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js 18+ is needed for the renderer: winget install OpenJS.NodeJS.LTS' }

$req = Join-Path $Root 'requirements.txt'
$stamp = Join-Path $Venv ('.req-' + (Get-FileHash $req).Hash.Substring(0, 12))
if (-not (Test-Path $stamp)) {
    Write-Host '==> Setting up Python environment (first run downloads a few hundred MB)'
    if (-not (Test-Path $Py)) { python -m venv $Venv; if ($LASTEXITCODE) { throw 'python -m venv failed (need Python 3.10+)' } }
    & $Py -m pip install --quiet --upgrade pip
    & $Py -m pip install --quiet -r $req
    if ($LASTEXITCODE) { throw 'pip install failed' }
    # GPU transcription: cuBLAS only, and only if no CUDA 12 toolkit already has it (saves ~740 MB when one does)
    $hasGpu = [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
    $hasCublas = [bool]($env:PATH -split ';' | Where-Object { $_ -and (Test-Path (Join-Path $_ 'cublas64_12.dll')) })
    if ($hasGpu -and -not $hasCublas) {
        & $Py -m pip install --quiet -r (Join-Path $Root 'requirements-gpu.txt')
    }
    New-Item -ItemType File -Force $stamp | Out-Null
}

$renderer = Join-Path $Root 'renderer'
if (-not (Test-Path (Join-Path $renderer 'node_modules'))) {
    Write-Host '==> Installing the Remotion renderer (npm ci)'
    Push-Location $renderer; try { npm ci --no-audit --no-fund; if ($LASTEXITCODE) { throw 'npm ci failed' } } finally { Pop-Location }
}

function Get-Model([string]$Url, [string]$Dest) {
    if (Test-Path $Dest) { return }
    New-Item -ItemType Directory -Force (Split-Path $Dest) | Out-Null
    Write-Host "==> Downloading $(Split-Path $Dest -Leaf)"
    Invoke-WebRequest -Uri $Url -OutFile "$Dest.part"
    Move-Item "$Dest.part" $Dest
}
Get-Model 'https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx' `
    (Join-Path $Root '.cache\models\face_detection_yunet_2023mar.onnx')

if ($Sample) {
    Get-Model 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx' (Join-Path $Root '.cache\kokoro\kokoro-v1.0.onnx')
    Get-Model 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin' (Join-Path $Root '.cache\kokoro\voices-v1.0.bin')
    & $Py (Join-Path $Root 'testgen\make.py') $Sample
    exit $LASTEXITCODE
}
if (-not $Job) { Get-Help $PSCommandPath -Examples; exit 1 }

$cmd = @((Join-Path $Root 'reel.py'), $Job)
if ($Plan) { $cmd += @('--plan', $Plan) }
if ($NoLLM) { $cmd += '--no-llm' }
if ($Auto) { $cmd += '--auto' }
if ($Passes -ge 0) { $cmd += @('--passes', $Passes) }
if ($Model) { $cmd += @('--model', $Model) }
if ($Preview) { $cmd += '--preview' }
if ($Format) { $cmd += @('--format', $Format) }
if ($Blur) { $cmd += '--blur' }
& $Py @cmd
exit $LASTEXITCODE
