# Recast installer. One line from PowerShell:
#   irm https://raw.githubusercontent.com/AhmedMKAlzoubi/recast/main/install.ps1 | iex
# or, from a local checkout:  .\install.ps1 -Source C:\path\to\checkout
param(
    [string]$Source = "git+https://github.com/AhmedMKAlzoubi/recast",
    [ValidateSet("ask", "yes", "no")] [string]$Shortcut = "ask",
    [ValidateSet("ask", "yes", "no")] [string]$Claude = "ask",
    [ValidateSet("ask", "yes", "no")] [string]$Menu = "ask"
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
# uv prints notes like "No tools installed" on stderr, which Windows PowerShell 5.1 turns into a fatal error under Stop.
$tools = & { $ErrorActionPreference = "Continue"; uv tool list 2>$null }
if ($tools -match '^convertr ') {
    Write-Host "Removing the old convertr install (Recast replaces it)..."
    & { $ErrorActionPreference = "Continue"; uv tool uninstall convertr 2>$null | Out-Null }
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
# Explorer: "Convert with Recast" on files and folders (this user only, no admin rights).
if ($Menu -eq "ask") {
    $Menu = if ((Read-Host "Add 'Convert with Recast' to the right-click menu? [Y/n]") -match '^[nN]') { "no" } else { "yes" }
}
if ($Menu -eq "yes") {
    $exe = Join-Path (uv tool dir --bin) "recast.exe"
    $ico = Join-Path (uv tool dir) "recast\Lib\site-packages\recast\ui\recast.ico"
    foreach ($kind in "*", "Directory") {
        $key = "HKCU:\Software\Classes\$kind\shell\Recast"
        New-Item -Path "$key\command" -Force | Out-Null
        Set-Item -LiteralPath $key -Value "Convert with Recast"
        if (Test-Path $ico) { New-ItemProperty -LiteralPath $key -Name Icon -Value $ico -Force | Out-Null }
        Set-Item -LiteralPath "$key\command" -Value "`"$exe`" `"%1`""
    }
    Write-Host "Right-click menu entry added."
}

# Claude: recast-mcp is a local helper Claude starts itself (a pipe, no network port).
$mcp = Join-Path (uv tool dir --bin) "recast-mcp.exe"
$configs = @(Join-Path $env:APPDATA "Claude") + @(Get-ChildItem (Join-Path $env:LOCALAPPDATA "Packages") -Filter "Claude_*" -Directory -ErrorAction SilentlyContinue |
    ForEach-Object { Join-Path $_.FullName "LocalCache\Roaming\Claude" }) | Where-Object { Test-Path $_ }
if ($configs -and $Claude -eq "ask") {
    $Claude = if ((Read-Host "Let Claude Desktop use Recast to convert files? [Y/n]") -match '^[nN]') { "no" } else { "yes" }
}
if ($configs -and $Claude -eq "yes") {
    foreach ($dir in $configs) {
        $file = Join-Path $dir "claude_desktop_config.json"
        $cfg = if (Test-Path $file) { Copy-Item $file "$file.bak" -Force; Get-Content $file -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
        if (-not $cfg) { $cfg = [pscustomobject]@{} }
        if (-not $cfg.PSObject.Properties["mcpServers"]) { $cfg | Add-Member mcpServers ([pscustomobject]@{}) }
        $cfg.mcpServers | Add-Member recast ([pscustomobject]@{ command = $mcp }) -Force
        [IO.File]::WriteAllText($file, ($cfg | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
    }
    Write-Host "Claude Desktop can use Recast after you restart it (your old settings are in claude_desktop_config.json.bak)."
}
Write-Host "For Claude Code, run once:  claude mcp add recast -- `"$mcp`""
Write-Host "Done. Open Recast from the Start Menu, or run: recast"
