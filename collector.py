import json
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from db import get_db_stats, insert_sample_and_apps, maintain_db
from process_monitor import NvmlReader, ProcessMonitor, get_process_ram_mb, trim_working_set
from tariff import estimate_wall_watts

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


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
        self._helper_mode: str = "init"
        self._gpu_mode: str = "init"
        self._nvml = NvmlReader()
        self._proc_mon = ProcessMonitor()

        self.latest_reading: Dict[str, Any] = {}
        self.latest_apps: List[Dict[str, Any]] = []
        self.last_error: Optional[str] = None
        self._sample_counter = 0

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
        tracker_ram = get_process_ram_mb(os.getpid()) or 0.0
        helper_pid = self._helper_proc.pid if (self._helper_proc and self._helper_proc.poll() is None) else None
        helper_ram = get_process_ram_mb(helper_pid) or 0.0
        db_info = get_db_stats()
        return {
            "tracker_ram_mb": tracker_ram,
            "helper_ram_mb": helper_ram,
            "total_ram_mb": round(tracker_ram + helper_ram, 1),
            "db_size_kb": db_info["db_size_kb"],
            "sample_count": db_info["sample_count"],
            "cpu_mode": self._helper_mode,
            "gpu_mode": self._gpu_mode,
        }

    def _spawn_cpu_stream(self) -> Optional[subprocess.Popen]:
        root = Path(__file__).parent
        exe_path = root / "bin" / "CpuSensorHelper.exe"
        lhm_dir = str(Path(self.dll_path).parent) if self.dll_path else ""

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
            return subprocess.Popen(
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

    def _run_loop(self) -> None:
        last_ts = time.monotonic()

        while not self._stop_event.is_set():
            if self._helper_proc is None or self._helper_proc.poll() is not None:
                self._helper_proc = self._spawn_cpu_stream()
                if self._helper_proc is None:
                    time.sleep(self.interval_s)
                    continue

            line = self._helper_proc.stdout.readline() if self._helper_proc.stdout else ""
            if not line:
                err = ""
                if self._helper_proc and self._helper_proc.stderr:
                    try:
                        err = self._helper_proc.stderr.read().strip()
                    except Exception:
                        pass
                if err:
                    self.last_error = err
                time.sleep(2)
                continue

            line = line.strip()
            if not line.startswith("{"):
                continue

            try:
                cpu_data = json.loads(line)
            except json.JSONDecodeError:
                continue

            cpu_w = float(cpu_data.get("cpu_package_w") or 0.0)
            cpu_load = cpu_data.get("cpu_load_pct")
            gpu_w, gpu_util, gpu_pstate, gpu_pid_scores, gpu_mode = self._nvml.read_gpu()
            self._gpu_mode = gpu_mode

            now_mono = time.monotonic()
            elapsed = min(max(1.0, now_mono - last_ts), self.interval_s * 3.0)
            last_ts = now_mono

            hw_cfg = self.config.get("hardware", {})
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
                "overhead_w": overhead_w,
                "psu_eff": psu_eff,
                "wall_w": wall_w,
                "gpu_util": gpu_util,
                "gpu_pstate": gpu_pstate,
            }
            self.latest_apps = apps
            self.last_error = None

            self._sample_counter += 1
            if self._sample_counter == 2 or self._sample_counter % 60 == 0:
                trim_working_set()
            if self._sample_counter % 360 == 0:  # ~once per hour at 10s interval
                try:
                    maintain_db(self.retention_days)
                except Exception:
                    pass
