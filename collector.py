# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

import json
import os
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from db import (
    DATA_DIR,
    get_db_stats,
    get_min_gpu_w_in_pstate,
    insert_sample_and_apps,
    list_backups,
    maintain_db,
    maybe_create_daily_backup,
)
from process_monitor import NvmlReader, ProcessMonitor, get_process_ram_mb, trim_working_set
from tariff import estimate_wall_watts

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


class GpuEstimateCorrector:
    """Automatic correction for GPUs without a power sensor.

    On such cards the driver's power-sample estimate tracks load but rides on a fixed floor that
    is far above real idle draw (an RTX 4060 reads ~52 W in P8, where real boards use ~8-10 W).
    The floor is learned as the lowest estimate seen in P8 (the deepest idle state) and shifted
    down to a typical idle figure of 8 % of the board's default power limit. Load changes are kept.
    A manual correction (hardware.gpu_correction_watts > 0), measured with a wall meter, wins.
    """

    IDLE_SHARE_OF_TDP = 0.08
    FALLBACK_IDLE_W = 10.0

    def __init__(self, power_limit_w: Optional[float]) -> None:
        self._path = DATA_DIR / "gpu_estimate.json"
        self.idle_ref_w = (
            max(5.0, min(40.0, power_limit_w * self.IDLE_SHARE_OF_TDP)) if power_limit_w else self.FALLBACK_IDLE_W
        )
        self.floor_w: Optional[float] = self._load()
        if self.floor_w is None:
            # First run: seed from history. Samples written before this file existed are the
            # driver's uncorrected estimates, so their P8 minimum is the floor.
            try:
                seed = get_min_gpu_w_in_pstate("P8")
                if seed and seed > self.idle_ref_w:
                    self.floor_w = round(seed, 2)
                    self._save()
            except Exception:
                pass

    def _load(self) -> Optional[float]:
        try:
            v = json.loads(self._path.read_text(encoding="utf-8")).get("p8_floor_w")
            return float(v) if v and float(v) > 0 else None
        except Exception:
            return None

    def _save(self) -> None:
        try:
            data: Dict[str, Any] = {}
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
            except Exception:
                pass
            # Record when automatic correction began, so `tracker.py correct-gpu-history` knows which samples predate it.
            data.setdefault("since_epoch", time.time())
            data.update({"p8_floor_w": self.floor_w, "idle_ref_w": self.idle_ref_w})
            self._path.write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass

    def observe(self, raw_w: float, pstate: Optional[str]) -> None:
        if pstate == "P8" and raw_w > 0 and (self.floor_w is None or raw_w < self.floor_w - 0.05):
            self.floor_w = round(raw_w, 2)
            self._save()

    def correction(self, manual_w: float) -> Tuple[float, str]:
        """Return (watts to subtract, mode) where mode is manual, auto or learning."""
        if manual_w > 0:
            return manual_w, "manual"
        if self.floor_w is None:
            return 0.0, "learning"  # no P8 reading yet; leave the estimate as is
        return max(0.0, self.floor_w - self.idle_ref_w), "auto"


class PowerCollector:
    """Continuously samples CPU + GPU + per-app power and records to SQLite with minimal RAM."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.interval_s = max(2, int(config.get("poll_interval_seconds", 10)))
        self.dll_path = config.get("lhm_dll_path", "")
        self.detail_mode_enabled = bool(config.get("detail_mode_enabled", True))
        self.retention_days = int(config.get("raw_sample_retention_days", 90))

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._helper_proc: Optional[subprocess.Popen] = None
        self._helper_stderr: "deque[str]" = deque(maxlen=20)
        self._helper_mode: str = "init"
        self._gpu_mode: str = "init"
        self._nvml = NvmlReader()
        self._gpu_corr = GpuEstimateCorrector(self._nvml.default_power_limit_w)
        self._proc_mon = ProcessMonitor()

        self.paused: bool = False
        self._resume_reset_needed: bool = False
        self.latest_reading: Dict[str, Any] = {}
        self.latest_apps: List[Dict[str, Any]] = []
        self.last_error: Optional[str] = None
        self._sample_counter = 0
        self._health_cache: Optional[tuple] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._terminate_helper()
        self._nvml.close()
        if self._thread:
            self._thread.join(timeout=5)

    def set_paused(self, paused: bool) -> bool:
        was_paused = self.paused
        self.paused = bool(paused)
        if was_paused and not self.paused:
            self._resume_reset_needed = True
        return self.paused

    def _terminate_helper(self) -> None:
        if self._helper_proc and self._helper_proc.poll() is None:
            try:
                self._helper_proc.terminate()
                self._helper_proc.wait(timeout=2)
            except Exception:
                try:
                    self._helper_proc.kill()
                except Exception:
                    pass
        self._helper_proc = None

    def reload_config(self, new_config: Dict[str, Any]) -> None:
        old_interval = self.interval_s
        self.config = new_config
        self.interval_s = max(2, int(new_config.get("poll_interval_seconds", 10)))
        self.detail_mode_enabled = bool(new_config.get("detail_mode_enabled", True))
        self.retention_days = int(new_config.get("raw_sample_retention_days", 90))
        if self.interval_s != old_interval:
            self._terminate_helper()

    def get_health(self) -> Dict[str, Any]:
        # Process RAM, DB size/row count and the backups folder change slowly; refreshing them
        # at most every 30 s keeps the per-poll cost of /api/live and /api/stats near zero.
        now = time.monotonic()
        cached = self._health_cache
        if cached is not None and (now - cached[0]) < 30.0:
            return {**cached[1], "paused": self.paused, "cpu_mode": self._helper_mode, "gpu_mode": self._gpu_mode,
                    "gpu_power_source": self._nvml.power_source}
        health = self._compute_health()
        self._health_cache = (now, health)
        return health

    def _compute_health(self) -> Dict[str, Any]:
        tracker_ram = get_process_ram_mb(os.getpid()) or 0.0
        helper_pid = self._helper_proc.pid if (self._helper_proc and self._helper_proc.poll() is None) else None
        helper_ram = get_process_ram_mb(helper_pid) or 0.0
        db_info = get_db_stats()
        backups = list_backups()
        return {
            "tracker_ram_mb": tracker_ram,
            "helper_ram_mb": helper_ram,
            "total_ram_mb": round(tracker_ram + helper_ram, 1),
            "db_size_kb": db_info["db_size_kb"],
            "sample_count": db_info["sample_count"],
            "cpu_mode": self._helper_mode,
            "gpu_mode": self._gpu_mode,
            "gpu_power_source": self._nvml.power_source,
            "paused": self.paused,
            "data_dir": str(DATA_DIR),
            "last_backup": backups[0]["created_at"] if backups else None,
        }

    def _find_lhm_dir(self) -> str:
        if self.dll_path and os.path.exists(self.dll_path):
            return str(Path(self.dll_path).parent)
        winget_root = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if winget_root.exists():
            for match in winget_root.rglob("LibreHardwareMonitorLib.dll"):
                self.dll_path = str(match)
                return str(match.parent)
        return ""

    def _spawn_cpu_stream(self) -> Optional[subprocess.Popen]:
        root = Path(__file__).parent
        exe_path = root / "bin" / "CpuSensorHelper.exe"
        lhm_dir = self._find_lhm_dir()

        if exe_path.exists() and lhm_dir:
            cmd = [str(exe_path), lhm_dir, str(self.interval_s)]
            self._helper_mode = "native-cs"
        else:
            script_path = root / "scripts" / "cpu_sensor_stream.ps1"
            cmd = [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-DllPath",
                self.dll_path,
                "-IntervalSeconds",
                str(self.interval_s),
            ]
            self._helper_mode = "powershell-fallback"

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as exc:
            self.last_error = f"Failed to start CPU sensor helper: {exc}"
            return None
        # Drain stderr continuously. Left unread, a chatty helper fills the pipe and blocks on its
        # next write, which stalls stdout and therefore every reading.
        self._helper_stderr = deque(maxlen=20)
        threading.Thread(target=self._drain_stderr, args=(proc, self._helper_stderr), daemon=True).start()
        return proc

    @staticmethod
    def _drain_stderr(proc: subprocess.Popen, sink: "deque[str]") -> None:
        try:
            for line in proc.stderr:  # type: ignore[union-attr]
                line = line.strip()
                if line:
                    sink.append(line)
        except Exception:
            pass

    def _run_loop(self) -> None:
        last_ts = time.monotonic()
        backup_checked_day = ""  # one check per calendar day, not once per tracker start

        while not self._stop_event.is_set():
            if self._helper_proc is None or self._helper_proc.poll() is not None:
                self._helper_proc = self._spawn_cpu_stream()
                if self._helper_proc is None:
                    time.sleep(self.interval_s)
                    continue

            line = self._helper_proc.stdout.readline() if self._helper_proc.stdout else ""
            if not line:
                # Helper ended (stdout closed). Report its last error lines, and make sure it is
                # gone so the next pass starts a fresh one instead of reading a dead pipe.
                if self._helper_stderr:
                    self.last_error = " | ".join(list(self._helper_stderr)[-3:])
                self._terminate_helper()
                time.sleep(2)
                continue

            line = line.strip()
            if not line.startswith("{"):
                continue

            try:
                cpu_data = json.loads(line)
            except json.JSONDecodeError:
                continue

            now_mono = time.monotonic()
            if self._resume_reset_needed:
                last_ts = now_mono
                self._resume_reset_needed = False

            if self.paused:
                last_ts = now_mono
                continue

            cpu_w = float(cpu_data.get("cpu_package_w") or 0.0)
            cpu_load = cpu_data.get("cpu_load_pct")
            gpu_w, gpu_util, gpu_pstate, gpu_pid_scores, gpu_mode = self._nvml.read_gpu()
            self._gpu_mode = gpu_mode
            gpu_source = self._nvml.power_source

            elapsed = min(max(1.0, now_mono - last_ts), self.interval_s * 3.0)
            last_ts = now_mono

            hw_cfg = self.config.get("hardware", {})
            gpu_reported_w = gpu_w
            gpu_corr_w, gpu_corr_mode = 0.0, "none"
            if gpu_source == "estimated":
                # No real power sensor: learn the idle floor, then subtract the manual or automatic correction.
                self._gpu_corr.observe(gpu_w, gpu_pstate)
                gpu_corr_w, gpu_corr_mode = self._gpu_corr.correction(
                    float(hw_cfg.get("gpu_correction_watts", 0.0) or 0.0)
                )
                gpu_w = max(0.0, gpu_w - gpu_corr_w)
            wall_w, overhead_w, psu_eff = estimate_wall_watts(cpu_w, gpu_w, hw_cfg)

            apps: List[Dict[str, Any]] = []
            if self.detail_mode_enabled:
                apps = self._proc_mon.sample_and_attribute(
                    cpu_w=cpu_w,
                    gpu_w=gpu_w,
                    overhead_w=overhead_w,
                    psu_eff=psu_eff,
                    wall_w=wall_w,
                    gpu_pid_scores=gpu_pid_scores,
                )

            now_dt = datetime.now()
            now_epoch = now_dt.timestamp()
            now_iso = now_dt.isoformat(timespec="seconds")
            for a in apps:
                a["last_seen_epoch"] = now_epoch
                a["last_seen_ts"] = now_iso

            insert_sample_and_apps(
                ts=now_dt,
                interval_s=elapsed,
                cpu_w=cpu_w,
                gpu_w=gpu_w,
                overhead_w=overhead_w,
                wall_w=wall_w,
                gpu_util=gpu_util,
                gpu_pstate=gpu_pstate,
                apps=apps,
            )

            self.latest_reading = {
                "ts": now_dt.isoformat(timespec="seconds"),
                "cpu_name": cpu_data.get("cpu_name", ""),
                "cpu_w": round(cpu_w, 2),
                "cpu_load_pct": cpu_load,
                "gpu_w": round(gpu_w, 2),
                "gpu_reported_w": round(gpu_reported_w, 2),
                "gpu_power_source": gpu_source,
                "gpu_correction_w": round(gpu_corr_w, 2),
                "gpu_correction_mode": gpu_corr_mode,
                "gpu_idle_ref_w": round(self._gpu_corr.idle_ref_w, 1),
                "overhead_w": overhead_w,
                "psu_eff": psu_eff,
                "wall_w": wall_w,
                "gpu_util": gpu_util,
                "gpu_pstate": gpu_pstate,
            }
            self.latest_apps = apps
            self.last_error = None

            today = now_dt.strftime("%Y-%m-%d")
            if backup_checked_day != today:
                backup_checked_day = today
                try:
                    maybe_create_daily_backup()
                except Exception:
                    pass

            self._sample_counter += 1
            if self._sample_counter == 2 or self._sample_counter % 60 == 0:
                trim_working_set()
            if self._sample_counter % 360 == 0:
                try:
                    maintain_db(self.retention_days)
                except Exception:
                    pass
