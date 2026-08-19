<#
.SYNOPSIS
    Sets up the Open-TTS virtual environment (Windows).

.DESCRIPTION
    Creates app\.venv, installs PyTorch from the CUDA-specific index, then the
    rest of the dependencies, and seeds app\config.json from the example.

.PARAMETER Cuda
    CUDA build of PyTorch to install: cu128 (default, RTX 40/50 series),
    cu126, cu121, or 'cpu' for a GPU-less install.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1
    powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Cuda cpu
#>
[CmdletBinding()]
param(
    [ValidateSet('cu128', 'cu126', 'cu121', 'cpu')]
    [string]$Cuda = 'cu128'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root 'app\.venv'
$py = Join-Path $venv 'Scripts\python.exe'

Write-Host '== Open-TTS setup ==' -ForegroundColor Cyan

# --- 1. interpreter -------------------------------------------------------
$launcher = Get-Command py -ErrorAction SilentlyContinue
if ($launcher) {
    $base = 'py'; $baseArgs = @('-3.11')
} else {
    $base = 'python'; $baseArgs = @()
}
$version = & $base @baseArgs -c 'import sys; print("%d.%d" % sys.version_info[:2])'
Write-Host "Python $version"
if ($version -notmatch '^3\.(10|11|12)$') {
    Write-Warning "Python 3.11 is recommended; $version may not have wheels for every dependency."
}

# --- 2. virtual environment ----------------------------------------------
if (Test-Path $py) {
    Write-Host "Reusing existing venv: $venv"
} else {
    Write-Host "Creating venv: $venv"
    & $base @baseArgs -m venv $venv
}
& $py -m pip install --upgrade pip --quiet

# --- 3. PyTorch (separate index) -----------------------------------------
if ($Cuda -eq 'cpu') {
    Write-Host 'Installing PyTorch (CPU build)...' -ForegroundColor Cyan
    & $py -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
} else {
    Write-Host "Installing PyTorch ($Cuda)... this downloads ~2.5 GB" -ForegroundColor Cyan
    & $py -m pip install torch torchaudio --index-url "https://download.pytorch.org/whl/$Cuda"
}

# --- 4. everything else ---------------------------------------------------
Write-Host 'Installing Open-TTS dependencies...' -ForegroundColor Cyan
& $py -m pip install -r (Join-Path $root 'requirements.txt')

# --- 5. config ------------------------------------------------------------
$config = Join-Path $root 'app\config.json'
if (-not (Test-Path $config)) {
    Copy-Item (Join-Path $root 'app\config.example.json') $config
    Write-Host "Created app\config.json (your local settings, git-ignored)."
}
New-Item -ItemType Directory -Force -Path (Join-Path $root 'voices') | Out-Null

# --- 6. smoke check -------------------------------------------------------
Write-Host ''
& $py -c "import torch; print('torch', torch.__version__, '| CUDA available:', torch.cuda.is_available())"
& $py -c "import sounddevice, keyboard, pystray, PIL, win32clipboard; print('Windows integration OK')"

Write-Host ''
Write-Host 'Done.' -ForegroundColor Green
Write-Host 'Next:'
Write-Host '  1. powershell -ExecutionPolicy Bypass -File scripts\create_shortcut.ps1'
Write-Host '  2. Double-click the Open-TTS shortcut on your desktop'
Write-Host '  3. Select text anywhere, press Ctrl+Alt+J'
Write-Host ''
Write-Host 'The first launch downloads the model (~3 GB) into your Hugging Face cache.'
