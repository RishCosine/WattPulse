$ErrorActionPreference = 'Stop'

$repoDir = Split-Path -Parent $PSScriptRoot
$helperExe = Join-Path $repoDir "bin\CpuSensorHelper.exe"
$buildScript = Join-Path $PSScriptRoot "build_helper.ps1"

if (-not (Test-Path $helperExe)) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $buildScript
}

$taskName = "PCWattageTracker"
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue

# Clean up any leftover tracker/sensor processes from earlier runs
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    $_.ProcessId -ne $PID -and (
        $_.CommandLine -match 'pc-wattage-tracker[\\/]tracker\.py' -or
        $_.CommandLine -match 'cpu_sensor_stream\.ps1' -or
        $_.Name -eq 'CpuSensorHelper.exe'
    )
} | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 500

$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pythonw) {
    $pythonw = (Get-Command python).Source
}
$trackerScript = Join-Path $repoDir "tracker.py"

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$trackerScript`" run" -WorkingDirectory $repoDir
$trigger = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName

Write-Output "Installed and started Scheduled Task '$taskName'."
Write-Output "Dashboard: http://127.0.0.1:8765"
