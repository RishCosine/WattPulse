# WattPulse — PC Wattage & Global Electricity Cost Tracker

A lightweight, low-RAM Python + C# system that continuously measures your PC's live wattage, attributes power per app/game (**Detail Mode**), and calculates electricity costs across **any region** or custom tariff.

## Key Features
- **Low-RAM Native Sensors:**
  - **CPU Package Power** via a compiled 64-bit C# helper (`bin/CpuSensorHelper.exe`) using `LibreHardwareMonitorLib.dll` (no heavy PowerShell runtime).
  - **GPU Power & Per-Process Utilization** directly via `nvml.dll` (`ctypes`, zero `nvidia-smi.exe` process spawning).
- **Accurate Wall Estimation:** Load-dependent **80 PLUS PSU efficiency curves** (`Standard`, `Bronze`, `Silver`, `Gold`, `Platinum`, or fixed) + configurable base system overhead and calibration multiplier.
- **Global & Custom Tariff Engine:**
  - Built-in presets for **Malaysia** (TNB RP4 tiers & Time-of-Use, Sabah SESB, Sarawak SEB), **Singapore**, **Indonesia**, **Thailand**, **Philippines**, **US**, **UK**, **EU**, **Australia**, and **Japan**.
  - **Custom / Special Case** mode supporting any currency, Flat rate, Time-of-Use (Peak/Off-Peak by timestamp), Progressive Tiered blocks (with household baseline kWh), surcharges (AFA/ICPT), tax %, and fixed monthly fee.
- **Detail Mode:** Win32 + NVML per-app/game/browser/system attribution stored in hourly SQLite rollups (`app_hourly`).

## Usage

### Auto-start in background on Windows logon (Recommended)
Run once from an **Administrator** PowerShell terminal:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_autostart.ps1
```
Open the dashboard at **http://127.0.0.1:8765**.

### Run manually
From an **Administrator** terminal:
```powershell
python tracker.py run
```

### Print CLI Report
```powershell
python tracker.py report
python tracker.py report --details
python tracker.py report --preset sg_sp --start 2026-12-01 --end 2026-12-31
```

### Remove auto-start
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\uninstall_autostart.ps1
```
