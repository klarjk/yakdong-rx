# Installed-build check (003-N9): print why the debugging port may be closed.
#
#   powershell.exe -File diagnose.ps1
#
# Shows the WebView2 browser process command line (did the debugging switch arrive?), the ports it
# listens on, and the port file WebView2 writes when debugging is on.
# Keep this file ASCII: Windows PowerShell 5.1 reads a BOM-less script as ANSI.
$ErrorActionPreference = "Continue"

Write-Output "--- msedgewebview2 browser processes (pid | command line) ---"
$browsers = @(Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" |
    Where-Object { $_.CommandLine -notmatch "--type=" })
foreach ($process in $browsers) {
    Write-Output "$($process.ProcessId) | $($process.CommandLine)"
}

Write-Output "--- listening ports of those processes ---"
foreach ($process in $browsers) {
    Get-NetTCPConnection -State Listen -OwningProcess $process.ProcessId -ErrorAction SilentlyContinue |
        ForEach-Object { Write-Output "$($_.LocalAddress):$($_.LocalPort)" }
}

Write-Output "--- DevToolsActivePort files ---"
$data = Join-Path $env:LOCALAPPDATA "yakdong-rx"
Get-ChildItem -LiteralPath $data -Recurse -Filter "DevToolsActivePort" -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Output "$($_.FullName): $((Get-Content -LiteralPath $_.FullName) -join ' ')" }
