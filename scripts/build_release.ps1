$ErrorActionPreference = 'Stop'

$repoDir = Split-Path -Parent $PSScriptRoot
$distDir = Join-Path $repoDir "dist"
$stageDir = Join-Path $distDir "WattPulse"
$zipPath = Join-Path $distDir "WattPulse-Windows-x64.zip"

# Ensure binaries are freshly built if LHM is present on this machine
$buildScript = Join-Path $PSScriptRoot "build_helper.ps1"
if (Test-Path $buildScript) {
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $buildScript
    } catch {
        Write-Warning "Skipping native build during packaging: $_"
    }
}

if (Test-Path $stageDir) { Remove-Item $stageDir -Recurse -Force }
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
New-Item -ItemType Directory -Path $stageDir, "$stageDir\bin", "$stageDir\web", "$stageDir\scripts" -Force | Out-Null

$rootFiles = @(
    "tracker.py", "collector.py", "db.py", "tariff.py", "tnb_tariff.py",
    "process_monitor.py", "config.json", "README.md",
    "Install-WattPulse.bat", "Uninstall-WattPulse.bat"
)
foreach ($f in $rootFiles) {
    $src = Join-Path $repoDir $f
    if (Test-Path $src) { Copy-Item $src $stageDir -Force }
}

Copy-Item "$repoDir\web\index.html" "$stageDir\web\" -Force
Copy-Item "$repoDir\scripts\*.ps1" "$stageDir\scripts\" -Force
Copy-Item "$repoDir\scripts\*.cs" "$stageDir\scripts\" -Force
if (Test-Path "$repoDir\bin\WattPulse.exe") {
    Copy-Item "$repoDir\bin\WattPulse.exe" "$stageDir\bin\" -Force
    Copy-Item "$repoDir\bin\WattPulse.exe" "$stageDir\" -Force
}
if (Test-Path "$repoDir\bin\CpuSensorHelper.exe") {
    Copy-Item "$repoDir\bin\CpuSensorHelper.exe" "$stageDir\bin\" -Force
}

Compress-Archive -Path "$stageDir\*" -DestinationPath $zipPath -Force
Remove-Item $stageDir -Recurse -Force

Write-Output "Created release package: $zipPath"
