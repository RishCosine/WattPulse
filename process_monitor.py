# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

import ctypes
import ctypes.wintypes as wt
import gc
import os
import re
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

# Friendly display names for common executables
FRIENDLY_NAMES: Dict[str, str] = {
    "antigravity.exe": "Antigravity",
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Mozilla Firefox",
    "brave.exe": "Brave Browser",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
    "code.exe": "VS Code",
    "cursor.exe": "Cursor",
    "discord.exe": "Discord",
    "spotify.exe": "Spotify",
    "steam.exe": "Steam Client",
    "steamwebhelper.exe": "Steam WebHelper",
    "epicgameslauncher.exe": "Epic Games Launcher",
    "dwm.exe": "Desktop Window Manager",
    "explorer.exe": "Windows Explorer",
    "svchost.exe": "Windows Services",
    "system": "Windows Kernel",
    "notchpixel.exe": "NotchPixel",
    "obs64.exe": "OBS Studio",
    "stardesk.exe": "StarDesk",
    "pythonw.exe": "PC Wattage Tracker",
    "python.exe": "Python",
    "cpusensorhelper.exe": "CPU Sensor Helper",
}

BROWSER_EXES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "opera_gx.exe",
    "vivaldi.exe",
    "arc.exe",
}

SYSTEM_EXES = {
    "system",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "dwm.exe",
    "explorer.exe",
    "taskhostw.exe",
    "sihost.exe",
    "ctfmon.exe",
    "audiodg.exe",
    "fontdrvhost.exe",
    "searchindexer.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "runtimebroker.exe",
    "wudfhost.exe",
    "conhost.exe",
    "dllhost.exe",
    "spoolsv.exe",
    "nvcontainer.exe",
    "nvdisplay.container.exe",
    "wmiprvse.exe",
    "msmpeng.exe",
    "nissrv.exe",
    "securityhealthservice.exe",
    "pythonw.exe",
    "cpusensorhelper.exe",
}

GAME_PATH_MARKERS = (
    "\\steamapps\\",
    "\\epic games\\",
    "\\riot games\\",
    "\\xboxgames\\",
    "\\windowsapps\\microsoft.gaming",
    "\\battle.net\\",
    "\\hoyoverse\\",
    "\\mihoyo\\",
    "\\ubisoft\\",
    "\\ea games\\",
    "\\origin games\\",
    "\\gog galaxy\\",
    "\\roblox\\",
    "\\minecraft\\",
    "\\rockstar games\\",
    "\\blizzard\\",
)


# --- Direct NVML bindings via ctypes ---

class _NvmlValue(ctypes.Union):
    _fields_ = [
        ("dVal", ctypes.c_double),
        ("uiVal", ctypes.c_uint),
        ("ulVal", ctypes.c_ulong),
        ("ullVal", ctypes.c_ulonglong),
        ("sllVal", ctypes.c_longlong),
    ]


class _NvmlSample(ctypes.Structure):
    _fields_ = [("timeStamp", ctypes.c_ulonglong), ("sampleValue", _NvmlValue)]


class _NvmlUtilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlProcUtilSample(ctypes.Structure):
    _fields_ = [
        ("pid", ctypes.c_uint),
        ("timeStamp", ctypes.c_ulonglong),
        ("smUtil", ctypes.c_uint),
        ("memUtil", ctypes.c_uint),
        ("encUtil", ctypes.c_uint),
        ("decUtil", ctypes.c_uint),
    ]


class NvmlReader:
    """Zero-subprocess NVIDIA GPU power & per-PID utilization reader via nvml.dll."""

    def __init__(self) -> None:
        self._nvml = None
        self._handle = ctypes.c_void_p()
        self._available = False
        self._last_proc_ts = 0
        self._cached_proc_gpu: Dict[int, Tuple[float, float]] = {}  # pid -> (score, timestamp)
        # Where gpu_w came from: "sensor" (driver power reading), "estimated" (only the driver's
        # power-sample buffer, used on cards without a power sensor, e.g. some RTX 4060 boards,
        # where it sits near-flat regardless of load), or "none".
        self.power_source: str = "none"
        self.default_power_limit_w: Optional[float] = None  # board TDP, used to size idle estimates
        self._init_nvml()
        self._read_power_limit()

    def _read_power_limit(self) -> None:
        if not self._available or self._nvml is None:
            return
        for fn in ("nvmlDeviceGetPowerManagementDefaultLimit", "nvmlDeviceGetEnforcedPowerLimit"):
            try:
                mw = ctypes.c_uint()
                if getattr(self._nvml, fn)(self._handle, ctypes.byref(mw)) == 0 and mw.value > 0:
                    self.default_power_limit_w = mw.value / 1000.0
                    return
            except Exception:
                pass

    def _init_nvml(self) -> None:
        for dll_path in (
            r"C:\Windows\System32\nvml.dll",
            r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll",
        ):
            if os.path.exists(dll_path):
                try:
                    lib = ctypes.WinDLL(dll_path)
                    if lib.nvmlInit_v2() == 0:
                        handle = ctypes.c_void_p()
                        if lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) == 0:
                            self._nvml = lib
                            self._handle = handle
                            self._available = True
                            return
                        lib.nvmlShutdown()
                except Exception:
                    pass

    def close(self) -> None:
        if self._available and self._nvml is not None:
            try:
                self._nvml.nvmlShutdown()
            except Exception:
                pass
            self._available = False

    def read_gpu(self) -> Tuple[float, Optional[float], Optional[str], Dict[int, float], str]:
        """Return (gpu_w, gpu_util_pct, pstate, {pid: gpu_score}, mode)."""
        if not self._available or self._nvml is None:
            gpu_w, util, pstate, self.power_source = _fallback_nvidia_smi()
            return gpu_w, util, pstate, {}, "nvidia-smi"

        gpu_w = 0.0
        gpu_util: Optional[float] = None
        pstate: Optional[str] = None
        pid_scores: Dict[int, float] = {}

        try:
            # 1. Power via nvmlDeviceGetPowerUsage or nvmlDeviceGetSamples (type 0 = TOTAL_POWER)
            pw = ctypes.c_uint()
            source = "none"
            if self._nvml.nvmlDeviceGetPowerUsage(self._handle, ctypes.byref(pw)) == 0 and pw.value > 0:
                gpu_w = pw.value / 1000.0
                source = "sensor"
            else:
                val_type = ctypes.c_int()
                count = ctypes.c_uint(0)
                rc = self._nvml.nvmlDeviceGetSamples(
                    self._handle, 0, ctypes.c_ulonglong(0),
                    ctypes.byref(val_type), ctypes.byref(count), None
                )
                if rc == 0 and count.value > 0:
                    arr = (_NvmlSample * count.value)()
                    if self._nvml.nvmlDeviceGetSamples(
                        self._handle, 0, ctypes.c_ulonglong(0),
                        ctypes.byref(val_type), ctypes.byref(count), arr
                    ) == 0 and count.value > 0:
                        vals = [arr[i].sampleValue.uiVal / 1000.0 for i in range(count.value) if arr[i].sampleValue.uiVal > 0]
                        if vals:
                            gpu_w = sum(vals) / len(vals)
                            source = "estimated"
            self.power_source = source

            # 2. Utilization
            util = _NvmlUtilization()
            if self._nvml.nvmlDeviceGetUtilizationRates(self._handle, ctypes.byref(util)) == 0:
                gpu_util = float(util.gpu)

            # 3. Performance state
            ps = ctypes.c_int()
            if self._nvml.nvmlDeviceGetPerformanceState(self._handle, ctypes.byref(ps)) == 0:
                pstate = f"P{ps.value}"

            # 4. Per-process utilization (with dynamic buffer resize for rc == 7)
            buf_size = 128
            pcount = ctypes.c_uint(buf_size)
            parr = (_NvmlProcUtilSample * buf_size)()
            rc_p = self._nvml.nvmlDeviceGetProcessUtilization(
                self._handle, parr, ctypes.byref(pcount), ctypes.c_ulonglong(self._last_proc_ts)
            )
            if rc_p == 7 and pcount.value > 0:
                buf_size = pcount.value + 32
                pcount = ctypes.c_uint(buf_size)
                parr = (_NvmlProcUtilSample * buf_size)()
                rc_p = self._nvml.nvmlDeviceGetProcessUtilization(
                    self._handle, parr, ctypes.byref(pcount), ctypes.c_ulonglong(self._last_proc_ts)
                )

            now_s = time.monotonic()
            if rc_p == 0 and pcount.value > 0:
                max_ts = self._last_proc_ts
                fresh: Dict[int, float] = {}
                for i in range(pcount.value):
                    s = parr[i]
                    if s.timeStamp > max_ts:
                        max_ts = s.timeStamp
                    if s.pid == 0:
                        continue
                    score = float(s.smUtil) + 0.5 * float(s.encUtil) + 0.5 * float(s.decUtil) + 0.25 * float(s.memUtil)
                    if score > 0:
                        fresh[s.pid] = max(fresh.get(s.pid, 0.0), score)
                if max_ts > self._last_proc_ts:
                    self._last_proc_ts = max_ts
                for pid, sc in fresh.items():
                    self._cached_proc_gpu[pid] = (sc, now_s)

            # Keep cached active GPU PIDs for up to 15s to smooth transient gaps
            pid_scores = {
                pid: sc for pid, (sc, ts_seen) in list(self._cached_proc_gpu.items())
                if (now_s - ts_seen) <= 15.0
            }
            for pid in list(self._cached_proc_gpu.keys()):
                if (now_s - self._cached_proc_gpu[pid][1]) > 15.0:
                    del self._cached_proc_gpu[pid]

            return round(gpu_w, 2), gpu_util, pstate, pid_scores, "nvml"
        except Exception:
            fb_w, fb_u, fb_p, self.power_source = _fallback_nvidia_smi()
            return fb_w, fb_u, fb_p, {}, "nvidia-smi"


def _fallback_nvidia_smi() -> Tuple[float, Optional[float], Optional[str], str]:
    """Return (gpu_w, util, pstate, power_source) like NvmlReader.power_source."""
    gpu_w = 0.0
    gpu_util = None
    pstate = None
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=pstate,utilization.gpu,power.draw", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=CREATE_NO_WINDOW
        )
        if res.returncode == 0 and res.stdout.strip():
            parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 1 and parts[0] not in ("", "[N/A]"):
                pstate = parts[0]
            if len(parts) >= 2 and parts[1] not in ("", "[N/A]"):
                gpu_util = float(parts[1])
            if len(parts) >= 3 and parts[2] not in ("", "[N/A]"):
                return float(parts[2]), gpu_util, pstate, "sensor"
    except Exception:
        pass
    source = "none"
    try:
        res_p = subprocess.run(
            ["nvidia-smi", "-q", "-d", "POWER"],
            capture_output=True, text=True, timeout=5, creationflags=CREATE_NO_WINDOW
        )
        if res_p.returncode == 0:
            m = re.search(r"Avg\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*W", res_p.stdout)
            if m:
                gpu_w = float(m.group(1))
                source = "estimated"  # power-sample average: same source as NVML samples
    except Exception:
        pass
    return gpu_w, gpu_util, pstate, source


# --- Win32 Process Enumeration & Memory Helpers ---

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.SetProcessWorkingSetSize.argtypes = [wt.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
kernel32.SetProcessWorkingSetSize.restype = wt.BOOL


def trim_working_set() -> None:
    """Run Python GC and ask Windows to trim unused startup pages from working set."""
    try:
        gc.collect()
        kernel32.SetProcessWorkingSetSize(kernel32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception:
        pass

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_process_ram_mb(pid: Optional[int]) -> Optional[float]:
    """Return WorkingSet RAM in MB for a given PID via psapi."""
    if not pid:
        return None
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not h:
        return None
    try:
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            return round(pmc.WorkingSetSize / (1024.0 * 1024.0), 1)
    finally:
        kernel32.CloseHandle(h)
    return None


def _filetime_to_sec(ft: wt.FILETIME) -> float:
    ticks = (ft.dwHighDateTime << 32) | ft.dwLowDateTime
    return ticks / 10_000_000.0


def _classify_app(exe_lower: str, path_lower: str, gpu_score: float) -> str:
    if exe_lower in BROWSER_EXES:
        return "Browser"
    if any(marker in path_lower for marker in GAME_PATH_MARKERS):
        return "Game"
    if exe_lower in SYSTEM_EXES or path_lower.startswith("c:\\windows\\"):
        return "System"
    if gpu_score >= 15.0 and exe_lower not in FRIENDLY_NAMES:
        return "Game"
    return "App"


def _friendly_name(exe_name: str) -> str:
    low = exe_name.lower()
    if low in FRIENDLY_NAMES:
        return FRIENDLY_NAMES[low]
    stem = exe_name[:-4] if low.endswith(".exe") else exe_name
    return stem


class ProcessMonitor:
    """Attributes total PC wall wattage across running apps, games, browsers, and system."""

    def __init__(self) -> None:
        self._prev_cpu_times: Dict[int, float] = {}
        self._prev_wall_ts: float = time.monotonic()
        self._path_cache: Dict[int, str] = {}
        self._num_cores: int = max(1, os.cpu_count() or 1)

    def _snapshot_processes(self) -> List[Tuple[int, str, float, str]]:
        """Return list of (pid, exe_name, total_cpu_sec, full_path) using Win32 APIs."""
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == INVALID_HANDLE_VALUE:
            return []

        results: List[Tuple[int, str, float, str]] = []
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)

        try:
            ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                pid = pe.th32ProcessID
                exe_name = pe.szExeFile
                if pid > 0:
                    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                    if h:
                        try:
                            c_t, e_t, k_t, u_t = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
                            cpu_s = 0.0
                            if kernel32.GetProcessTimes(h, ctypes.byref(c_t), ctypes.byref(e_t), ctypes.byref(k_t), ctypes.byref(u_t)):
                                cpu_s = _filetime_to_sec(k_t) + _filetime_to_sec(u_t)

                            full_path = self._path_cache.get(pid)
                            if full_path is None:
                                buf = ctypes.create_unicode_buffer(512)
                                size = wt.DWORD(512)
                                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                                    full_path = buf.value
                                else:
                                    full_path = ""
                                self._path_cache[pid] = full_path

                            results.append((pid, exe_name, cpu_s, full_path))
                        finally:
                            kernel32.CloseHandle(h)
                ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            kernel32.CloseHandle(snap)

        return results

    def sample_and_attribute(
        self,
        cpu_w: float,
        gpu_w: float,
        overhead_w: float,
        psu_eff: float,
        wall_w: float,
        gpu_pid_scores: Dict[int, float],
    ) -> List[Dict[str, Any]]:
        """Compute per-app CPU/GPU/Wall wattage attribution conserving 100% of wall_w."""
        now_mono = time.monotonic()
        elapsed = max(0.5, now_mono - self._prev_wall_ts)
        self._prev_wall_ts = now_mono

        procs = self._snapshot_processes()
        active_pids = set()
        new_cpu_times: Dict[int, float] = {}

        # Group by normalized app display name
        grouped: Dict[str, Dict[str, Any]] = {}

        for pid, exe_name, cpu_s, full_path in procs:
            active_pids.add(pid)
            new_cpu_times[pid] = cpu_s
            prev_s = self._prev_cpu_times.get(pid)
            delta_s = max(0.0, cpu_s - prev_s) if prev_s is not None else 0.0
            cpu_pct = min(100.0, (delta_s / (elapsed * self._num_cores)) * 100.0)
            gpu_score = gpu_pid_scores.get(pid, 0.0)

            exe_low = exe_name.lower()
            path_low = full_path.lower()
            cat = _classify_app(exe_low, path_low, gpu_score)

            # Collapse low-level OS services into System & Idle directly
            if cat == "System" and exe_low in SYSTEM_EXES:
                app_key = "System & Idle"
            else:
                app_key = _friendly_name(exe_name)

            entry = grouped.get(app_key)
            if entry is None:
                entry = {
                    "app_name": app_key,
                    "category": cat if app_key != "System & Idle" else "System",
                    "cpu_pct": 0.0,
                    "gpu_score": 0.0,
                    "proc_count": 0,
                }
                grouped[app_key] = entry
            elif cat == "Game":
                entry["category"] = "Game"

            entry["cpu_pct"] += cpu_pct
            entry["gpu_score"] += gpu_score
            entry["proc_count"] += 1

        # Clean dead PIDs from caches
        self._prev_cpu_times = new_cpu_times
        for dead_pid in list(self._path_cache.keys()):
            if dead_pid not in active_pids:
                del self._path_cache[dead_pid]

        # Ensure System & Idle exists to absorb baseline + overhead
        sys_entry = grouped.setdefault(
            "System & Idle",
            {"app_name": "System & Idle", "category": "System", "cpu_pct": 0.0, "gpu_score": 0.0, "proc_count": 1},
        )

        # Attribute CPU watts: reserve idle floor to System & Idle, split active CPU power by cpu_pct
        cpu_floor = min(cpu_w, 5.0)
        cpu_dynamic = max(0.0, cpu_w - cpu_floor)
        total_cpu_pct = sum(e["cpu_pct"] for e in grouped.values())

        # Attribute GPU watts: reserve idle floor to System & Idle, split active GPU power by gpu_score
        gpu_floor = min(gpu_w, 8.0)
        gpu_dynamic = max(0.0, gpu_w - gpu_floor)
        total_gpu_score = sum(e["gpu_score"] for e in grouped.values())

        cal_scale = (wall_w / max(1e-6, (cpu_w + gpu_w + overhead_w) / psu_eff)) if (cpu_w + gpu_w + overhead_w) > 0 else 1.0

        attributed: List[Dict[str, Any]] = []
        for app_name, e in grouped.items():
            if app_name == "System & Idle":
                c_w = cpu_floor + (cpu_dynamic * (e["cpu_pct"] / total_cpu_pct) if total_cpu_pct > 0.1 else cpu_dynamic)
                g_w = gpu_floor + (gpu_dynamic * (e["gpu_score"] / total_gpu_score) if total_gpu_score > 0.1 else gpu_dynamic)
                dc_w = c_w + g_w + overhead_w
            else:
                if e["cpu_pct"] < 0.05 and e["gpu_score"] < 0.1:
                    continue
                c_w = cpu_dynamic * (e["cpu_pct"] / total_cpu_pct) if total_cpu_pct > 0.1 else 0.0
                g_w = gpu_dynamic * (e["gpu_score"] / total_gpu_score) if total_gpu_score > 0.1 else 0.0
                dc_w = c_w + g_w

            app_wall_w = (dc_w / psu_eff) * cal_scale
            if app_wall_w < 0.15 and app_name != "System & Idle":
                # Fold tiny sub-0.15W rounding into System & Idle
                sys_entry["_extra_wall"] = sys_entry.get("_extra_wall", 0.0) + app_wall_w
                continue

            attributed.append(
                {
                    "app_name": app_name,
                    "category": e["category"],
                    "proc_count": e["proc_count"],
                    "cpu_pct": round(e["cpu_pct"], 1),
                    "gpu_pct": round(min(100.0, e["gpu_score"]), 1),
                    "cpu_w": round(c_w, 2),
                    "gpu_w": round(g_w, 2),
                    "wall_w": round(app_wall_w, 2),
                }
            )

        # Add any folded tiny watts to System & Idle
        extra = sys_entry.get("_extra_wall", 0.0)
        if extra > 0:
            for item in attributed:
                if item["app_name"] == "System & Idle":
                    item["wall_w"] = round(item["wall_w"] + extra, 2)
                    break

        attributed.sort(key=lambda x: x["wall_w"], reverse=True)
        return attributed
