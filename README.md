# WattPulse — PC Power & Electricity Cost Monitor

A lightweight, low-RAM desktop monitor that continuously records your PC's live wattage, breaks down power by app/game (**Detail Mode**), protects your history with automatic daily SQLite backups, and calculates electricity costs for **any region or custom tariff**.

## Download & Install (Windows x64)
1. Download **`WattPulse-Windows-x64.zip`** from the [Releases](../../releases) page and extract it anywhere (e.g., `C:\Apps\WattPulse`).
2. Right-click or double-click **`Install-WattPulse.bat`** (accept the Administrator prompt so hardware power sensors and auto-start can be registered).
3. Launch **`WattPulse`** from your Desktop shortcut (or open **http://127.0.0.1:8765**).

> **Requirements:** Windows 10/11 (64-bit), Python 3.10+, and LibreHardwareMonitor (`Install-WattPulse.bat` installs it via `winget` if missing).

## Features
- **Top Menu Bar UI/UX (`WattPulse` | `Workspace` | `View` | `Data` | `Help`):**
  - **View Menu:** Adjust UI Size (`85%`, `100%`, `115%`, `130%`), Content Width, Theme (`Obsidian Dark`, `Midnight Slate`, `Clean Light`), or toggle the collapsible sidebar (`Ctrl+B`).
  - **Data Menu:** One-click **Import** (`.wattpulse.json` / `.db` with **Safe Merge** or **Replace**) and **Export** (`.wattpulse.json`, `.db`, `.csv`) right from the top bar.
- **Zero-Data-Loss Persistence:**
  - All data is saved automatically outside the app folder in **`%LOCALAPPDATA%\WattPulse\`** (`wattage.db`, `config.json`, `backups/`) so app updates never wipe your history.
  - Uses SQLite WAL mode, startup integrity verification (`PRAGMA quick_check`), automatic daily backups, and automatic `pre-import` / `pre-restore` safety snapshots.
- **Low-RAM Native Sensors (~19 MB total):**
  - Native 64-bit C# CPU sensor helper (`CpuSensorHelper.exe`) + direct `nvml.dll` GPU telemetry (`ctypes`) with automatic working-set trimming.
- **Global & Custom Tariffs:**
  - 16 built-in presets (Malaysia TNB RP4 tiers & ToU, Sabah SESB, Sarawak SEB, Singapore SP Group, Indonesia PLN, Thailand MEA, Philippines Meralco, US, UK, EU, AU, JP) + **Custom / Special Case** mode (any currency, Flat, Time-of-Use, Progressive Tiered blocks, surcharge, tax %, fixed monthly charge).
- **Detail Mode & Budget Tracking:**
  - Per-app/game/browser/system wattage attribution and monthly budget progress + chart wattage ceiling.

## Keyboard Shortcuts
- `Alt+1..5` — Switch workspace views
- `Ctrl+B` — Toggle sidebar
- `Ctrl+I` / `Ctrl+E` — Import / Export backup
- `Ctrl+S` — Create backup snapshot now
- `Ctrl+P` — Pause / resume live tracking
- `Ctrl+,` — Region & Calibration settings
- `?` — Shortcuts help

## CLI Report
```powershell
python tracker.py report
python tracker.py report --details
python tracker.py report --preset sg_sp --start 2026-12-01 --end 2026-12-31
```
