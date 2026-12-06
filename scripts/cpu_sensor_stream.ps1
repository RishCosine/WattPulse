param(
    [string]$DllPath,
    [int]$IntervalSeconds = 10
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $DllPath)) {
    $found = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "LibreHardwareMonitorLib.dll" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
    if ($found) {
        $DllPath = $found
    } else {
        Write-Error "LibreHardwareMonitorLib.dll not found at $DllPath"
        exit 1
    }
}

Add-Type -Path $DllPath

$comp = New-Object LibreHardwareMonitor.Hardware.Computer
$comp.IsCpuEnabled = $true
$comp.Open()

try {
    # Warm up sensors so first reading is valid
    foreach ($hw in $comp.Hardware) { $hw.Update() }
    Start-Sleep -Seconds 1

    while ($true) {
        $cpuPackage = $null
        $cpuCores = $null
        $cpuName = ""

        foreach ($hw in $comp.Hardware) {
            $hw.Update()
            $cpuName = $hw.Name
            foreach ($s in $hw.Sensors) {
                if ($s.SensorType -eq 'Power') {
                    if ($s.Name -eq 'CPU Package' -and $null -ne $s.Value) {
                        $cpuPackage = [math]::Round([double]$s.Value, 2)
                    } elseif ($s.Name -eq 'CPU Cores' -and $null -ne $s.Value) {
                        $cpuCores = [math]::Round([double]$s.Value, 2)
                    }
                }
            }
        }

        $payload = @{
            cpu_name = $cpuName
            cpu_package_w = $cpuPackage
            cpu_cores_w = $cpuCores
        } | ConvertTo-Json -Compress

        [Console]::Out.WriteLine($payload)
        [Console]::Out.Flush()

        Start-Sleep -Seconds $IntervalSeconds
    }
} finally {
    $comp.Close()
}
