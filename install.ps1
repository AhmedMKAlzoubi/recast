# Recast installer. One line from PowerShell:
#   irm https://raw.githubusercontent.com/AhmedMKAlzoubi/convertr/main/install.ps1 | iex
# or, from a local checkout:  .\install.ps1 -Source C:\path\to\checkout
param(
    [string]$Source = "git+https://github.com/AhmedMKAlzoubi/convertr",
    [ValidateSet("ask", "yes", "no")] [string]$Shortcut = "ask"
)
$ErrorActionPreference = "Stop"

if (Get-Process recast, convertr -ErrorAction SilentlyContinue) {
    throw "Recast is running. Close its window, then run the installer again."
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv (the Python package manager Recast is installed with)..."
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

# The app used to be called convertr: remove that install and its shortcut.
$programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
if ((uv tool list 2>$null) -match '^convertr ') {
    Write-Host "Removing the old convertr install (Recast replaces it)..."
    uv tool uninstall convertr 2>$null | Out-Null
}
Remove-Item (Join-Path $programs "convertr.lnk") -ErrorAction SilentlyContinue

# NVIDIA GPU: let uv pick the matching CUDA build of PyTorch. Otherwise the smaller CPU build.
$backend = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { "auto" } else { "cpu" }
Write-Host "Installing Recast (PyTorch backend: $backend). The first install downloads a few GB..."
uv tool install --python 3.12 --torch-backend $backend --force $Source
if ($LASTEXITCODE -ne 0) { throw "Recast install failed (uv exit code $LASTEXITCODE)" }

if ($Shortcut -eq "ask") {
    $Shortcut = if ((Read-Host "Create a Start Menu shortcut? [Y/n]") -match '^[nN]') { "no" } else { "yes" }
}
if ($Shortcut -eq "yes") {
    $exe = Join-Path (uv tool dir --bin) "recast.exe"
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $programs "Recast.lnk"))
    $s.TargetPath = $exe
    $ico = Join-Path (uv tool dir) "recast\Lib\site-packages\recast\ui\recast.ico"
    if (Test-Path $ico) { $s.IconLocation = $ico }
    $s.Save()
    Write-Host "Start Menu shortcut created."
}
Write-Host "Done. Open Recast from the Start Menu, or run: recast"
