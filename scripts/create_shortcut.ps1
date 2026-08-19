<#
.SYNOPSIS
    Creates the Open-TTS desktop shortcut (start / stop toggle).

.DESCRIPTION
    The shortcut runs the app with pythonw.exe, so no console window appears.
    Launching it while Open-TTS is already running shuts it down instead —
    one button for on and off, which is what makes it Stream Deck friendly.

.PARAMETER Path
    Where to create the shortcut. Defaults to the desktop.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\create_shortcut.ps1
#>
[CmdletBinding()]
param(
    [string]$Path = (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Open-TTS.lnk')
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$appDir = Join-Path $root 'app'
$pythonw = Join-Path $appDir '.venv\Scripts\pythonw.exe'
$script = Join-Path $appDir 'open_tts.pyw'
$icon = Join-Path $appDir 'open_tts.ico'

if (-not (Test-Path $pythonw)) {
    throw "Virtual environment not found. Run scripts\install.ps1 first."
}

$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($Path)
$lnk.TargetPath = $pythonw
$lnk.Arguments = '"' + $script + '"'
$lnk.WorkingDirectory = $appDir
$lnk.IconLocation = $icon
$lnk.Description = 'Open-TTS - read the selected text aloud (press again to quit)'
$lnk.Save()

Write-Host "Shortcut created: $Path" -ForegroundColor Green
Write-Host 'Launch it once to start, launch it again to shut down.'
Write-Host 'Stream Deck: add a "System > Open" action pointing at that .lnk file.'
