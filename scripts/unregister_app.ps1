$ErrorActionPreference = 'SilentlyContinue'

$pubDeskLnk = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) "WattPulse.lnk"
if (Test-Path $pubDeskLnk) { Remove-Item $pubDeskLnk -Force }

$userDeskLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "WattPulse.lnk"
if (Test-Path $userDeskLnk) { Remove-Item $userDeskLnk -Force }

$commonPrograms = [Environment]::GetFolderPath('CommonPrograms')
$startLnk = Join-Path $commonPrograms "WattPulse.lnk"
if (Test-Path $startLnk) { Remove-Item $startLnk -Force }

$legacyStartSubdir = Join-Path $commonPrograms "WattPulse"
if (Test-Path $legacyStartSubdir) { Remove-Item $legacyStartSubdir -Recurse -Force }

$uninstallKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WattPulse"
if (Test-Path $uninstallKey) { Remove-Item $uninstallKey -Recurse -Force }

$appPathsKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WattPulse.exe"
if (Test-Path $appPathsKey) { Remove-Item $appPathsKey -Recurse -Force }

if (-not ([System.Management.Automation.PSTypeName]'WattPulseShellNotify').Type) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class WattPulseShellNotify {
    [DllImport("shell32.dll", CharSet = CharSet.Auto, SetLastError = true)]
    public static extern void SHChangeNotify(uint wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);
}
"@
}
[WattPulseShellNotify]::SHChangeNotify(0x08000000, 0x0000, [IntPtr]::Zero, [IntPtr]::Zero)

Write-Output "Unregistered WattPulse shortcuts and Windows app registry entries."
