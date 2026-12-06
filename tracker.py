import argparse
import json
import signal
import sys
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from collector import PowerCollector
from db import (
    export_csv,
    get_daily_breakdown,
    get_latest_sample,
    get_recent_series,
    get_summary,
    init_db,
)
from tnb_tariff import calculate_cost_rm, get_effective_rate_rm_per_kwh

ROOT_DIR = Path(__file__).parent
CONFIG_PATH = ROOT_DIR / "config.json"
WEB_INDEX_PATH = ROOT_DIR / "web" / "index.html"


def load_config() -> Dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def build_stats_payload(config: Dict[str, Any], collector: Optional[PowerCollector], tier: str = "", start_str: str = "", end_str: str = "") -> Dict[str, Any]:
    tariff_cfg = config.get("tnb_tariff", {})
    now = datetime.now()

    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_30d_start = now - timedelta(days=30)

    def enrich(summary: Dict[str, Any]) -> Dict[str, Any]:
        cost = calculate_cost_rm(summary["kwh"], tariff_cfg, tier)
        return {**summary, "cost_rm": cost["cost_rm"], "rate_rm_per_kwh": cost["rate_rm_per_kwh"]}

    today_stats = enrich(get_summary(today_start, now))
    month_stats = enrich(get_summary(month_start, now))
    last_30d_stats = enrich(get_summary(last_30d_start, now))
    all_time_stats = enrich(get_summary())

    # Projected 30-day bill based on average wall wattage (from last 30d or today)
    avg_w = last_30d_stats["avg_wall_w"] or today_stats["avg_wall_w"]
    proj_24_7_kwh = (avg_w * 720.0) / 1000.0
    proj_24_7_cost = calculate_cost_rm(proj_24_7_kwh, tariff_cfg, tier)

    # Realistic monthly projection based on actual daily rate so far this month
    days_elapsed_month = max((now - month_start).total_seconds() / 86400.0, 1.0 / 24.0)
    proj_pace_kwh = (month_stats["kwh"] / days_elapsed_month) * 30.0 if month_stats["sample_count"] > 0 else 0.0
    proj_pace_cost = calculate_cost_rm(proj_pace_kwh, tariff_cfg, tier)

    custom_stats = None
    if start_str or end_str:
        s_dt = datetime.fromisoformat(start_str) if start_str else None
        e_dt = datetime.fromisoformat(end_str + "T23:59:59") if end_str and len(end_str) == 10 else (datetime.fromisoformat(end_str) if end_str else None)
        custom_stats = enrich(get_summary(s_dt, e_dt))

    daily = get_daily_breakdown(days=30)
    for d in daily:
        d["cost_rm"] = calculate_cost_rm(d["kwh"], tariff_cfg, tier)["cost_rm"]

    latest = (collector.latest_reading if collector and collector.latest_reading else get_latest_sample()) or {}
    rate_info = get_effective_rate_rm_per_kwh(tariff_cfg, tier)

    return {
        "now": now.isoformat(timespec="seconds"),
        "latest": latest,
        "collector_error": collector.last_error if collector else None,
        "tariff": rate_info,
        "config": {
            "poll_interval_seconds": config.get("poll_interval_seconds", 10),
            "system_overhead_watts": config.get("system_overhead_watts", 18.0),
            "psu_efficiency": config.get("psu_efficiency", 0.88),
        },
        "today": today_stats,
        "this_month": month_stats,
        "last_30_days": last_30d_stats,
        "all_time": all_time_stats,
        "projected_30d_24_7": {
            "avg_wall_w": avg_w,
            "kwh": round(proj_24_7_kwh, 2),
            "cost_rm": proj_24_7_cost["cost_rm"],
        },
        "projected_30d_pace": {
            "kwh": round(proj_pace_kwh, 2),
            "cost_rm": proj_pace_cost["cost_rm"],
        },
        "custom": custom_stats,
        "daily": daily,
        "series_24h": get_recent_series(hours=24, max_points=240),
    }


def make_handler(config: Dict[str, Any], collector: PowerCollector):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return  # Keep stdout clean

        def _send_json(self, data: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)

            if parsed.path in ("/", "/index.html"):
                html = WEB_INDEX_PATH.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if parsed.path == "/api/stats":
                tier = qs.get("tier", [""])[0]
                start_str = qs.get("start", [""])[0]
                end_str = qs.get("end", [""])[0]
                try:
                    payload = build_stats_payload(config, collector, tier=tier, start_str=start_str, end_str=end_str)
                    self._send_json(payload)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/export.csv":
                start_str = qs.get("start", [""])[0]
                end_str = qs.get("end", [""])[0]
                s_dt = datetime.fromisoformat(start_str) if start_str else None
                e_dt = datetime.fromisoformat(end_str + "T23:59:59") if end_str and len(end_str) == 10 else (datetime.fromisoformat(end_str) if end_str else None)
                csv_text = export_csv(s_dt, e_dt).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="pc-wattage-history.csv"')
                self.send_header("Content-Length", str(len(csv_text)))
                self.end_headers()
                self.wfile.write(csv_text)
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    return DashboardHandler


def print_cli_report(config: Dict[str, Any], tier: str = "", start_str: str = "", end_str: str = "") -> None:
    payload = build_stats_payload(config, collector=None, tier=tier, start_str=start_str, end_str=end_str)
    print(f"=== PC Wattage & TNB Cost Report ({payload['now']}) ===")
    print(f"Tariff: {payload['tariff']['label']} (RM {payload['tariff']['effective_rm_per_kwh']}/kWh)")
    print()

    def fmt_row(label: str, d: Dict[str, Any]) -> str:
        return (
            f"{label:<14} | {d['tracked_hours']:>6.2f} h | "
            f"Avg {d['avg_wall_w']:>6.1f} W (CPU {d['avg_cpu_w']:>5.1f} W, GPU {d['avg_gpu_w']:>5.1f} W) | "
            f"{d['kwh']:>7.4f} kWh | RM {d['cost_rm']:>6.2f}"
        )

    print(fmt_row("Today", payload["today"]))
    print(fmt_row("This Month", payload["this_month"]))
    print(fmt_row("Last 30 Days", payload["last_30_days"]))
    print(fmt_row("All Time", payload["all_time"]))
    if payload["custom"]:
        print(fmt_row("Custom Range", payload["custom"]))

    print()
    p24 = payload["projected_30d_24_7"]
    print(f"Projected 30d (if 24/7 at {p24['avg_wall_w']:.1f} W): {p24['kwh']:.2f} kWh | RM {p24['cost_rm']:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="PC Wattage Tracker & Malaysia TNB Electricity Cost Calculator")
    sub = parser.add_subparsers(dest="command")

    run_p = sub.add_parser("run", help="Run background collector + local web dashboard")
    run_p.add_argument("--no-web", action="store_true", help="Run collector only without web dashboard")

    rep_p = sub.add_parser("report", help="Print CLI summary report from SQLite database")
    rep_p.add_argument("--tier", default="", choices=["", "under_800", "801_to_1500", "above_1500"])
    rep_p.add_argument("--start", default="", help="Start date (YYYY-MM-DD)")
    rep_p.add_argument("--end", default="", help="End date (YYYY-MM-DD)")

    args = parser.parse_args()
    init_db()
    config = load_config()

    if args.command == "report":
        print_cli_report(config, tier=args.tier, start_str=args.start, end_str=args.end)
        return

    collector = PowerCollector(config)
    collector.start()

    host = config.get("dashboard_host", "127.0.0.1")
    port = int(config.get("dashboard_port", 8765))

    server: Optional[ThreadingHTTPServer] = None
    if not getattr(args, "no_web", False):
        server = ThreadingHTTPServer((host, port), make_handler(config, collector))
        print(f"PC Wattage Tracker running at http://{host}:{port}", flush=True)
    else:
        print("PC Wattage Tracker collector running (no web server).", flush=True)

    def handle_shutdown(signum: int, frame: Any) -> None:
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
                signal.pause() if hasattr(signal, "pause") else __import__("time").sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        collector.stop()
        if server:
            server.server_close()


if __name__ == "__main__":
    main()
