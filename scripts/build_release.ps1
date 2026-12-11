$ErrorActionPreference = 'Stop'

$repoDir = Split-Path -Parent $PSScriptRoot
$distDir = Join-Path $repoDir "dist"
$stageDir = Join-Path $distDir "WattPulse"
$zipPath = Join-Path $distDir "WattPulse-Windows-x64.zip"
$setupExe = Join-Path $distDir "WattPulse-Setup.exe"

# Ensure icon exists
$icoPath = Join-Path $repoDir "assets\wattpulse.ico"
if (-not (Test-Path $icoPath)) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "make_icon.ps1")
}

# Ensure binaries are freshly built if LHM is present on this machine
$buildScript = Join-Path $PSScriptRoot "build_helper.ps1"
if (Test-Path $buildScript) {
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $buildScript
    } catch {
        Write-Warning "Skipping native helper build during packaging: $_"
    }
}

if (Test-Path $stageDir) { Remove-Item $stageDir -Recurse -Force }
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
if (Test-Path $setupExe) { Remove-Item $setupExe -Force }
New-Item -ItemType Directory -Path $stageDir, "$stageDir\bin", "$stageDir\web", "$stageDir\scripts", "$stageDir\assets" -Force | Out-Null

$rootFiles = @(
    "tracker.py", "collector.py", "db.py", "tariff.py", "tnb_tariff.py",
    "process_monitor.py", "power_saver.py", "config.json", "README.md", "LICENSE", "NOTICE", "SECURITY.md",
    "Install-WattPulse.bat", "Uninstall-WattPulse.bat"
)
foreach ($f in $rootFiles) {
    $src = Join-Path $repoDir $f
    if (Test-Path $src) { Copy-Item $src $stageDir -Force }
}

Copy-Item "$repoDir\web\index.html" "$stageDir\web\" -Force
Copy-Item "$repoDir\scripts\*.ps1" "$stageDir\scripts\" -Force
Copy-Item "$repoDir\scripts\*.cs" "$stageDir\scripts\" -Force
if (Test-Path "$repoDir\scripts\app.manifest") {
    Copy-Item "$repoDir\scripts\app.manifest" "$stageDir\scripts\" -Force
}
if (Test-Path "$repoDir\scripts\app_user.manifest") {
    Copy-Item "$repoDir\scripts\app_user.manifest" "$stageDir\scripts\" -Force
}
if (Test-Path $icoPath) {
    Copy-Item $icoPath "$stageDir\assets\" -Force
}
if (Test-Path "$repoDir\assets\paypal-qr.jpg") {
    Copy-Item "$repoDir\assets\paypal-qr.jpg" "$stageDir\assets\" -Force
}
foreach ($binFile in @("WattPulse.exe", "CpuSensorHelper.exe", "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll")) {
    $srcBin = Join-Path "$repoDir\bin" $binFile
    if (Test-Path $srcBin) {
        Copy-Item $srcBin "$stageDir\bin\" -Force
    }
}

Compress-Archive -Path "$stageDir\*" -DestinationPath $zipPath -Force
Remove-Item $stageDir -Recurse -Force
Write-Output "Created portable archive: $zipPath"

# Build single-file GUI Windows Installer (WattPulse-Setup.exe)
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$setupSrc = Join-Path $PSScriptRoot "WattPulseSetup.cs"
$manifestPath = Join-Path $PSScriptRoot "app.manifest"

$cscArgs = @(
    "/nologo",
    "/target:winexe",
    "/platform:x64",
    "/optimize+",
    "/reference:System.Windows.Forms.dll",
    "/reference:System.Drawing.dll",
    "/reference:System.IO.Compression.dll",
    "/reference:System.IO.Compression.FileSystem.dll",
    "/resource:$zipPath,WattPulse.payload.zip",
    "/out:$setupExe"
)
if (Test-Path $icoPath) { $cscArgs += "/win32icon:$icoPath" }
if (Test-Path $manifestPath) { $cscArgs += "/win32manifest:$manifestPath" }
$cscArgs += $setupSrc

& $csc @cscArgs
if ($LASTEXITCODE -ne 0) {
    Write-Error "Failed to compile WattPulse-Setup.exe"
    exit $LASTEXITCODE
}
Write-Output "Created GUI installer: $setupExe"

# Optional Authenticode signing if SIGN_CERT_PFX is provided
if ($env:SIGN_CERT_PFX -and (Test-Path $env:SIGN_CERT_PFX)) {
    $signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue | Select-Object -Last 1 -ExpandProperty FullName
    if ($signtool) {
        $signArgs = @("sign", "/fd", "SHA256", "/f", $env:SIGN_CERT_PFX, "/tr", "http://timestamp.digicert.com", "/td", "SHA256")
        if ($env:SIGN_CERT_PASSWORD) { $signArgs += @("/p", $env:SIGN_CERT_PASSWORD) }
        $signArgs += $setupExe
        & $signtool @signArgs
        Write-Output "Signed $setupExe with Authenticode certificate."
    } else {
        Write-Warning "SIGN_CERT_PFX is set but signtool.exe was not found."
    }
}

# Generate SHA-256 checksum manifest for release verification
$checksumPath = Join-Path $distDir "SHA256SUMS.txt"
$hashLines = @()
foreach ($artifact in @($setupExe, $zipPath)) {
    if (Test-Path $artifact) {
        $h = (Get-FileHash -Path $artifact -Algorithm SHA256).Hash.ToLowerInvariant()
        $hashLines += "$h  $(Split-Path -Leaf $artifact)"
    }
}
Set-Content -Path $checksumPath -Value $hashLines -Encoding ASCII
Write-Output "Created SHA-256 checksums: $checksumPath"
