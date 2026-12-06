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
        Write-Error "LibreHardwareMonitorLib.dll not found."
        exit 1
    }
}

$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    Write-Error "C# compiler not found at $csc"
    exit 1
}

$src = Join-Path $PSScriptRoot "CpuSensorHelper.cs"
$outExe = Join-Path $binDir "CpuSensorHelper.exe"

& $csc /nologo /platform:x64 /optimize+ "/reference:$LhmDllPath" "/out:$outExe" "$src"
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Output "Built $outExe"
