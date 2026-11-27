# convertr installer. One line from PowerShell:
#   irm https://raw.githubusercontent.com/AhmedMKAlzoubi/convertr/main/install.ps1 | iex
# or, from a local checkout:  .\install.ps1 -Source C:\path\to\convertr
param(
    [string]$Source = "git+https://github.com/AhmedMKAlzoubi/convertr",
    [ValidateSet("ask", "yes", "no")] [string]$Shortcut = "ask"
)
$ErrorActionPreference = "Stop"

if (Get-Process convertr -ErrorAction SilentlyContinue) {
    throw "convertr is running. Close its window, then run the installer again."
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv (the Python package manager convertr is installed with)..."
    powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

# NVIDIA GPU: let uv pick the matching CUDA build of PyTorch. Otherwise the smaller CPU build.
$backend = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { "auto" } else { "cpu" }
Write-Host "Installing convertr (PyTorch backend: $backend). The first install downloads a few GB..."
uv tool install --python 3.12 --torch-backend $backend --force $Source
if ($LASTEXITCODE -ne 0) { throw "convertr install failed (uv exit code $LASTEXITCODE)" }

if ($Shortcut -eq "ask") {
    $Shortcut = if ((Read-Host "Create a Start Menu shortcut? [Y/n]") -match '^[nN]') { "no" } else { "yes" }
}
if ($Shortcut -eq "yes") {
    $exe = Join-Path (uv tool dir --bin) "convertr.exe"
    $lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\convertr.lnk"
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $s.TargetPath = $exe
    $s.Save()
    Write-Host "Start Menu shortcut created."
}
Write-Host "Done. Open convertr from the Start Menu, or run: convertr"
