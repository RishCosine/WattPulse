<div align="center">

# ⚡ WattPulse

**Know Exactly What Your PC Costs on Your Electricity Bill — Automatically & Effortlessly**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0ea5e9?style=flat-square)](https://github.com/RishCosine/WattPulse/releases/latest)
[![Publisher](https://img.shields.io/badge/Publisher-RishCosine-6366f1?style=flat-square)](#feedback-about-the-developer--support)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square)](https://www.python.org/downloads/)
[![RAM Usage](https://img.shields.io/badge/RAM%20Usage-~16--20%20MB-10b981?style=flat-square)](#key-highlights)
[![Latest Release](https://img.shields.io/badge/Download-WattPulse--Setup.exe-22c55e?style=flat-square)](https://github.com/RishCosine/WattPulse/releases/latest)
[![License](https://img.shields.io/badge/License-Source--Available%20(Non--Commercial)-f59e0b?style=flat-square)](LICENSE)

[Download](https://github.com/RishCosine/WattPulse/releases/latest) • [Installation](#installation-guide) • [Screenshots](#screenshots) • [Tariffs & Calibration](#how-wattage--cost-are-calculated) • [Data Safety](#data-backup-import--export) • [Support](#feedback-about-the-developer--support)

</div>

---

### Why WattPulse? (The Problem It Solves)

Most PC users have no idea how much their desktop actually adds to their monthly electricity bill—or whether a game, browser, or background app is quietly driving up power draw. Buying physical smart plugs only shows total outlet watts (never per-app usage or tiered utility rates), and heavy monitoring suites waste CPU and RAM just to display raw numbers.

**WattPulse** solves this in seconds with a clean, lightweight Windows app that turns real hardware power readings directly into your real electricity bill:

- **Always-On Background Tracking:** Starts automatically when you boot Windows and keeps measuring wattage and cost silently (~16–20 MB RAM)—even when you close the app window.
- **Real Electricity Bills, Not Just Watts:** Converts live CPU, GPU, and estimated wall draw (with 80 PLUS PSU efficiency curves) into **daily, monthly, and projected costs** for **Malaysia (TNB / SESB / SEB)**, **Singapore**, **US**, **UK**, **EU**, **Australia**, **Japan**, or any **Custom / Special Case** tariff.
- **Per-App & Game Breakdown (Detail Mode):** Pinpoints which games, browsers, and apps consume the most **Watt-hours (`Wh` / `kWh`)** and money per hour.
- **Simple One-Click Setup & Zero Data Loss:** Install via a standard Windows setup wizard (`WattPulse-Setup.exe`), launch as a standalone native desktop app, and keep your history safe with automatic daily SQLite backups.

---

## Screenshots

### Overview, Monthly Summary & Wattage Telemetry
Live wall draw breakdown, monthly budget bar, month-selectable cost/wattage summary, unified `15M / 1H / 6H / 24H / 7D / 30D` line chart, and daily/monthly tables:

![WattPulse Overview Dashboard](docs/screenshots/overview.png)

### Detail Mode — Per-App & Game Power Attribution
See which games, browsers, and background apps drive your CPU/GPU draw, with per-app **Total Wattage (`Wh` / `kWh`)**, **Electricity Cost**, **Most Recent**, and **Highest GPU/CPU** sorting:

![WattPulse Detail Mode](docs/screenshots/detail-mode.png)

### Region & Custom Tariff + Hardware Calibration
Switch between 16 built-in utility presets or define custom Flat, Time-of-Use, or Progressive Tiered rates alongside your PSU's 80 PLUS efficiency curve:

![WattPulse Region & Tariff Settings](docs/screenshots/region-tariff.png)

---

## Key Highlights

- **Standalone Native Desktop App:** Runs in its own dedicated Windows application (`WattPulse.exe` via embedded WebView2) with a dark native title bar and taskbar icon—never opens inside a Microsoft Edge browser window.
- **Ultra-Low RAM & CPU (~16–20 MB background tracker):** Uses a compiled 64-bit C# sensor helper (`CpuSensorHelper.exe`) and direct `nvml.dll` bindings (`ctypes`)—no Electron bloat and no background `powershell.exe` or `nvidia-smi.exe` polling processes.
- **Zero-Data-Loss Storage:** Saves your SQLite WAL database, config, and daily snapshots outside the app folder in **`%LOCALAPPDATA%\WattPulse\`**, with startup integrity verification (`PRAGMA quick_check`) and automatic `pre-import` / `pre-restore` safety backups.
- **Global & Custom Tariff Engine:** Built-in presets for Malaysia (TNB RP4 tiers & ToU, Sabah SESB, Sarawak SEB), Singapore (SP Group), Indonesia (PLN), Thailand (MEA/PEA), Philippines (Meralco), US, UK, EU, Australia, and Japan—plus full **Custom / Special Case** support (any currency, Flat / ToU / Tiered blocks, surcharges, tax %, and fixed monthly fees).
- **Detail Mode:** Attributes dynamic CPU & GPU watts to running apps, games, browsers, and `System & Idle` in hourly SQLite rollups (`app_hourly`).
- **Auto Power Saver (1.4.0):** One switch in the top bar. After a set idle time (default 5 min) with no keyboard/mouse input and no remote-desktop session streaming, WattPulse moves Windows to the **Power saver** plan, and back to your own plan the moment you return or connect. The PC never sleeps, and USB and Wi-Fi stay powered, so remote tools (StarDesk, AnyDesk, TeamViewer, RustDesk, Parsec, Sunshine, Chrome Remote Desktop, RDP) stay connected.
- **Honest GPU Readings (1.4.0):** Some graphics cards have no power sensor. WattPulse now detects this, marks the GPU figure **est.**, and offers a **GPU power correction** in Tariff & Hardware.
- **Desktop Menu Bar & Customization:** Native top menu (`WattPulse` | `Workspace` | `View` | `Data` | `Help`) with UI scaling (`85%`–`130%`), content width presets, 4 themes (`Dark`, `Light`, `Match Windows`, and `Glass`, a translucent Apple-style theme that follows Windows light/dark and turns solid when Windows asks for reduced transparency), collapsible sidebar, and 1-click Import/Export.

---

## What's New in 1.4.0

- **Auto Power Saver switch** at the top of the dashboard (see Key Highlights). Help › About WattPulse shows its state, any remote apps it sees, and its recent switches. Turning it off, or closing WattPulse, restores your normal power plan.
- **Estimated GPU power is labelled.** When the NVIDIA driver reports GPU power as *Not Supported* and only offers its power-sample buffer, the GPU row shows **est.**, About shows the sensor type, and the estimate is corrected automatically. The driver's figure follows load but sits on a fixed floor (~52 W on an RTX 4060, whose real idle is ~8–10 W). WattPulse learns that floor from the card's deepest idle state (P8) and shifts it down to about 8 % of the board's power limit, keeping load changes. A manual **GPU power correction (W)**, measured with a wall meter, replaces the automatic one. To correct readings recorded before 1.4.0, close WattPulse and run `python tracker.py correct-gpu-history` (add `--dry-run` to preview); it saves a `pre-gpu-correction-…` backup first.
- **Fixes**
  - Daily backups are now made every day. Before, a tracker left running for days made only one, at startup.
  - The CPU sensor helper's error output is read continuously, so a helper that writes many errors can no longer stall readings or hang the tracker.
  - Database connections close after each use instead of waiting for garbage collection.
  - `config.json` saved with a UTF-8 BOM (Notepad, Windows PowerShell 5) no longer stops the tracker from starting.

---

## Installation Guide

### Video Installation Tutorial (37s)

[![Watch WattPulse Installation Tutorial](docs/install-tutorial-thumb.png)](https://github.com/RishCosine/WattPulse/releases/download/v1.2.5/WattPulse-Install-Tutorial.mp4)

> Click the preview above to watch or download **[`WattPulse-Install-Tutorial.mp4`](https://github.com/RishCosine/WattPulse/releases/download/v1.2.5/WattPulse-Install-Tutorial.mp4)** (37-second step-by-step installation walkthrough).

---

### Prerequisites

| Requirement | Notes |
|---|---|
| **OS** | Windows 10 or Windows 11 (64-bit) |
| **Python** | Python **3.10+** (standard library only — zero `pip` packages needed) |
| **Administrator Rights** | Required once during install & for CPU RAPL power sensors (`PawnIO` driver) |
| **GPU Support** | NVIDIA GPUs work out-of-the-box via `nvml.dll` *(CPU + system tracking still works without an NVIDIA GPU)* |

> **Need Python?** Run this in PowerShell, or download from [python.org](https://www.python.org/downloads/) *(check **"Add Python to PATH"** if using the installer)*:
> ```powershell
> winget install --id Python.Python.3.13 --exact --accept-package-agreements --accept-source-agreements
> ```

---

### Option 1: Windows Setup Wizard — `WattPulse-Setup.exe` (Recommended)

A standard Windows GUI installer (**Publisher: RishCosine**)—no batch windows or terminal commands needed:

1. **Download** **`WattPulse-Setup.exe`** from the [**Latest Release**](https://github.com/RishCosine/WattPulse/releases/latest).
2. **Run `WattPulse-Setup.exe`** and click **Yes** on the Administrator (UAC) prompt.
   > *If Windows SmartScreen shows "Windows protected your PC" (normal for unsigned open-source `.exe` installers), click **More info** → **Run anyway**.*
3. Follow the 4-step Setup Wizard (**Welcome → Install Location & Options → Installing → Finish**):
   - Automatically checks & installs Python 3.13 / LibreHardwareMonitor (`PawnIO`) if missing.
   - Extracts WattPulse to `C:\Program Files\WattPulse` (or your chosen folder).
   - Registers **WattPulse** directly in your **Start Menu & Windows Search**, **Desktop**, **`Win+R` → `wattpulse`**, optional Windows logon auto-start, and **Windows Settings → Apps → Installed Apps** (**Publisher: RishCosine**).
4. Click **Finish** to launch the standalone **WattPulse** desktop app immediately!

---

### Option 2: Portable ZIP (`WattPulse-Windows-x64.zip`)

1. Download **`WattPulse-Windows-x64.zip`** from [**Releases**](https://github.com/RishCosine/WattPulse/releases/latest) and extract it to a permanent folder (e.g., `C:\Apps\WattPulse`).
2. Double-click **`Install-WattPulse.bat`** (approve UAC). WattPulse will appear in **Start Menu / Windows Search**, **Desktop**, **`Win+R` → `wattpulse`**, and **Settings → Apps → Installed Apps** (**Publisher: RishCosine**), and open automatically.

---

### Option 3: Install from Source (Git Clone)

Open **PowerShell as Administrator** and run:

```powershell
git clone https://github.com/RishCosine/WattPulse.git
cd WattPulse

# Install LibreHardwareMonitor (if not already installed)
winget install --id LibreHardwareMonitor.LibreHardwareMonitor --exact --accept-package-agreements --accept-source-agreements

# Build native C# sensor helper + desktop launcher, and start background service
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_helper.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_autostart.ps1
```

To run manually in the foreground instead of auto-start:
```powershell
python tracker.py run
```

---

### Updating & Uninstalling

- **Updating:** Run the new `WattPulse-Setup.exe` (or extract the new ZIP). Your database and settings in **`%LOCALAPPDATA%\WattPulse\`** are never overwritten.
- **Uninstalling:** Open **Windows Settings → Apps → Installed Apps**, search **WattPulse** (Publisher: `RishCosine`), and click **Uninstall** (or use the Start Menu shortcut). You can choose whether to keep or delete your saved history in `%LOCALAPPDATA%\WattPulse\`.

---

## How Wattage & Cost Are Calculated

### Wall Wattage Formula
```text
DC_Total_W  = CPU_Package_W + GPU_Power_W + Base_System_Overhead_W
Wall_W      = (DC_Total_W / PSU_Efficiency(DC_Total_W)) * Calibration_Multiplier
```
- **PSU Efficiency Curve:** Uses a piecewise-linear **80 PLUS** efficiency curve (`Standard`, `Bronze`, `Silver`, `Gold`, `Platinum`, or `Fixed`) based on `DC_Total_W / PSU_Rated_Watts`, accurately accounting for lower PSU efficiency at light desktop idle loads.
- **Smart Plug Calibration:** Compare WattPulse's live `Wall Draw` reading against a physical smart plug or Kill-A-Watt at idle and under load, then fine-tune **Base System Overhead (W)** or **Calibration Multiplier** in **Region & Tariff**.

---

## Data Backup, Import & Export

All records live in **`%LOCALAPPDATA%\WattPulse\`** (`wattage.db`, `config.json`, `backups/`). Open **Data** in the top menu bar (`Ctrl+I` / `Ctrl+E`) or the **Data & Backups** workspace view:

| Format | Contents | Best For |
|---|---|---|
| **`.wattpulse.json`** | Full history (`samples` + `app_hourly`) + settings | Moving PCs or merging histories with **Safe Merge** (deduplicated) |
| **`.db`** | Atomic SQLite database snapshot | Direct SQLite tools, DB Browser, or 1:1 restore |
| **`.csv`** | Raw time-series (`wattpulse-history.csv`) or per-app totals (`wattpulse-apps.csv`) | Excel, Google Sheets, or custom analysis |

> **Safe Merge vs. Replace:** Importing with **Safe Merge** skips duplicate timestamps and keeps all existing records. WattPulse also creates a verified `pre-import` backup automatically before any import or restore.

---

## CLI Reports & Keyboard Shortcuts

### CLI Commands
```powershell
python tracker.py report
python tracker.py report --details
python tracker.py report --preset my_tnb_tou --start 2026-12-01 --end 2026-12-31
python tracker.py repair-duplicates --dry-run   # preview the fix below
python tracker.py repair-duplicates             # apply it (makes a pre-repair backup first)
```

### Keyboard Shortcuts
| Shortcut | Action |
|---|---|
| `Alt + 1..5` | Switch views (`Overview`, `Detail Mode`, `Region & Tariff`, `Budget`, `Data`) |
| `Ctrl + B` | Collapse / expand left sidebar |
| `Ctrl + I` / `Ctrl + E` | Import backup / Export `.wattpulse.json` |
| `Ctrl + S` | Create manual SQLite backup snapshot now |
| `Ctrl + P` | Pause / resume live tracking |
| `Ctrl + ,` | Open Region & Calibration settings |
| `R` / `?` / `Esc` | Refresh telemetry / Shortcuts help / Close dialogs |

---

## Troubleshooting

- **CPU Package shows `0 W`:** LibreHardwareMonitor's `PawnIO` driver requires Administrator rights. Make sure you ran `Install-WattPulse.bat` as Administrator (or launched `python tracker.py run` from an elevated terminal).
- **`python` or `pythonw` is not recognized:** Re-run the Python installer and enable **"Add Python to PATH"**, or install via `winget install Python.Python.3.13`, then open a new terminal.
- **PowerShell complains about execution policy:** Use `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_autostart.ps1` (handled automatically by `Install-WattPulse.bat`).
- **Port `8765` is already in use:** Change `"dashboard_port"` in `%LOCALAPPDATA%\WattPulse\config.json` and restart the `PCWattageTracker` task.
- **kWh or cost looks several times too high (versions before 1.3.0):** older builds could start more than one tracker, and each one recorded the full wall energy. 1.3.0 prevents this. To fix history already recorded, close WattPulse (tray icon > Exit), then run `python tracker.py repair-duplicates`. It saves a `pre-repair-…` backup first, which you can restore from **Data & Backups**.
- **GPU shows `est.` and seems too high at idle (~50 W on an RTX 4060):** the card has no power sensor, so the driver's figure is an estimate that can sit near-flat whatever the load. From 1.4.0 WattPulse corrects this automatically (hover **est.** to see the amount). For an exact figure, compare WattPulse's idle wall draw to a plug-in power meter and enter your own **GPU power correction (W)** in Tariff & Hardware.
- **Auto Power Saver shows "Needs attention":** changing the Power saver plan's settings needs the tracker to run elevated, which the installer's `PCWattageTracker` task does. Hover the switch for the exact error.
- **Non-NVIDIA GPU (AMD / Intel):** WattPulse gracefully falls back to `0 W` for NVML GPU power if no NVIDIA GPU is present while continuing to log CPU and system power.

---

## Feedback, About the Developer & Support

- **Developer:** **Farish Syahmi** — Selangor, Malaysia
- **Email for Improvement / Feedback:** [farishsyahmi2004@gmail.com](mailto:farishsyahmi2004@gmail.com)
- **Donate / Support Development:**
  - **Bank:** Maybank
  - **Account Name:** Farish Syahmi
  - **Account Number:** `162067762483`
  - **PayPal (Scan QR):**

    <img src="assets/paypal-qr.jpg" alt="Donate via PayPal QR" width="180" />

---

## License, Copyright & Download Verification

Copyright © 2026 **Farish Syahmi (RishCosine)**. All Rights Reserved.

- **License:** [LICENSE](LICENSE) *(Source-Available Non-Commercial License — free for personal use; copying, cloning, rebranding, or commercial redistribution without written permission is prohibited)*
- **Authorship & Third-Party Attribution:** [NOTICE](NOTICE)
- **Official Releases & Security Policy:** [SECURITY.md](SECURITY.md)

Every official release includes **`SHA256SUMS.txt`** so you can verify your download has not been tampered with or mirrored:

```powershell
Get-FileHash .\WattPulse-Setup.exe -Algorithm SHA256
```

