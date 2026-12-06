$ErrorActionPreference = 'Stop'

$installDir = Split-Path -Parent $PSScriptRoot
$launcherExe = Join-Path $installDir "bin\WattPulse.exe"
$iconFile = Join-Path $installDir "assets\wattpulse.ico"
$uninstallBat = Join-Path $installDir "Uninstall-WattPulse.bat"
$setupExe = Join-Path $installDir "WattPulse-Setup.exe"

$iconLoc = if (Test-Path $iconFile) { $iconFile } else { "$launcherExe,0" }

# Clean up any stale per-user Desktop shortcut and legacy Start Menu subfolder
$userDeskLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "WattPulse.lnk"
if (Test-Path $userDeskLnk) { Remove-Item $userDeskLnk -Force -ErrorAction SilentlyContinue }

$commonPrograms = [Environment]::GetFolderPath('CommonPrograms')
$legacyStartSubdir = Join-Path $commonPrograms "WattPulse"
if (Test-Path $legacyStartSubdir) { Remove-Item $legacyStartSubdir -Recurse -Force -ErrorAction SilentlyContinue }

$ws = New-Object -ComObject WScript.Shell

# Public Desktop shortcut
$pubDeskLnk = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) "WattPulse.lnk"
$dLnk = $ws.CreateShortcut($pubDeskLnk)
$dLnk.TargetPath = $launcherExe
$dLnk.WorkingDirectory = $installDir
$dLnk.IconLocation = $iconLoc
$dLnk.Description = "WattPulse PC Power Monitor"
$dLnk.Save()

# Top-level Start Menu shortcut (Programs\WattPulse.lnk for Windows Search & All apps)
$startLnk = Join-Path $commonPrograms "WattPulse.lnk"
$sLnk = $ws.CreateShortcut($startLnk)
$sLnk.TargetPath = $launcherExe
$sLnk.WorkingDirectory = $installDir
$sLnk.IconLocation = $iconLoc
$sLnk.Description = "WattPulse PC Power Monitor"
$sLnk.Save()

# Windows Installed Apps registry entry
$uninstallKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WattPulse"
New-Item -Path $uninstallKey -Force | Out-Null
$uninstallCmd = if (Test-Path $setupExe) { "`"$setupExe`" --uninstall" } else { "cmd.exe /c `"$uninstallBat`"" }

Set-ItemProperty -Path $uninstallKey -Name "DisplayName" -Value "WattPulse"
Set-ItemProperty -Path $uninstallKey -Name "Publisher" -Value "RishCosine"
Set-ItemProperty -Path $uninstallKey -Name "DisplayVersion" -Value "1.2.2"
Set-ItemProperty -Path $uninstallKey -Name "InstallLocation" -Value $installDir
Set-ItemProperty -Path $uninstallKey -Name "InstallDate" -Value (Get-Date -Format 'yyyyMMdd')
Set-ItemProperty -Path $uninstallKey -Name "DisplayIcon" -Value $iconLoc
Set-ItemProperty -Path $uninstallKey -Name "UninstallString" -Value $uninstallCmd
Set-ItemProperty -Path $uninstallKey -Name "URLInfoAbout" -Value "https://github.com/RishCosine/WattPulse"
Set-ItemProperty -Path $uninstallKey -Name "NoModify" -Value 1 -Type DWord
Set-ItemProperty -Path $uninstallKey -Name "NoRepair" -Value 1 -Type DWord
Set-ItemProperty -Path $uninstallKey -Name "EstimatedSize" -Value 4096 -Type DWord

# Windows App Paths registry entry (enables Win+R -> wattpulse)
$appPathsKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WattPulse.exe"
New-Item -Path $appPathsKey -Force | Out-Null
Set-ItemProperty -Path $appPathsKey -Name "(Default)" -Value $launcherExe
Set-ItemProperty -Path $appPathsKey -Name "Path" -Value (Join-Path $installDir "bin")

# Refresh Windows Shell so Start Menu, Search & Desktop reflect changes immediately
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

Write-Output "Registered WattPulse in Start Menu, Public Desktop, App Paths, and Installed Apps (Publisher: RishCosine)."
