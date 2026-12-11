# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

import argparse
import json
import os
import signal
import sys
import time
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from collector import PowerCollector
from db import (
    DATA_DIR,
    USER_CONFIG_PATH,
    create_backup,
    create_temp_db_snapshot,
    ensure_db_healthy,
    export_apps_csv,
    export_csv,
    export_full_backup_json,
    get_app_breakdown,
    get_daily_breakdown,
    get_latest_sample,
    get_month_summary,
    get_monthly_breakdown,
    get_recent_series,
    get_summary,
    get_telemetry_series,
    import_backup_db,
    import_backup_json,
    init_db,
    list_backups,
    migrate_legacy_data,
    correct_gpu_history,
    repair_duplicate_samples,
    restore_backup,
    validate_backup_path,
)
from power_saver import PowerSaver, normalize_power_saver_config
from tariff import PSU_RATING_LABELS, calculate_cost, get_presets_catalog, get_psu_efficiency, resolve_tariff

ROOT_DIR = Path(__file__).parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "config.json"
WEB_INDEX_PATH = ROOT_DIR / "web" / "index.html"
MAX_IMPORT_BYTES = 50 * 1024 * 1024
APP_VERSION = "1.4.0"


# --- Single instance -------------------------------------------------------------------------
# Several trackers writing to one database each record the full wall draw for their own
# interval, so kWh and cost are multiplied by the number of copies (and RAM with it).
# A named Windows mutex, scoped to the data folder, keeps it to one writer per database.
_INSTANCE_MUTEX = None
ERROR_ALREADY_EXISTS = 183
ERROR_ACCESS_DENIED = 5


def _instance_mutex_name() -> str:
    import hashlib

    digest = hashlib.sha1(str(DATA_DIR).lower().encode("utf-8")).hexdigest()[:12]
    return f"Local\\RishCosine_WattPulse_Tracker_{digest}"


def acquire_single_instance() -> bool:
    """Return True if this process is the only tracker for DATA_DIR."""
    global _INSTANCE_MUTEX
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, _instance_mutex_name())
    err = ctypes.get_last_error()
    if not handle:
        # ACCESS_DENIED: an elevated tracker (scheduled task) already owns it.
        return err != ERROR_ACCESS_DENIED
    if err == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _INSTANCE_MUTEX = handle  # held for the life of the process
    return True


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """Refuse to share the port. On Windows, SO_REUSEADDR (Python's default for HTTPServer)
    lets a second server bind the same port silently, which is how duplicates went unnoticed."""

    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        if os.name == "nt":
            import socket

            excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if excl is not None:
                self.socket.setsockopt(socket.SOL_SOCKET, excl, 1)
        super().server_bind()


# --- Response cache ----------------------------------------------------------------------------
# /api/stats aggregates the whole samples table (all-time, monthly, 30-day daily). Recomputing it
# for every poll was the tracker's main CPU cost. New data only lands once per poll interval, so
# identical requests inside that window reuse the previous result.
class _TTLCache:
    def __init__(self) -> None:
        import threading

        self._lock = threading.Lock()
        self._items: Dict[str, Tuple[float, Any]] = {}

    def get(self, key: str, ttl: float) -> Any:
        with self._lock:
            hit = self._items.get(key)
            if hit and (time.monotonic() - hit[0]) < ttl:
                return hit[1]
        return None

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            if len(self._items) > 32:
                self._items.clear()
            self._items[key] = (time.monotonic(), value)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


RESPONSE_CACHE = _TTLCache()


def normalize_config(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Migrate legacy config keys cleanly into structured hardware + tariff + budget + ui schema."""
    cfg = dict(raw)
    if "hardware" not in cfg:
        cfg["hardware"] = {
            "system_overhead_watts": float(cfg.get("system_overhead_watts", 18.0)),
            "psu_rated_watts": 650,
            "psu_rating": "80plus_bronze",
            "psu_efficiency": float(cfg.get("psu_efficiency", 0.88)),
            "calibration_multiplier": 1.0,
        }
    if "tariff" not in cfg:
        old_tnb = cfg.get("tnb_tariff", {})
        tier = old_tnb.get("household_tier", "under_800")
        preset = {
            "under_800": "my_tnb_under_800",
            "801_to_1500": "my_tnb_801_1500",
            "above_1500": "my_tnb_above_1500",
        }.get(tier, "my_tnb_under_800")
        cfg["tariff"] = {"preset": preset}
    cfg["hardware"].setdefault("gpu_correction_watts", 0.0)
    if "budget" not in cfg or not isinstance(cfg["budget"], dict):
        cfg["budget"] = {"monthly_cost_limit": 40.0, "watt_ceiling": 250.0}
    else:
        cfg["budget"].setdefault("monthly_cost_limit", 40.0)
        cfg["budget"].setdefault("watt_ceiling", 250.0)
    if "ui" not in cfg or not isinstance(cfg["ui"], dict):
        cfg["ui"] = {"scale": 100, "width": "default", "theme": "obsidian", "sidebar_collapsed": False}
    else:
        cfg["ui"].setdefault("scale", 100)
        cfg["ui"].setdefault("width", "default")
        cfg["ui"].setdefault("theme", "obsidian")
        cfg["ui"].setdefault("sidebar_collapsed", False)
        cfg["ui"].setdefault("tariff_confirmed", False)
    cfg.setdefault("detail_mode_enabled", True)
    cfg.setdefault("raw_sample_retention_days", 90)
    cfg["power_saver"] = normalize_power_saver_config(cfg.get("power_saver"))
    return cfg


def load_config() -> Dict[str, Any]:
    cfg_file = USER_CONFIG_PATH if USER_CONFIG_PATH.exists() else DEFAULT_CONFIG_PATH
    # utf-8-sig: config.json edited with Notepad or saved by Windows PowerShell 5 starts with a
    # BOM, which plain utf-8 json.load rejects, stopping the tracker at startup.
    with open(cfg_file, "r", encoding="utf-8-sig") as f:
        return normalize_config(json.load(f))


def save_config(cfg: Dict[str, Any]) -> None:
    USER_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(USER_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def _resolve_period_bounds(period: str, start_str: str, end_str: str) -> Tuple[Optional[datetime], Optional[datetime]]:
    now = datetime.now()
    if start_str or end_str:
        s_dt = datetime.fromisoformat(start_str) if start_str else None
        e_dt = (
            datetime.fromisoformat(end_str + "T23:59:59")
            if end_str and len(end_str) == 10
            else (datetime.fromisoformat(end_str) if end_str else None)
        )
        return s_dt, e_dt
    if period == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0), now
    if period == "7d":
        return now - timedelta(days=7), now
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0), now
    return None, None


def build_stats_payload(
    config: Dict[str, Any],
    collector: Optional[PowerCollector],
    preset: str = "",
    start_str: str = "",
    end_str: str = "",
    range_hours: float = 1.0,
    selected_month: str = "",
) -> Dict[str, Any]:
    tariff_cfg = resolve_tariff(config.get("tariff", {}), preset_override=preset)
    peak_s = int(tariff_cfg.get("peak_start_hour", 14))
    peak_e = int(tariff_cfg.get("peak_end_hour", 22))
    now = datetime.now()

    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_30d_start = now - timedelta(days=30)

    def enrich(summary: Dict[str, Any], fixed_days: float = 0.0) -> Dict[str, Any]:
        c = calculate_cost(
            summary["kwh"],
            tariff_cfg,
            peak_kwh=summary.get("peak_kwh"),
            offpeak_kwh=summary.get("offpeak_kwh"),
            include_fixed_days=fixed_days,
            preset_override=preset,
        )
        return {
            **summary,
            "cost": c["cost"],
            "energy_cost": c["energy_cost"],
            "fixed_cost": c["fixed_cost"],
            "currency": c["currency"],
            "effective_rate": c["effective_rate"],
        }

    days_in_month_elapsed = max((now - month_start).total_seconds() / 86400.0, 0.04)
    today_stats = enrich(get_summary(today_start, now, peak_s, peak_e))
    month_stats = enrich(get_summary(month_start, now, peak_s, peak_e), fixed_days=days_in_month_elapsed)
    last_30d_stats = enrich(get_summary(last_30d_start, now, peak_s, peak_e), fixed_days=30.0)
    all_time_stats = enrich(get_summary(None, None, peak_s, peak_e))

    avg_w = last_30d_stats["avg_wall_w"] or today_stats["avg_wall_w"]
    proj_24_7_kwh = (avg_w * 720.0) / 1000.0
    proj_24_7_cost = calculate_cost(proj_24_7_kwh, tariff_cfg, include_fixed_days=30.0, preset_override=preset)

    custom_stats = None
    if start_str or end_str:
        s_dt, e_dt = _resolve_period_bounds("", start_str, end_str)
        custom_stats = enrich(get_summary(s_dt, e_dt, peak_s, peak_e))

    daily = get_daily_breakdown(days=30, peak_start_hour=peak_s, peak_end_hour=peak_e)
    for d in daily:
        c = calculate_cost(
            d["kwh"],
            tariff_cfg,
            peak_kwh=d.get("peak_kwh"),
            offpeak_kwh=d.get("offpeak_kwh"),
            preset_override=preset,
        )
        d["cost"] = c["cost"]
        d["currency"] = c["currency"]

    cur_ym = now.strftime("%Y-%m")
    monthly = get_monthly_breakdown(peak_start_hour=peak_s, peak_end_hour=peak_e)
    for m in monthly:
        fixed_d = days_in_month_elapsed if m["month"] == cur_ym else 30.0
        mc = calculate_cost(
            m["kwh"],
            tariff_cfg,
            peak_kwh=m.get("peak_kwh"),
            offpeak_kwh=m.get("offpeak_kwh"),
            include_fixed_days=fixed_d,
            preset_override=preset,
        )
        m["cost"] = mc["cost"]
        m["energy_cost"] = mc["energy_cost"]
        m["fixed_cost"] = mc["fixed_cost"]
        m["currency"] = mc["currency"]

    available_months = [m["month"] for m in monthly]
    if cur_ym not in available_months:
        available_months.insert(0, cur_ym)

    sel_ym = selected_month.strip() if selected_month else cur_ym
    if sel_ym not in available_months:
        sel_ym = cur_ym
    sel_fixed_d = days_in_month_elapsed if sel_ym == cur_ym else 30.0
    selected_month_stats = enrich(get_month_summary(sel_ym, peak_s, peak_e), fixed_days=sel_fixed_d)

    latest = (collector.latest_reading if collector and collector.latest_reading else get_latest_sample()) or {}
    latest_apps = list(collector.latest_apps) if collector else []
    rate_info = calculate_cost(1.0, tariff_cfg, preset_override=preset)
    for a in latest_apps:
        a["cost_per_hour"] = round((a["wall_w"] / 1000.0) * rate_info["effective_rate"], 4)

    backups = list_backups()

    rh = max(0.25, min(720.0, float(range_hours)))
    win_start = (now - timedelta(hours=rh)).timestamp()
    win_end = now.timestamp()
    tel = get_telemetry_series(hours=rh)

    return {
        "now": now.isoformat(timespec="seconds"),
        "latest": latest,
        "latest_apps": latest_apps,
        "collector_error": collector.last_error if collector else None,
        "paused": collector.paused if collector else False,
        "health": collector.get_health() if collector else {},
        "backups_summary": {
            "count": len(backups),
            "latest": backups[0] if backups else None,
            "data_dir": str(DATA_DIR),
        },
        "tariff": {**tariff_cfg, "effective_rate": rate_info["effective_rate"]},
        "presets": get_presets_catalog(),
        "psu_ratings": PSU_RATING_LABELS,
        "budget": config.get("budget", {"monthly_cost_limit": 40.0, "watt_ceiling": 250.0}),
        "ui": config.get("ui", {"scale": 100, "width": "default", "theme": "obsidian", "sidebar_collapsed": False}),
        "config": config,
        "today": today_stats,
        "this_month": month_stats,
        "last_30_days": last_30d_stats,
        "all_time": all_time_stats,
        "projected_30d_24_7": {
            "avg_wall_w": avg_w,
            "kwh": round(proj_24_7_kwh, 2),
            "cost": proj_24_7_cost["cost"],
            "currency": proj_24_7_cost["currency"],
        },
        "custom": custom_stats,
        "daily": daily,
        "monthly": monthly,
        "available_months": available_months,
        "selected_month": selected_month_stats,
        "chart_mode": "line",
        "series_window": {
            "hours": rh,
            "start_epoch": win_start,
            "end_epoch": win_end,
            "bucket_sec": tel["bucket_sec"],
        },
        "series": tel["points"],
        "spark_today": get_recent_series(hours=1.0, max_points=36),
    }


def build_apps_payload(
    config: Dict[str, Any],
    collector: Optional[PowerCollector],
    period: str = "today",
    category: str = "",
    sort_by: str = "cost",
    preset: str = "",
    start_str: str = "",
    end_str: str = "",
) -> Dict[str, Any]:
    tariff_cfg = resolve_tariff(config.get("tariff", {}), preset_override=preset)
    rate_info = calculate_cost(1.0, tariff_cfg, preset_override=preset)
    s_dt, e_dt = _resolve_period_bounds(period, start_str, end_str)

    historical = get_app_breakdown(start_dt=s_dt, end_dt=e_dt, category=category, sort_by=sort_by, limit=40)
    for item in historical:
        c = calculate_cost(item["wall_kwh"], tariff_cfg, preset_override=preset)
        item["cost"] = c["cost"]
        item["cost_exact"] = c["cost_exact"]
        item["wall_wh"] = round(item["wall_kwh"] * 1000.0, 2)
        item["currency"] = c["currency"]

    total_kwh = sum(item["wall_kwh"] for item in historical)
    total_cost_info = calculate_cost(total_kwh, tariff_cfg, preset_override=preset)
    max_hrs = max((item["tracked_hours"] for item in historical), default=0.0)
    combined_avg_w = (total_kwh * 1000.0 / max_hrs) if max_hrs > 0 else 0.0
    max_peak_w = max((item["peak_w"] for item in historical), default=0.0)

    historical_summary = {
        "app_count": len(historical),
        "total_kwh": round(total_kwh, 4),
        "total_wh": round(total_kwh * 1000.0, 2),
        "total_cost": total_cost_info["cost"],
        "total_cost_exact": total_cost_info["cost_exact"],
        "total_avg_wall_w": round(combined_avg_w, 1),
        "max_peak_w": round(max_peak_w, 1),
        "currency": tariff_cfg["currency"],
    }

    live = list(collector.latest_apps) if collector else []
    if category and category.lower() != "all":
        live = [a for a in live if a["category"].lower() == category.lower()]
    for a in live:
        a["cost_per_hour"] = round((a["wall_w"] / 1000.0) * rate_info["effective_rate"], 4)

    return {
        "currency": tariff_cfg["currency"],
        "effective_rate": rate_info["effective_rate"],
        "period": period,
        "live": live,
        "historical": historical,
        "historical_summary": historical_summary,
    }


def _apply_config_update(cfg: Dict[str, Any], body: Dict[str, Any]) -> Dict[str, Any]:
    updated = dict(cfg)
    if "poll_interval_seconds" in body:
        updated["poll_interval_seconds"] = max(2, min(300, int(body["poll_interval_seconds"])))
    if "detail_mode_enabled" in body:
        updated["detail_mode_enabled"] = bool(body["detail_mode_enabled"])

    if "hardware" in body and isinstance(body["hardware"], dict):
        hw = dict(updated.get("hardware", {}))
        for k in ("system_overhead_watts", "psu_rated_watts", "psu_efficiency", "calibration_multiplier"):
            if k in body["hardware"] and body["hardware"][k] is not None:
                hw[k] = float(body["hardware"][k])
        if body["hardware"].get("gpu_correction_watts") not in (None, ""):
            hw["gpu_correction_watts"] = max(0.0, min(300.0, float(body["hardware"]["gpu_correction_watts"])))
        if "psu_rating" in body["hardware"]:
            hw["psu_rating"] = str(body["hardware"]["psu_rating"])
        updated["hardware"] = hw

    if "tariff" in body and isinstance(body["tariff"], dict):
        t = dict(updated.get("tariff", {}))
        src = body["tariff"]
        for k in ("flat_rate", "peak_rate", "offpeak_rate", "surcharge_per_kwh", "fixed_monthly_charge", "household_baseline_kwh"):
            if k in src and src[k] not in (None, ""):
                t[k] = max(0.0, float(src[k]))
        if "tax_pct" in src and src["tax_pct"] not in (None, ""):
            t["tax_pct"] = max(0.0, min(100.0, float(src["tax_pct"])))
        for k in ("peak_start_hour", "peak_end_hour"):
            if k in src and src[k] not in (None, ""):
                t[k] = int(float(src[k])) % 24
        if "preset" in src:
            t["preset"] = str(src["preset"])[:64]
        if "currency" in src:
            t["currency"] = str(src["currency"]).strip()[:8] or "RM"
        if "mode" in src:
            mode = str(src["mode"]).lower()
            if mode not in ("flat", "tou", "tiered"):
                raise ValueError(f"Unknown tariff mode: {mode}")
            t["mode"] = mode
        if "tiered_blocks" in src:
            blocks = []
            for b in src["tiered_blocks"] or []:
                if not isinstance(b, (list, tuple)) or len(b) != 2:
                    raise ValueError("Each tier must be [size_kWh or null, rate].")
                size = None if b[0] in (None, "") else max(0.0, float(b[0]))
                blocks.append([size, max(0.0, float(b[1]))])
            t["tiered_blocks"] = blocks
        updated["tariff"] = t
        # Saving any tariff means the user has looked at it; stop showing the first-run prompt.
        updated["ui"] = {**updated.get("ui", {}), "tariff_confirmed": True}

    if "budget" in body and isinstance(body["budget"], dict):
        b = dict(updated.get("budget", {}))
        if "monthly_cost_limit" in body["budget"] and body["budget"]["monthly_cost_limit"] is not None:
            b["monthly_cost_limit"] = max(0.0, float(body["budget"]["monthly_cost_limit"]))
        if "watt_ceiling" in body["budget"] and body["budget"]["watt_ceiling"] is not None:
            b["watt_ceiling"] = max(0.0, float(body["budget"]["watt_ceiling"]))
        updated["budget"] = b

    if "ui" in body and isinstance(body["ui"], dict):
        u = dict(updated.get("ui", {}))
        if "scale" in body["ui"] and body["ui"]["scale"] is not None:
            u["scale"] = max(75, min(140, int(body["ui"]["scale"])))
        if "width" in body["ui"] and body["ui"]["width"] in ("compact", "default", "wide", "full"):
            u["width"] = body["ui"]["width"]
        if "theme" in body["ui"] and body["ui"]["theme"] in ("obsidian", "midnight", "light", "system", "glass"):
            u["theme"] = body["ui"]["theme"]
        if "sidebar_collapsed" in body["ui"]:
            u["sidebar_collapsed"] = bool(body["ui"]["sidebar_collapsed"])
        if body["ui"].get("tariff_confirmed") is True:
            # One-way: the UI resends its whole view state, which may hold a stale false.
            u["tariff_confirmed"] = True
        updated["ui"] = u

    if "power_saver" in body and isinstance(body["power_saver"], dict):
        ps = dict(updated.get("power_saver", {}))
        src = body["power_saver"]
        if "enabled" in src:
            ps["enabled"] = bool(src["enabled"])
        if "idle_minutes" in src and src["idle_minutes"] not in (None, ""):
            ps["idle_minutes"] = int(float(src["idle_minutes"]))
        updated["power_saver"] = normalize_power_saver_config(ps)

    return updated


def build_live_payload(
    config: Dict[str, Any], collector: Optional[PowerCollector], saver: Optional[PowerSaver] = None
) -> Dict[str, Any]:
    """Latest reading plus the few settings needed to render it. No aggregate queries."""
    tariff_cfg = resolve_tariff(config.get("tariff", {}))
    rate_info = calculate_cost(1.0, tariff_cfg)
    latest = (collector.latest_reading if collector and collector.latest_reading else get_latest_sample()) or {}
    return {
        "now": datetime.now().isoformat(timespec="seconds"),
        "latest": latest,
        "paused": collector.paused if collector else False,
        "collector_error": collector.last_error if collector else None,
        "health": collector.get_health() if collector else {},
        "poll_interval_seconds": int(config.get("poll_interval_seconds", 10)),
        "budget": config.get("budget", {}),
        "hardware": config.get("hardware", {}),
        "tariff": {
            "name": tariff_cfg.get("name", ""),
            "currency": tariff_cfg.get("currency", "RM"),
            "effective_rate": rate_info["effective_rate"],
        },
        "power_saver": saver.get_status() if saver else None,
    }


def make_handler(config_ref: Dict[str, Any], collector: PowerCollector, saver: Optional[PowerSaver] = None):
    def apply_config(cfg: Dict[str, Any]) -> None:
        save_config(cfg)
        config_ref["data"] = cfg
        collector.reload_config(cfg)
        if saver:
            saver.reload_config(cfg)

    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def end_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if self.path.startswith("/api/"):
                self.send_header("Cache-Control", "no-store")
            else:
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                )
            super().end_headers()

        def _allowed_hosts(self) -> set:
            port = self.server.server_address[1]
            return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

        def _request_allowed(self, write: bool) -> bool:
            """Only answer the dashboard itself.

            The Host check stops DNS-rebinding pages from reading local data. For writes, a
            cross-site Origin is refused and a custom header is required: browsers cannot add
            it to a cross-site request without a CORS preflight, which this server never grants.
            """
            host = (self.headers.get("Host") or "").strip().lower()
            if host not in self._allowed_hosts():
                self.send_error(HTTPStatus.FORBIDDEN, "Host not allowed")
                return False
            if write:
                origin = (self.headers.get("Origin") or "").strip().lower()
                if origin and origin not in {f"http://{h}" for h in self._allowed_hosts()}:
                    self.send_error(HTTPStatus.FORBIDDEN, "Cross-site request refused")
                    return False
                if self.headers.get("X-WattPulse") != "1":
                    self.send_error(HTTPStatus.FORBIDDEN, "Missing X-WattPulse header")
                    return False
            return True

        def _send_json(self, data: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_raw_json(self, body: bytes) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, data: bytes, content_type: str, filename: str = "") -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_body_bytes(self) -> bytes:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return b""
            if length > MAX_IMPORT_BYTES:
                raise ValueError("Upload exceeds 50 MB limit.")
            return self.rfile.read(length)

        def do_GET(self) -> None:
            if not self._request_allowed(write=False):
                return
            try:
                self._handle_get()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

        def _handle_get(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)

            if parsed.path in ("/", "/index.html"):
                self._send_bytes(WEB_INDEX_PATH.read_bytes(), "text/html; charset=utf-8")
                return

            if parsed.path == "/assets/paypal-qr.jpg":
                qr_path = ROOT_DIR / "assets" / "paypal-qr.jpg"
                if qr_path.exists():
                    self._send_bytes(qr_path.read_bytes(), "image/jpeg")
                    return
                self.send_error(HTTPStatus.NOT_FOUND)
                return

            if parsed.path == "/api/ping":
                # Cheap liveness probe for the desktop launcher (no database work).
                self._send_json({"ok": True, "app": "wattpulse", "version": APP_VERSION, "pid": os.getpid()})
                return

            if parsed.path == "/api/live":
                # Small payload for the once-per-sample UI refresh: latest reading only.
                self._send_json(build_live_payload(config_ref["data"], collector, saver))
                return

            if parsed.path == "/api/stats":
                cache_key = "stats?" + parsed.query
                ttl = max(5.0, float(config_ref["data"].get("poll_interval_seconds", 10)))
                cached = RESPONSE_CACHE.get(cache_key, ttl)
                if cached is not None:
                    self._send_raw_json(cached)
                    return
                preset = qs.get("preset", [""])[0]
                start_str = qs.get("start", [""])[0]
                end_str = qs.get("end", [""])[0]
                sel_month = qs.get("month", [""])[0]
                try:
                    range_hours = float(qs.get("range_hours", ["1"])[0])
                except ValueError:
                    range_hours = 1.0
                try:
                    payload = build_stats_payload(
                        config_ref["data"], collector, preset=preset,
                        start_str=start_str, end_str=end_str,
                        range_hours=range_hours, selected_month=sel_month,
                    )
                    body = json.dumps(payload).encode("utf-8")
                    RESPONSE_CACHE.put(cache_key, body)
                    self._send_raw_json(body)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/apps":
                try:
                    payload = build_apps_payload(
                        config_ref["data"],
                        collector,
                        period=qs.get("period", ["today"])[0],
                        category=qs.get("category", [""])[0],
                        sort_by=qs.get("sort", ["cost"])[0],
                        preset=qs.get("preset", [""])[0],
                        start_str=qs.get("start", [""])[0],
                        end_str=qs.get("end", [""])[0],
                    )
                    self._send_json(payload)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/export.csv":
                s_dt, e_dt = _resolve_period_bounds("", qs.get("start", [""])[0], qs.get("end", [""])[0])
                csv_bytes = export_csv(s_dt, e_dt).encode("utf-8")
                self._send_bytes(csv_bytes, "text/csv; charset=utf-8", "wattpulse-history.csv")
                return

            if parsed.path == "/api/export-apps.csv":
                s_dt, e_dt = _resolve_period_bounds(
                    qs.get("period", ["month"])[0], qs.get("start", [""])[0], qs.get("end", [""])[0]
                )
                csv_bytes = export_apps_csv(s_dt, e_dt).encode("utf-8")
                self._send_bytes(csv_bytes, "text/csv; charset=utf-8", "wattpulse-apps.csv")
                return

            if parsed.path == "/api/export/backup.json":
                stamp = datetime.now().strftime("%Y-%m-%d")
                payload = export_full_backup_json(config_ref["data"])
                raw = json.dumps(payload, indent=2).encode("utf-8")
                self._send_bytes(raw, "application/json; charset=utf-8", f"wattpulse-backup-{stamp}.wattpulse.json")
                return

            if parsed.path == "/api/export/wattage.db":
                stamp = datetime.now().strftime("%Y-%m-%d")
                tmp_path = create_temp_db_snapshot()
                try:
                    raw = tmp_path.read_bytes()
                finally:
                    tmp_path.unlink(missing_ok=True)
                self._send_bytes(raw, "application/x-sqlite3", f"wattpulse-{stamp}.db")
                return

            if parsed.path == "/api/backups":
                self._send_json({"data_dir": str(DATA_DIR), "backups": list_backups()})
                return

            if parsed.path == "/api/backups/download":
                name = qs.get("name", [""])[0]
                try:
                    target = validate_backup_path(name)
                    self._send_bytes(target.read_bytes(), "application/x-sqlite3", target.name)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

        def do_POST(self) -> None:
            if not self._request_allowed(write=True):
                return
            RESPONSE_CACHE.clear()
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)

            if parsed.path == "/api/config":
                try:
                    body = json.loads(self._read_body_bytes().decode("utf-8"))
                    cfg = _apply_config_update(config_ref["data"], body)
                    apply_config(cfg)
                    self._send_json({"ok": True, "config": cfg})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/import/json":
                mode = qs.get("mode", ["merge"])[0]
                restore_cfg = qs.get("restore_config", ["0"])[0] == "1"
                try:
                    payload = json.loads(self._read_body_bytes().decode("utf-8"))
                    res = import_backup_json(payload, mode=mode)
                    if restore_cfg and isinstance(payload.get("config"), dict):
                        cfg = _apply_config_update(config_ref["data"], payload["config"])
                        apply_config(cfg)
                        res["config_restored"] = True
                    self._send_json({"ok": True, **res})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/import/db":
                mode = qs.get("mode", ["merge"])[0]
                try:
                    raw = self._read_body_bytes()
                    res = import_backup_db(raw, mode=mode)
                    self._send_json({"ok": True, **res})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/backups/create":
                try:
                    path = create_backup(prefix="manual")
                    self._send_json({"ok": True, "filename": path.name, "backups": list_backups()})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/backups/restore":
                try:
                    body = json.loads(self._read_body_bytes().decode("utf-8"))
                    res = restore_backup(str(body.get("filename", "")))
                    self._send_json({"ok": True, **res})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/open-data-folder":
                try:
                    DATA_DIR.mkdir(parents=True, exist_ok=True)
                    os.startfile(str(DATA_DIR))
                    self._send_json({"ok": True, "data_dir": str(DATA_DIR)})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/tracking/toggle":
                try:
                    raw = self._read_body_bytes()
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                    paused = bool(body["paused"]) if "paused" in body else (not collector.paused)
                    new_state = collector.set_paused(paused)
                    self._send_json({"ok": True, "paused": new_state})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/power-saver":
                if saver is None:
                    self._send_json({"error": "Auto power saver is not running."}, status=HTTPStatus.BAD_REQUEST)
                    return
                try:
                    raw = self._read_body_bytes()
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                    current = config_ref["data"].get("power_saver", {})
                    if "enabled" not in body:
                        body["enabled"] = not current.get("enabled", False)
                    cfg = _apply_config_update(config_ref["data"], {"power_saver": body})
                    apply_config(cfg)
                    self._send_json({"ok": True, "power_saver": saver.get_status()})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    return DashboardHandler


def print_cli_report(
    config: Dict[str, Any],
    preset: str = "",
    start_str: str = "",
    end_str: str = "",
    details: bool = False,
) -> None:
    payload = build_stats_payload(config, collector=None, preset=preset, start_str=start_str, end_str=end_str)
    cur = payload["tariff"]["currency"]
    print(f"=== WattPulse Power & Electricity Cost Report ({payload['now']}) ===")
    print(f"Tariff: {payload['tariff']['name']} ({cur} {payload['tariff']['effective_rate']}/kWh)")
    print(f"Data Folder: {DATA_DIR}")
    print()

    def fmt_row(label: str, d: Dict[str, Any]) -> str:
        return (
            f"{label:<14} | {d['tracked_hours']:>6.2f} h | "
            f"Avg {d['avg_wall_w']:>6.1f} W (CPU {d['avg_cpu_w']:>5.1f} W, GPU {d['avg_gpu_w']:>5.1f} W) | "
            f"{d['kwh']:>7.4f} kWh | {cur} {d['cost']:>6.2f}"
        )

    print(fmt_row("Today", payload["today"]))
    print(fmt_row("This Month", payload["this_month"]))
    print(fmt_row("Last 30 Days", payload["last_30_days"]))
    print(fmt_row("All Time", payload["all_time"]))
    if payload["custom"]:
        print(fmt_row("Custom Range", payload["custom"]))

    p24 = payload["projected_30d_24_7"]
    print()
    print(f"Projected 30d (if 24/7 at {p24['avg_wall_w']:.1f} W): {p24['kwh']:.2f} kWh | {cur} {p24['cost']:.2f}")

    if details:
        apps = build_apps_payload(config, collector=None, period="today", preset=preset, start_str=start_str, end_str=end_str)
        print()
        print("--- Top Consumers (Today / Selected Range) ---")
        for a in apps["historical"][:15]:
            print(
                f"  {a['app_name']:<26} [{a['category']:<7}] | {a['avg_wall_w']:>5.1f} W avg | "
                f"{a['wall_kwh']:>7.4f} kWh ({a['share_pct']:>4.1f}%) | {cur} {a['cost']:.2f}"
            )


def _port_in_use(host: str, port: int) -> bool:
    import socket

    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def run_repair_duplicates(dry_run: bool) -> int:
    if not acquire_single_instance():
        print("WattPulse is running. Close it (tray icon > Exit) and run this again.", flush=True)
        return 2
    config = load_config()
    host = config.get("dashboard_host", "127.0.0.1")
    port = int(config.get("dashboard_port", 8765))
    if _port_in_use(host, port):
        # Trackers older than v1.3.0 do not hold the instance lock, so also check the port.
        print(
            f"Something is still answering on {host}:{port}, probably an older WattPulse tracker. "
            "Stop every pythonw.exe running tracker.py (or reboot) and run this again.",
            flush=True,
        )
        return 2

    ensure_db_healthy()
    init_db()
    poll = float(config.get("poll_interval_seconds", 10))
    preview = repair_duplicate_samples(poll, dry_run=True)
    print(f"Samples: {preview['samples_before']}  (poll interval {poll:g} s)")
    print(f"  remove {preview['samples_deleted']} duplicate samples, trim {preview['samples_trimmed']} intervals")
    print(f"  total energy {preview['kwh_before']:.3f} kWh -> {preview['kwh_after']:.3f} kWh")
    for d in preview["days"]:
        print(f"    {d['day']}: {d['kwh_before']:.3f} -> {d['kwh_after']:.3f} kWh")
    if not preview["samples_deleted"] and not preview["samples_trimmed"]:
        print("Nothing to repair.")
        return 0
    if dry_run:
        print("Dry run: database not changed.")
        return 0

    backup = create_backup(prefix="pre-repair")
    print(f"Backup saved: {backup}")
    result = repair_duplicate_samples(poll, dry_run=False)
    print(f"Done. Removed {result['samples_deleted']} samples, trimmed {result['samples_trimmed']}.")
    print("To undo, restore the backup above from Data > Backups in the app.")
    return 0


def run_correct_gpu_history(dry_run: bool = False) -> int:
    """Apply the automatic sensorless-GPU correction to readings recorded before it existed."""
    if not dry_run and not acquire_single_instance():
        print("WattPulse is running. Close it (tray icon > Exit) and run this again.", flush=True)
        return 2
    est_path = DATA_DIR / "gpu_estimate.json"
    try:
        est = json.loads(est_path.read_text(encoding="utf-8"))
    except Exception:
        print("No GPU estimate data yet. Run WattPulse until the GPU has been idle once, then try again.")
        return 1
    if est.get("history_corrected"):
        print(f"History was already corrected (on {est['history_corrected']}). Nothing to do.")
        return 0
    floor, idle_ref = est.get("p8_floor_w"), est.get("idle_ref_w")
    if not floor or not idle_ref or floor <= idle_ref:
        print("This GPU needs no correction.")
        return 0
    correction = float(floor) - float(idle_ref)
    # Samples written before automatic correction started are the raw driver estimates.
    since = float(est.get("since_epoch") or est_path.stat().st_ctime)
    hw = load_config().get("hardware", {})

    ensure_db_healthy()
    init_db()
    preview = correct_gpu_history(correction, since, lambda dc: get_psu_efficiency(dc, hw), min_raw_w=float(floor) - 1.0, dry_run=True)
    print(f"GPU correction {correction:.1f} W for readings before {datetime.fromtimestamp(since):%Y-%m-%d %H:%M}")
    print(f"  {preview['samples_corrected']} readings, energy {preview['kwh_before']:.3f} kWh -> {preview['kwh_after']:.3f} kWh")
    for d in preview["days"]:
        print(f"    {d['day']}: {d['kwh_before']:.3f} -> {d['kwh_after']:.3f} kWh")
    if not preview["samples_corrected"]:
        print("Nothing to correct.")
        return 0
    if dry_run:
        print("Dry run: database not changed.")
        return 0

    backup = create_backup(prefix="pre-gpu-correction")
    print(f"Backup saved: {backup}")
    result = correct_gpu_history(correction, since, lambda dc: get_psu_efficiency(dc, hw), min_raw_w=float(floor) - 1.0, dry_run=False)
    est["history_corrected"] = datetime.now().isoformat(timespec="seconds")
    est["since_epoch"] = since
    est_path.write_text(json.dumps(est), encoding="utf-8")
    print(f"Done. Corrected {result['samples_corrected']} readings.")
    print("To undo, restore the backup above from Data > Backups in the app.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="WattPulse — PC Wattage Tracker & Global Electricity Cost Calculator")
    sub = parser.add_subparsers(dest="command")

    run_p = sub.add_parser("run", help="Run background collector + local web dashboard")
    run_p.add_argument("--no-web", action="store_true", help="Run collector only without web dashboard")

    rep_p = sub.add_parser("report", help="Print CLI summary report from SQLite database")
    rep_p.add_argument("--preset", default="", help="Region tariff preset ID (e.g. my_tnb_under_800, sg_sp, us_avg)")
    rep_p.add_argument("--start", default="", help="Start date (YYYY-MM-DD)")
    rep_p.add_argument("--end", default="", help="End date (YYYY-MM-DD)")
    rep_p.add_argument("--details", action="store_true", help="Show per-app / game wattage breakdown")

    fix_p = sub.add_parser(
        "repair-duplicates",
        help="One-time fix for energy counted more than once while several trackers ran (before v1.3.0)",
    )
    fix_p.add_argument("--dry-run", action="store_true", help="Show what would change without touching the database")
    gpu_p = sub.add_parser(
        "correct-gpu-history",
        help="Apply the automatic GPU idle correction to readings recorded before it existed (cards with no power sensor)",
    )
    gpu_p.add_argument("--dry-run", action="store_true", help="Show what would change without touching the database")

    args = parser.parse_args()

    # Tariff names contain characters like "—" and "≤" that cp1252 consoles cannot print.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.command == "repair-duplicates":
        sys.exit(run_repair_duplicates(dry_run=args.dry_run))
    if args.command == "correct-gpu-history":
        sys.exit(run_correct_gpu_history(dry_run=args.dry_run))

    if args.command != "report" and not acquire_single_instance():
        print(f"WattPulse tracker is already running for {DATA_DIR}; exiting.", flush=True)
        return

    migrate_legacy_data(ROOT_DIR)
    ensure_db_healthy()
    init_db()
    config = load_config()
    if not USER_CONFIG_PATH.exists():
        save_config(config)

    if args.command == "report":
        print_cli_report(config, preset=args.preset, start_str=args.start, end_str=args.end, details=args.details)
        return

    config_ref = {"data": config}
    collector = PowerCollector(config)
    saver = PowerSaver(config)

    host = config.get("dashboard_host", "127.0.0.1")
    port = int(config.get("dashboard_port", 8765))

    server: Optional[ThreadingHTTPServer] = None
    if not getattr(args, "no_web", False):
        try:
            server = ExclusiveHTTPServer((host, port), make_handler(config_ref, collector, saver))
        except OSError as exc:
            # Port held by another program (or an older WattPulse without the instance lock).
            # Exit instead of collecting without a dashboard, which would double-count energy.
            print(f"WattPulse cannot listen on {host}:{port} ({exc}); exiting.", flush=True)
            return
        print(f"WattPulse running at http://{host}:{port}", flush=True)
    else:
        print("WattPulse collector running (no web server).", flush=True)

    collector.start()
    saver.start()

    def handle_shutdown(signum: int, frame: Any) -> None:
        saver.stop()
        collector.stop()
        if server:
            server.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_shutdown)
    signal.signal(signal.SIGTERM, handle_shutdown)

    try:
        if server:
            server.serve_forever()
        else:
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        saver.stop()
        collector.stop()
        if server:
            server.server_close()


if __name__ == "__main__":
    main()
