import json
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from db import insert_sample

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def read_nvidia_gpu_power() -> Tuple[float, Optional[float], Optional[str]]:
    """Return (gpu_watts, gpu_util_pct, pstate) via nvidia-smi."""
    gpu_w = 0.0
    gpu_util = None
    pstate = None

    try:
        res_state = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=pstate,utilization.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        if res_state.returncode == 0 and res_state.stdout.strip():
            parts = [p.strip() for p in res_state.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 1 and parts[0] and parts[0] != "[N/A]":
                pstate = parts[0]
            if len(parts) >= 2 and parts[1] not in ("", "[N/A]"):
                try:
                    gpu_util = float(parts[1])
                except ValueError:
                    pass
            if len(parts) >= 3 and parts[2] not in ("", "[N/A]"):
                try:
                    gpu_w = float(parts[2])
                    return gpu_w, gpu_util, pstate
                except ValueError:
                    pass
    except Exception:
        pass

    # Fallback: parse Power Samples Avg from `nvidia-smi -q -d POWER`
    try:
        res_pow = subprocess.run(
            ["nvidia-smi", "-q", "-d", "POWER"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        if res_pow.returncode == 0:
            match = re.search(r"Avg\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*W", res_pow.stdout)
            if match:
                gpu_w = float(match.group(1))
    except Exception:
        pass

    return gpu_w, gpu_util, pstate


class PowerCollector:
    """Continuously samples CPU + GPU power and records estimated wall wattage to SQLite."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.interval_s = max(2, int(config.get("poll_interval_seconds", 10)))
        self.overhead_w = float(config.get("system_overhead_watts", 18.0))
        self.psu_eff = max(0.5, min(1.0, float(config.get("psu_efficiency", 0.88))))
        self.dll_path = config.get("lhm_dll_path", "")

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ps_proc: Optional[subprocess.Popen] = None
        self.latest_reading: Dict[str, Any] = {}
        self.last_error: Optional[str] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._ps_proc and self._ps_proc.poll() is None:
            try:
                self._ps_proc.terminate()
            except Exception:
                pass
        if self._thread:
            self._thread.join(timeout=5)

    def _spawn_cpu_stream(self) -> Optional[subprocess.Popen]:
        script_path = Path(__file__).parent / "scripts" / "cpu_sensor_stream.ps1"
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
            self.last_error = f"Failed to start CPU sensor stream: {exc}"
            return None

    def _run_loop(self) -> None:
        last_ts = time.monotonic()

        while not self._stop_event.is_set():
            if self._ps_proc is None or self._ps_proc.poll() is not None:
                self._ps_proc = self._spawn_cpu_stream()
                if self._ps_proc is None:
                    time.sleep(self.interval_s)
                    continue

            line = self._ps_proc.stdout.readline() if self._ps_proc.stdout else ""
            if not line:
                err = ""
                if self._ps_proc.stderr:
                    err = self._ps_proc.stderr.read().strip()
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
            gpu_w, gpu_util, gpu_pstate = read_nvidia_gpu_power()

            now_mono = time.monotonic()
            # Cap interval to avoid inflating kWh after PC sleep/hibernate
            elapsed = min(max(1.0, now_mono - last_ts), self.interval_s * 3.0)
            last_ts = now_mono

            dc_total_w = cpu_w + gpu_w + self.overhead_w
            wall_w = dc_total_w / self.psu_eff
            now_dt = datetime.now()

            insert_sample(
                ts=now_dt,
                interval_s=elapsed,
                cpu_w=cpu_w,
                gpu_w=gpu_w,
                overhead_w=self.overhead_w,
                wall_w=wall_w,
                gpu_util=gpu_util,
                gpu_pstate=gpu_pstate,
            )

            self.latest_reading = {
                "ts": now_dt.isoformat(timespec="seconds"),
                "cpu_name": cpu_data.get("cpu_name", ""),
                "cpu_w": round(cpu_w, 2),
                "gpu_w": round(gpu_w, 2),
                "overhead_w": round(self.overhead_w, 2),
                "wall_w": round(wall_w, 2),
                "gpu_util": gpu_util,
                "gpu_pstate": gpu_pstate,
            }
            self.last_error = None
