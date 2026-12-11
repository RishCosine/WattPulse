# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

"""Auto Power Saver.

When nobody has touched the PC for a while and no remote-desktop session is streaming, switch
Windows to the Power saver plan; switch back to the user's normal plan as soon as there is input
or a remote session becomes busy. The PC never sleeps: before the first switch the Power saver
plan is set to never sleep/hibernate and to keep USB and Wi-Fi at full power (on AC), so remote
tools such as StarDesk stay connected.

Uses powrprof/user32 directly (no process spawned per check). Changing plan values needs the
tracker to run elevated, which the WattPulse scheduled task does.
"""

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any, Deque, Dict, List, Optional, Tuple

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"
POWER_SAVER_GUID = "a1841308-3541-4fab-bc81-f71556f20b4a"

# Remote-desktop hosts. While one of them uses CPU (encoding the screen), the PC counts as in use.
DEFAULT_REMOTE_APPS = [
    "stardeskserver.exe",
    "anydesk.exe",
    "teamviewer.exe",
    "teamviewer_service.exe",
    "rustdesk.exe",
    "parsecd.exe",
    "sunshine.exe",
    "remoting_host.exe",  # Chrome Remote Desktop
]

# Values written to the Power saver plan (AC only) before it is ever used.
# (subgroup, setting, value)
_SAVER_SAFETY = [
    ("SUB_SLEEP", "STANDBYIDLE", 0),                                    # never sleep
    ("SUB_SLEEP", "HIBERNATEIDLE", 0),                                  # never hibernate
    ("SUB_SLEEP", "7bc4a2f9-d8fc-4469-b07b-33eb785aaca0", 0),           # unattended sleep: never
    ("SUB_SLEEP", "HYBRIDSLEEP", 0),
    ("2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226", 0),  # USB selective suspend off
    ("19cbb8fa-5279-450e-9fac-8a3d5fedd0c1", "12bbebe6-58d6-4636-95bb-3217ef867c1a", 0),  # Wi-Fi: maximum performance
]

MIN_IDLE_MINUTES = 1
MAX_IDLE_MINUTES = 120
CHECK_INTERVAL_S = 10.0
REMOTE_CPU_PCT = 1.0  # share of the whole CPU (all cores) that means a remote session is streaming


def normalize_power_saver_config(raw: Any) -> Dict[str, Any]:
    cfg = dict(raw) if isinstance(raw, dict) else {}
    try:
        idle = int(cfg.get("idle_minutes", 5))
    except (TypeError, ValueError):
        idle = 5
    apps = cfg.get("remote_apps")
    if not isinstance(apps, list) or not apps:
        apps = list(DEFAULT_REMOTE_APPS)
    return {
        "enabled": bool(cfg.get("enabled", False)),
        "idle_minutes": max(MIN_IDLE_MINUTES, min(MAX_IDLE_MINUTES, idle)),
        "remote_apps": [str(a).strip().lower() for a in apps if str(a).strip()][:32],
    }


# --- Win32 -------------------------------------------------------------------------------------
# Own WinDLL instances so the restype/argtypes set here do not change other modules' bindings.

class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> "_GUID":
        h = text.replace("-", "")
        g = cls()
        g.Data1, g.Data2, g.Data3 = int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16)
        for i in range(8):
            g.Data4[i] = int(h[16 + i * 2:18 + i * 2], 16)
        return g

    def __str__(self) -> str:
        d4 = bytes(self.Data4).hex()
        return f"{self.Data1:08x}-{self.Data2:04x}-{self.Data3:04x}-{d4[:4]}-{d4[4:]}"


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


_SUPPORTED = os.name == "nt"
if _SUPPORTED:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _pwr = ctypes.WinDLL("powrprof", use_last_error=True)

    _u32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
    _u32.GetLastInputInfo.restype = wt.BOOL
    _u32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _u32.GetSystemMetrics.restype = ctypes.c_int
    _k32.GetTickCount.restype = wt.DWORD
    _k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    _k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    _k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _k32.Process32FirstW.restype = wt.BOOL
    _k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _k32.Process32NextW.restype = wt.BOOL
    _k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _k32.OpenProcess.restype = wt.HANDLE
    _k32.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(wt.FILETIME)] * 4
    _k32.GetProcessTimes.restype = wt.BOOL
    _k32.CloseHandle.argtypes = [wt.HANDLE]
    _k32.CloseHandle.restype = wt.BOOL
    _k32.LocalFree.argtypes = [ctypes.c_void_p]
    _k32.LocalFree.restype = ctypes.c_void_p
    _pwr.PowerGetActiveScheme.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.POINTER(_GUID))]
    _pwr.PowerGetActiveScheme.restype = wt.DWORD
    _pwr.PowerSetActiveScheme.argtypes = [wt.HANDLE, ctypes.POINTER(_GUID)]
    _pwr.PowerSetActiveScheme.restype = wt.DWORD

_INVALID_HANDLE = ctypes.c_void_p(-1).value
_TH32CS_SNAPPROCESS = 0x2
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SM_REMOTESESSION = 0x1000


def idle_seconds() -> float:
    lii = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
    if not _u32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    # Both are 32-bit millisecond tick counts; mask so the 49.7-day wrap-around stays correct.
    return ((_k32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0


def get_active_scheme() -> Optional[str]:
    ptr = ctypes.POINTER(_GUID)()
    if _pwr.PowerGetActiveScheme(None, ctypes.byref(ptr)) != 0 or not ptr:
        return None
    try:
        return str(ptr.contents)
    finally:
        _k32.LocalFree(ctypes.cast(ptr, ctypes.c_void_p))


def set_active_scheme(guid: str) -> None:
    rc = _pwr.PowerSetActiveScheme(None, ctypes.byref(_GUID.parse(guid)))
    if rc != 0:
        raise OSError(rc, f"PowerSetActiveScheme failed (error {rc})")


def _filetime_s(ft: wt.FILETIME) -> float:
    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 10_000_000.0


def remote_apps_cpu_seconds(names: List[str]) -> Tuple[float, List[str]]:
    """Total CPU seconds used so far by the named processes, and which of them are running."""
    wanted = set(names)
    total, found = 0.0, []
    snap = _k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snap or snap == _INVALID_HANDLE:
        return 0.0, []
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = _k32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            exe = pe.szExeFile.lower()
            if exe in wanted:
                h = _k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pe.th32ProcessID)
                if h:
                    try:
                        c, e, k, u = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
                        if _k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
                            total += _filetime_s(k) + _filetime_s(u)
                            if exe not in found:
                                found.append(exe)
                    finally:
                        _k32.CloseHandle(h)
            ok = _k32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        _k32.CloseHandle(snap)
    return total, found


def prepare_saver_plan() -> None:
    """Make the Power saver plan safe for unattended remote access. Needs administrator rights."""
    for sub, setting, value in _SAVER_SAFETY:
        r = subprocess.run(
            ["powercfg", "/setacvalueindex", POWER_SAVER_GUID, sub, setting, str(value)],
            capture_output=True, text=True, timeout=15, creationflags=CREATE_NO_WINDOW,
        )
        if r.returncode != 0:
            msg = (r.stdout or r.stderr or "").strip() or f"exit code {r.returncode}"
            raise PermissionError(f"Could not prepare the Power saver plan ({msg}). Run WattPulse as administrator.")


# --- Controller --------------------------------------------------------------------------------

class PowerSaver:
    def __init__(self, config: Dict[str, Any]) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cfg = normalize_power_saver_config(config.get("power_saver"))
        self._prepared = False
        self._normal_plan: Optional[str] = None
        self._we_switched = False  # only undo a saver switch this controller made
        self._first_enabled_tick = True
        self._last_cpu: Optional[Tuple[float, float]] = None  # (cpu seconds, monotonic time)
        self._cores = max(1, os.cpu_count() or 1)
        self.history: Deque[Dict[str, Any]] = deque(maxlen=30)
        self.status: Dict[str, Any] = {"mode": "off", "error": None, "idle_s": 0, "remote_active": False,
                                       "remote_apps_running": [], "last_switch": None, "reason": ""}

    # Public API --------------------------------------------------------------------------------
    def start(self) -> None:
        if not _SUPPORTED or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="power-saver", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread and put the user's normal plan back."""
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._restore_normal("WattPulse closing")

    def reload_config(self, config: Dict[str, Any]) -> None:
        with self._lock:
            was_enabled = self._cfg["enabled"]
            self._cfg = normalize_power_saver_config(config.get("power_saver"))
        if was_enabled and not self._cfg["enabled"]:
            self._restore_normal("Auto power saver turned off")
        self._wake.set()  # re-evaluate now instead of after the current wait

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            cfg = dict(self._cfg)
            st = dict(self.status)
        return {
            "supported": _SUPPORTED,
            "enabled": cfg["enabled"],
            "idle_minutes": cfg["idle_minutes"],
            **st,
            "history": list(self.history)[-10:],
        }

    # Internals ---------------------------------------------------------------------------------
    def _log(self, event: str, **extra: Any) -> None:
        entry = {"ts": datetime.now().isoformat(timespec="seconds"), "event": event, **extra}
        self.history.append(entry)

    def _set_status(self, **kv: Any) -> None:
        with self._lock:
            self.status.update(kv)

    def _restore_normal(self, why: str) -> None:
        if not _SUPPORTED or not self._we_switched:
            self._set_status(mode="off")
            return
        target = self._normal_plan or BALANCED_GUID
        try:
            if get_active_scheme() == POWER_SAVER_GUID:
                set_active_scheme(target)
            self._we_switched = False
            self._log("normal", reason=why)
            self._set_status(mode="off", last_switch=datetime.now().isoformat(timespec="seconds"), reason=why)
        except Exception as exc:
            self._set_status(error=f"Could not restore the normal power plan: {exc}")

    def _remote_busy(self, names: List[str]) -> Tuple[bool, List[str]]:
        if _u32.GetSystemMetrics(_SM_REMOTESESSION):
            return True, ["Remote Desktop (RDP)"]
        cpu_s, running = remote_apps_cpu_seconds(names)
        now = time.monotonic()
        busy = False
        if self._last_cpu is not None:
            d_cpu = max(0.0, cpu_s - self._last_cpu[0])
            d_t = max(0.001, now - self._last_cpu[1])
            busy = (d_cpu / d_t / self._cores * 100.0) >= REMOTE_CPU_PCT
        self._last_cpu = (cpu_s, now)
        return busy, running

    def _tick(self) -> None:
        with self._lock:
            cfg = dict(self._cfg)
        idle = idle_seconds()
        remote, running = self._remote_busy(cfg["remote_apps"])
        self._set_status(idle_s=int(idle), remote_active=remote, remote_apps_running=running)

        if not cfg["enabled"]:
            self._set_status(mode="off", error=None)
            return

        if not self._prepared:
            try:
                prepare_saver_plan()
                self._prepared = True
                self._log("prepared", reason="Power saver plan set to never sleep, USB and Wi-Fi kept powered")
            except Exception as exc:
                self._set_status(mode="off", error=str(exc))
                return

        active = get_active_scheme()
        if self._first_enabled_tick:
            self._first_enabled_tick = False
            if active == POWER_SAVER_GUID:
                # A previous WattPulse run (crash, reboot) left saver on; take it over so input restores normal.
                self._we_switched = True
        if active and active != POWER_SAVER_GUID:
            self._normal_plan = active  # remember the user's own plan (Balanced, High performance, ...)

        in_use = idle < cfg["idle_minutes"] * 60 or remote
        want_saver = not in_use
        if want_saver and active != POWER_SAVER_GUID:
            set_active_scheme(POWER_SAVER_GUID)
            self._we_switched = True
            why = f"No input for {int(idle // 60)} min, no remote session"
            self._log("saver", reason=why, idle_s=int(idle))
            self._set_status(last_switch=datetime.now().isoformat(timespec="seconds"), reason=why)
        elif not want_saver and active == POWER_SAVER_GUID and self._we_switched:
            set_active_scheme(self._normal_plan or BALANCED_GUID)
            self._we_switched = False
            why = "Remote session active" if remote else "Input detected"
            self._log("normal", reason=why, idle_s=int(idle))
            self._set_status(last_switch=datetime.now().isoformat(timespec="seconds"), reason=why)

        self._set_status(mode="saver" if get_active_scheme() == POWER_SAVER_GUID else "normal", error=None)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as exc:  # never let the thread die; show the problem in the UI
                self._set_status(error=f"Power saver: {exc}")
            self._wake.wait(CHECK_INTERVAL_S)
            self._wake.clear()
