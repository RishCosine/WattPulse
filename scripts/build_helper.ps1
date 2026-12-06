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

# 2. Ensure WebView2 assemblies & build WattPulse.exe standalone desktop app
$ensureWv2 = Join-Path $PSScriptRoot "ensure_webview2.ps1"
if (Test-Path $ensureWv2) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $ensureWv2
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$launcherSrc = Join-Path $PSScriptRoot "WattPulseLauncher.cs"
$launcherExe = Join-Path $binDir "WattPulse.exe"
$userManifest = Join-Path $PSScriptRoot "app_user.manifest"
$wv2Core = Join-Path $binDir "Microsoft.Web.WebView2.Core.dll"
$wv2WinForms = Join-Path $binDir "Microsoft.Web.WebView2.WinForms.dll"

$appRunning = Get-Process -Name "WattPulse" -ErrorAction SilentlyContinue
if ($appRunning -and (Test-Path $launcherExe)) {
    Write-Output "WattPulse.exe is currently running; keeping existing binary."
} else {
    $launcherArgs = @(
        "/nologo",
        "/target:winexe",
        "/platform:x64",
        "/optimize+",
        "/reference:System.Windows.Forms.dll",
        "/reference:System.Drawing.dll",
        "/reference:$wv2Core",
        "/reference:$wv2WinForms",
        "/out:$launcherExe"
    )
    if ($icoFlag) { $launcherArgs += $icoFlag }
    if (Test-Path $userManifest) { $launcherArgs += "/win32manifest:$userManifest" }
    $launcherArgs += $launcherSrc
    & $csc @launcherArgs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Output "Built $launcherExe"
}
