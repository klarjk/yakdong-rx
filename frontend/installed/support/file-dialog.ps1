# Installed-build check (003-N9): answer the native "open file" dialog of the installed app.
#
#   powershell.exe -File file-dialog.ps1 -ProcessName yakdong-rx -FilePath <full path>
#
# The page cannot reach this dialog: the app opens it from Python (window bridge) and never hands a
# path to the page. So it is driven from outside through UI Automation - put the path into the
# "File name" box (automation id 1148) and press the default button (automation id 1).
#
# Run with Windows PowerShell 5.1 (UI Automation ships with .NET Framework). Keep this file ASCII:
# 5.1 reads a BOM-less script as ANSI.
param(
    [Parameter(Mandatory)][string]$ProcessName,
    [Parameter(Mandatory)][string]$FilePath,
    [int]$TimeoutSeconds = 40
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms

$Element = [System.Windows.Automation.AutomationElement]
$Scope = [System.Windows.Automation.TreeScope]
$DialogClass = "#32770"

# The dialog is owned by the app window. UI Automation shows an owned dialog either as its own
# top-level window or as a child of its owner, so look in both places.
function Find-Dialog {
    $ids = @(Get-Process -Name $ProcessName -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    foreach ($id in $ids) {
        $own = New-Object System.Windows.Automation.PropertyCondition($Element::ProcessIdProperty, $id)
        foreach ($top in $Element::RootElement.FindAll($Scope::Children, $own)) {
            if ($top.Current.ClassName -eq $DialogClass) { return $top }
            $isDialog = New-Object System.Windows.Automation.PropertyCondition($Element::ClassNameProperty, $DialogClass)
            $child = $top.FindFirst($Scope::Children, $isDialog)
            if ($null -ne $child) { return $child }
        }
    }
    return $null
}

function Find-ById($root, $scope, [string]$id, [string[]]$types) {
    $byId = New-Object System.Windows.Automation.PropertyCondition($Element::AutomationIdProperty, $id)
    foreach ($found in $root.FindAll($scope, $byId)) {
        if ($types -contains $found.Current.ControlType.ProgrammaticName) { return $found }
    }
    return $null
}

function Write-Tree($root) {
    Write-Host "--- dialog tree (type | id | class | name) ---"
    foreach ($node in $root.FindAll($Scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
        $c = $node.Current
        Write-Host "$($c.ControlType.ProgrammaticName) | $($c.AutomationId) | $($c.ClassName) | $($c.Name)"
    }
}

function Wait-Until([scriptblock]$check, [datetime]$deadline) {
    while ((Get-Date) -lt $deadline) {
        # A window that is being created or closed makes UI Automation calls throw - that means "not yet".
        $value = $null
        try { $value = & $check } catch { $value = $null }
        if ($value) { return $value }
        Start-Sleep -Milliseconds 250
    }
    return $null
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)

$dialog = Wait-Until { Find-Dialog } $deadline
if ($null -eq $dialog) {
    Write-Host "no dialog window appeared for process '$ProcessName'"
    exit 1
}

$edit = Wait-Until { Find-ById $dialog ($Scope::Descendants) "1148" @("ControlType.Edit") } $deadline
if ($null -eq $edit) {
    Write-Host "the dialog has no file name box - it is not an open-file dialog"
    Write-Tree $dialog
    exit 1
}
$edit.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($FilePath)

$open = Find-ById $dialog ($Scope::Descendants) "1" @("ControlType.Button", "ControlType.SplitButton")
try {
    if ($null -eq $open) { throw "default button not found" }
    $open.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
} catch {
    Write-Host "default button could not be invoked ($($_.Exception.GetType().Name)) - will press Enter"
}

$closed = Wait-Until { -not (Find-Dialog) } (Get-Date).AddSeconds(5)
if (-not $closed) {
    # Fallback: the box has the path, so Enter in it accepts the dialog.
    $edit.SetFocus()
    [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
    $closed = Wait-Until { -not (Find-Dialog) } $deadline
}
if (-not $closed) {
    Write-Host "the dialog did not close after the path was entered"
    $still = Find-Dialog
    if ($null -ne $still) { Write-Tree $still }
    exit 1
}
exit 0
