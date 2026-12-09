[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$SeriesRoot,
    [Parameter(Mandatory = $true)]
    [string]$SeriesId,
    [int]$Port = 8000,
    [string]$Token
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$SeriesPath = (Resolve-Path $SeriesRoot).Path

if (-not (Test-Path (Join-Path $SeriesPath "series.json") -PathType Leaf)) {
    throw "SeriesRoot must be an existing CelStudio Series directory containing series.json."
}
if ([string]::IsNullOrWhiteSpace($SeriesId)) {
    throw "SeriesId must not be blank."
}
if ($Port -lt 1 -or $Port -gt 65535) {
    throw "Port must be between 1 and 65535."
}

$Py = Get-Command py -ErrorAction SilentlyContinue
if ($Py) {
    $PythonCommand = "py"
    $PythonPrefix = @("-3.11")
    & $PythonCommand @PythonPrefix --version
} else {
    $PythonCommand = "python"
    $PythonPrefix = @()
    $PythonVersion = & $PythonCommand -c "import sys; print(f\u0027{sys.version_info.major}.{sys.version_info.minor}\u0027)"
    if ($LASTEXITCODE -ne 0) { throw "Python 3.11+ is required. Install Python and retry." }
    $VersionParts = $PythonVersion.Trim().Split(".")
    if ([int]$VersionParts[0] -lt 3 -or ([int]$VersionParts[0] -eq 3 -and [int]$VersionParts[1] -lt 11)) {
        throw "Python 3.11+ is required; found $PythonVersion."
    }
}

$Venv = Join-Path $RepoRoot ".venv"
if (-not (Test-Path (Join-Path $Venv "Scripts/python.exe"))) {
    & $PythonCommand @PythonPrefix -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python virtual environment." }
}
$VenvPython = Join-Path $Venv "Scripts/python.exe"

$Node = Get-Command npm -ErrorAction SilentlyContinue
if (-not $Node) { throw "Node.js 22+ and npm are required. Install Node.js, then retry." }
$Git = Get-Command git -ErrorAction SilentlyContinue
if (-not $Git) { throw "Git is required to provision the pinned CelStudio runtime." }
$FFmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $FFmpeg) { throw "FFmpeg is required for native MP4 export. Install FFmpeg and ensure ffmpeg.exe is on PATH." }

Write-Host "Installing CineStage backend..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Python package installer failed." }
& $VenvPython -m pip install -e (Join-Path $RepoRoot "backend")
if ($LASTEXITCODE -ne 0) { throw "CineStage backend installation failed." }

$RuntimeRoot = Join-Path $env:LOCALAPPDATA "CineStage\Runtime"
$Upstream = Join-Path $RuntimeRoot "celstudio"
$Patched = Join-Path $RuntimeRoot "celstudio-cinestage"
New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null
Write-Host "Provisioning the pinned CelStudio runtime..."
& $VenvPython (Join-Path $RepoRoot "scripts/bootstrap_celstudio.py") --checkout-dir $Upstream --patched-dir $Patched
if ($LASTEXITCODE -ne 0) { throw "CelStudio runtime provisioning failed." }
$env:PYTHONPATH = "$Patched$([IO.Path]::PathSeparator)$env:PYTHONPATH"

Write-Host "Building CineStage frontend..."
Push-Location (Join-Path $RepoRoot "frontend")
try {
    & npm install --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend production build failed." }
} finally {
    Pop-Location
}

if ([string]::IsNullOrWhiteSpace($Token)) {
    $Token = (& $VenvPython -c "import secrets; print(secrets.token_urlsafe(48))").Trim()
    if ($LASTEXITCODE -ne 0 -or $Token.Length -lt 32) { throw "Could not generate a local access token." }
    Write-Host ""
    Write-Host "Your local CineStage access token (copy it into the editor connection panel):" -ForegroundColor Yellow
    Write-Host $Token -ForegroundColor Yellow
    Write-Host "Keep this token private. It is valid for this launch only." -ForegroundColor Yellow
}

$env:CINESTAGE_DESKTOP_SERIES_ROOT = $SeriesPath
$env:CINESTAGE_DESKTOP_SERIES_ID = $SeriesId
$env:CINESTAGE_DESKTOP_TOKEN = $Token
$env:CINESTAGE_DESKTOP_PORT = "$Port"

Write-Host ""
Write-Host "Starting CineStage at http://127.0.0.1:$Port"
Write-Host "Press Ctrl+C to stop the local runtime."
& (Join-Path $Venv "Scripts/cinestage-desktop.exe")
