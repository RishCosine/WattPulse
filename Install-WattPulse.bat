@echo off
setlocal
echo ===================================================
echo   WattPulse Installer (Admin Privileges Required)
echo ===================================================

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting Administrator approval...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

cd /d "%~dp0"

echo [1/3] Checking LibreHardwareMonitor dependency...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$found = Get-ChildItem \"$env:LOCALAPPDATA\Microsoft\WinGet\Packages\" -Filter 'LibreHardwareMonitorLib.dll' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1; if (-not $found) { Write-Host 'Installing LibreHardwareMonitor via winget...'; winget install --id LibreHardwareMonitor.LibreHardwareMonitor --exact --accept-package-agreements --accept-source-agreements --silent }"

echo [2/3] Building native sensor helper and registering auto-start...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build_helper.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_autostart.ps1"

echo [3/3] Creating Desktop shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $lnk = $ws.CreateShortcut(\"$env:USERPROFILE\Desktop\WattPulse.lnk\"); $lnk.TargetPath = '%~dp0bin\WattPulse.exe'; $lnk.WorkingDirectory = '%~dp0'; $lnk.Description = 'WattPulse PC Power Monitor'; $lnk.Save()"

echo.
echo WattPulse is installed and running! Opening app window...
start "" "%~dp0bin\WattPulse.exe"
pause
