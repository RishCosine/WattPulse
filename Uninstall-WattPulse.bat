@echo off
setlocal
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall_autostart.ps1"
del "%USERPROFILE%\Desktop\WattPulse.lnk" >nul 2>&1
echo WattPulse auto-start and Desktop shortcut removed.
echo Your saved data in %LOCALAPPDATA%\WattPulse\ was preserved.
pause
