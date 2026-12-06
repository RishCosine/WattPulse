$ErrorActionPreference = 'Stop'

$repoDir = Split-Path -Parent $PSScriptRoot
$binDir = Join-Path $repoDir "bin"
New-Item -ItemType Directory -Path $binDir -Force | Out-Null

$coreDll = Join-Path $binDir "Microsoft.Web.WebView2.Core.dll"
$winFormsDll = Join-Path $binDir "Microsoft.Web.WebView2.WinForms.dll"
$loaderDll = Join-Path $binDir "WebView2Loader.dll"

if ((Test-Path $coreDll) -and (Test-Path $winFormsDll) -and (Test-Path $loaderDll)) {
    Write-Output "WebView2 SDK assemblies already present in $binDir"
    exit 0
}

$version = "1.0.2903.40"
$url = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg"
$tmpRoot = Join-Path $env:TEMP ("wv2_" + [guid]::NewGuid().ToString("N"))
$pkgZip = Join-Path $tmpRoot "webview2.zip"
$extractDir = Join-Path $tmpRoot "extracted"

try {
    New-Item -ItemType Directory -Path $tmpRoot -Force | Out-Null
    Write-Output "Downloading Microsoft.Web.WebView2 $version from NuGet..."
    Invoke-WebRequest -Uri $url -OutFile $pkgZip -UseBasicParsing

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($pkgZip, $extractDir)

    $libDir = Join-Path $extractDir "lib\net462"
    if (-not (Test-Path (Join-Path $libDir "Microsoft.Web.WebView2.WinForms.dll"))) {
        $libDir = Join-Path $extractDir "lib\net45"
    }

    $srcCore = Join-Path $libDir "Microsoft.Web.WebView2.Core.dll"
    $srcWinForms = Join-Path $libDir "Microsoft.Web.WebView2.WinForms.dll"
    $srcLoader = Join-Path $extractDir "runtimes\win-x64\native\WebView2Loader.dll"

    if (-not (Test-Path $srcCore) -or -not (Test-Path $srcWinForms) -or -not (Test-Path $srcLoader)) {
        throw "Expected WebView2 DLLs were not found inside NuGet package ($libDir / runtimes/win-x64/native)."
    }

    Copy-Item $srcCore $coreDll -Force
    Copy-Item $srcWinForms $winFormsDll -Force
    Copy-Item $srcLoader $loaderDll -Force
    Write-Output "Extracted WebView2 assemblies to $binDir"
}
finally {
    if (Test-Path $tmpRoot) { Remove-Item $tmpRoot -Recurse -Force -ErrorAction SilentlyContinue }
}
