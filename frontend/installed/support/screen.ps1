# Installed-build check (003-N9): capture the whole desktop to a PNG.
#
#   powershell.exe -File screen.ps1 -OutFile <png path>
#
# Page captures taken through the debugging port show only the web content. This one shows what is
# really on the screen - the app window with its frame, native dialogs, error boxes.
# Keep this file ASCII: Windows PowerShell 5.1 reads a BOM-less script as ANSI.
param(
    [Parameter(Mandatory)][string]$OutFile
)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bitmap = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
try {
    $graphics.CopyFromScreen($bounds.Left, $bounds.Top, 0, 0, $bitmap.Size)
    $bitmap.Save($OutFile, [System.Drawing.Imaging.ImageFormat]::Png)
} finally {
    $graphics.Dispose()
    $bitmap.Dispose()
}
