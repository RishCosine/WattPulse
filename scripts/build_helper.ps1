param(
    [string]$LhmDllPath = ""
)

$ErrorActionPreference = 'Stop'
$repoDir = Split-Path -Parent $PSScriptRoot
$binDir = Join-Path $repoDir "bin"
New-Item -ItemType Directory -Path $binDir -Force | Out-Null

if (-not $LhmDllPath -or -not (Test-Path $LhmDllPath)) {
    $cfgPath = Join-Path $repoDir "config.json"
    if (Test-Path $cfgPath) {
        $cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
        if ($cfg.lhm_dll_path -and (Test-Path $cfg.lhm_dll_path)) {
            $LhmDllPath = $cfg.lhm_dll_path
        }
    }
}

if (-not $LhmDllPath -or -not (Test-Path $LhmDllPath)) {
    $found = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "LibreHardwareMonitorLib.dll" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($found) {
        $LhmDllPath = $found
    } else {
        Write-Error "LibreHardwareMonitorLib.dll not found. Install LibreHardwareMonitor via winget first."
        exit 1
    }
}

$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    Write-Error "C# compiler not found at $csc"
    exit 1
}

$icoPath = Join-Path $repoDir "assets\wattpulse.ico"
$icoFlag = if (Test-Path $icoPath) { "/win32icon:$icoPath" } else { $null }

# 1. Build CpuSensorHelper.exe (skip if locked by active background monitor)
$src = Join-Path $PSScriptRoot "CpuSensorHelper.cs"
$outExe = Join-Path $binDir "CpuSensorHelper.exe"
$helperRunning = Get-Process -Name "CpuSensorHelper" -ErrorAction SilentlyContinue
if ($helperRunning -and (Test-Path $outExe)) {
    Write-Output "CpuSensorHelper.exe is currently running; keeping existing binary."
} else {
    & $csc /nologo /platform:x64 /optimize+ "/reference:$LhmDllPath" "/out:$outExe" "$src"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Output "Built $outExe"
}

# 2. Build WattPulse.exe desktop launcher (with RishCosine metadata + icon)
$launcherSrc = Join-Path $PSScriptRoot "WattPulseLauncher.cs"
$launcherExe = Join-Path $binDir "WattPulse.exe"
$launcherArgs = @("/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/out:$launcherExe")
if ($icoFlag) { $launcherArgs += $icoFlag }
$launcherArgs += $launcherSrc
& $csc @launcherArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output "Built $launcherExe"
