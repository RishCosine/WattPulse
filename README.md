# PC Wattage & Malaysia TNB Cost Tracker

A lightweight, zero-dependency Python + PowerShell system that continuously logs your PC's live power usage into SQLite and calculates your electricity cost in **MYR (RM)** under Malaysia's **TNB RP4 residential tariff** (effective July 2025 – Dec 2027).

## How It Measures Power
- **CPU Package Power:** Read directly from `LibreHardwareMonitorLib.dll` (via PawnIO) in a persistent PowerShell stream.
- **GPU Power:** Read from `nvidia-smi` (falls back to `nvidia-smi -q -d POWER` power samples when `power.draw` returns `[N/A]`).
- **Estimated Wall Power:** `(CPU_W + GPU_W + system_overhead_watts) / psu_efficiency` (configurable in `config.json`).

## Usage

### Run manually (with local web dashboard)
Run from an **Administrator** terminal (required for CPU RAPL sensors):
```powershell
python tracker.py run
```
Open the live dashboard at **http://127.0.0.1:8765**.

### Print CLI report anytime
```powershell
python tracker.py report
python tracker.py report --start 2026-12-01 --end 2026-12-31
python tracker.py report --tier above_1500
```

### Auto-start in background on Windows logon
Run once from an **Administrator** PowerShell terminal:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_autostart.ps1
```
To remove the background task:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\uninstall_autostart.ps1
```

## Configuration (`config.json`)
- `poll_interval_seconds`: How often to sample & save to SQLite (default `10`).
- `system_overhead_watts`: Estimated motherboard, RAM, SSD, and fan draw (default `18.0` W).
- `psu_efficiency`: Estimated PSU efficiency at typical load (default `0.88`).
- `tnb_tariff`: Malaysia TNB RP4 rates (`under_800`, `801_to_1500`, `above_1500`, plus optional `afa_rm_per_kwh`).
