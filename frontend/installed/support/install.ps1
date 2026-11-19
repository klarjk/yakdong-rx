# Installed-build check (003-N9): install the built setup.exe silently and report where it landed.
#
#   pwsh install.ps1 -Installer <setup.exe> -ExpectedVersion <x.y.z> -LogDir <folder>
#
# Runs only on the GitHub Windows build. Keep this file ASCII: Windows PowerShell 5.1 reads a
# BOM-less script as ANSI, and the sibling scripts are run by 5.1.
#
# The install location is read from the uninstall entry that Inno Setup writes (key = AppId + "_is1"),
# not guessed from the per-user default folder.
param(
    [Parameter(Mandatory)][string]$Installer,
    [Parameter(Mandatory)][string]$ExpectedVersion,
    [Parameter(Mandatory)][string]$LogDir
)
$ErrorActionPreference = "Stop"

$setup = (Resolve-Path -LiteralPath $Installer).Path
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$log = Join-Path (Resolve-Path -LiteralPath $LogDir).Path "install.log"

$process = Start-Process -FilePath $setup -PassThru -ArgumentList @(
    "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/LOG=`"$log`""
)
$null = $process.Handle  # without this ExitCode stays empty after the process ends
if (-not $process.WaitForExit(10 * 60 * 1000)) {
    $process.Kill()
    throw "installer did not finish in 10 minutes"
}
if ($process.ExitCode -ne 0) {
    throw "installer exit code $($process.ExitCode) (see install.log)"
}

# Must match AppId in packaging/yakdong-rx.iss (which never changes).
$key = "Software\Microsoft\Windows\CurrentVersion\Uninstall\{978E2E98-F4C4-4ADE-9529-726EE0AB9534}_is1"
$entry = $null
foreach ($hive in "HKCU:", "HKLM:") {
    $path = "$hive\$key"
    if (Test-Path -LiteralPath $path) {
        $entry = Get-ItemProperty -LiteralPath $path
        break
    }
}
if ($null -eq $entry) {
    throw "uninstall entry not found - the installer did not register the app"
}
if ($entry.DisplayVersion -ne $ExpectedVersion) {
    throw "installed version is $($entry.DisplayVersion), expected $ExpectedVersion"
}

$exe = Join-Path $entry.InstallLocation "yakdong-rx.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    throw "yakdong-rx.exe is missing from the install location"
}

Write-Host "installed $($entry.DisplayVersion) at $($entry.InstallLocation)"
if ($env:GITHUB_ENV) {
    "YAKDONG_RX_INSTALLED_EXE=$exe" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
}
