import csv
import io
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).parent / "data" / "wattage.db"


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                epoch REAL NOT NULL,
                interval_s REAL NOT NULL,
                cpu_w REAL NOT NULL,
                gpu_w REAL NOT NULL,
                overhead_w REAL NOT NULL,
                wall_w REAL NOT NULL,
                wh REAL NOT NULL,
                gpu_util REAL,
                gpu_pstate TEXT
            );
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_samples_epoch ON samples(epoch);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_samples_ts ON samples(ts);")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_hourly (
                hour_bucket TEXT NOT NULL,
                epoch_hour REAL NOT NULL,
                app_name TEXT NOT NULL,
                category TEXT NOT NULL,
                tracked_s REAL NOT NULL DEFAULT 0,
                cpu_wh REAL NOT NULL DEFAULT 0,
                gpu_wh REAL NOT NULL DEFAULT 0,
                wall_wh REAL NOT NULL DEFAULT 0,
                peak_w REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (hour_bucket, app_name)
            );
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_app_hourly_epoch ON app_hourly(epoch_hour);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_app_hourly_cat ON app_hourly(category);")


def insert_sample_and_apps(
    ts: datetime,
    interval_s: float,
    cpu_w: float,
    gpu_w: float,
    overhead_w: float,
    wall_w: float,
    gpu_util: Optional[float] = None,
    gpu_pstate: Optional[str] = None,
    apps: Optional[List[Dict[str, Any]]] = None,
    db_path: Path = DB_PATH,
) -> None:
    wh = wall_w * (interval_s / 3600.0)
    ts_str = ts.isoformat(timespec="seconds")
    epoch = ts.timestamp()

    hour_dt = ts.replace(minute=0, second=0, microsecond=0)
    hour_bucket = hour_dt.isoformat(timespec="seconds")
    epoch_hour = hour_dt.timestamp()
    hr_factor = interval_s / 3600.0

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO samples (ts, epoch, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh, gpu_util, gpu_pstate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts_str,
                epoch,
                round(interval_s, 3),
                round(cpu_w, 2),
                round(gpu_w, 2),
                round(overhead_w, 2),
                round(wall_w, 2),
                round(wh, 6),
                gpu_util,
                gpu_pstate,
            ),
        )

        if apps:
            conn.executemany(
                """
                INSERT INTO app_hourly (hour_bucket, epoch_hour, app_name, category, tracked_s, cpu_wh, gpu_wh, wall_wh, peak_w)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(hour_bucket, app_name) DO UPDATE SET
                    category = excluded.category,
                    tracked_s = app_hourly.tracked_s + excluded.tracked_s,
                    cpu_wh = app_hourly.cpu_wh + excluded.cpu_wh,
                    gpu_wh = app_hourly.gpu_wh + excluded.gpu_wh,
                    wall_wh = app_hourly.wall_wh + excluded.wall_wh,
                    peak_w = MAX(app_hourly.peak_w, excluded.peak_w)
                """,
                [
                    (
                        hour_bucket,
                        epoch_hour,
                        a["app_name"],
                        a["category"],
                        round(interval_s, 3),
                        round(a["cpu_w"] * hr_factor, 6),
                        round(a["gpu_w"] * hr_factor, 6),
                        round(a["wall_w"] * hr_factor, 6),
                        round(a["wall_w"], 2),
                    )
                    for a in apps[:25]
                ],
            )


def _peak_hour_sql_expr(peak_start: int, peak_end: int) -> str:
    if peak_start == peak_end:
        return "0"
    hr_expr = "CAST(substr(ts, 12, 2) AS INTEGER)"
    if peak_start < peak_end:
        return f"({hr_expr} >= {int(peak_start)} AND {hr_expr} < {int(peak_end)})"
    return f"({hr_expr} >= {int(peak_start)} OR {hr_expr} < {int(peak_end)})"


def get_latest_sample(db_path: Path = DB_PATH) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM samples ORDER BY epoch DESC LIMIT 1").fetchone()
        return dict(row) if row else None


def get_summary(
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
    peak_start_hour: int = 14,
    peak_end_hour: int = 22,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    clauses = []
    params: List[Any] = []
    if start_dt is not None:
        clauses.append("epoch >= ?")
        params.append(start_dt.timestamp())
    if end_dt is not None:
        clauses.append("epoch <= ?")
        params.append(end_dt.timestamp())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    is_peak = _peak_hour_sql_expr(peak_start_hour, peak_end_hour)

    with get_connection(db_path) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS sample_count,
                COALESCE(SUM(interval_s), 0) AS tracked_seconds,
                COALESCE(SUM(wh), 0) / 1000.0 AS kwh,
                COALESCE(SUM(CASE WHEN {is_peak} THEN wh ELSE 0 END), 0) / 1000.0 AS peak_kwh,
                COALESCE(SUM(CASE WHEN NOT ({is_peak}) THEN wh ELSE 0 END), 0) / 1000.0 AS offpeak_kwh,
                COALESCE(AVG(wall_w), 0) AS avg_wall_w,
                COALESCE(AVG(cpu_w), 0) AS avg_cpu_w,
                COALESCE(AVG(gpu_w), 0) AS avg_gpu_w,
                COALESCE(MAX(wall_w), 0) AS max_wall_w,
                COALESCE(MIN(wall_w), 0) AS min_wall_w
            FROM samples
            {where_sql}
            """,
            params,
        ).fetchone()
        return {
            "sample_count": row["sample_count"],
            "tracked_hours": round(row["tracked_seconds"] / 3600.0, 3),
            "kwh": round(row["kwh"], 4),
            "peak_kwh": round(row["peak_kwh"], 4),
            "offpeak_kwh": round(row["offpeak_kwh"], 4),
            "avg_wall_w": round(row["avg_wall_w"], 2),
            "avg_cpu_w": round(row["avg_cpu_w"], 2),
            "avg_gpu_w": round(row["avg_gpu_w"], 2),
            "max_wall_w": round(row["max_wall_w"], 2),
            "min_wall_w": round(row["min_wall_w"], 2),
        }


def get_daily_breakdown(
    days: int = 30,
    peak_start_hour: int = 14,
    peak_end_hour: int = 22,
    db_path: Path = DB_PATH,
) -> List[Dict[str, Any]]:
    start_dt = (datetime.now() - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    is_peak = _peak_hour_sql_expr(peak_start_hour, peak_end_hour)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                substr(ts, 1, 10) AS day,
                COUNT(*) AS sample_count,
                SUM(interval_s) / 3600.0 AS tracked_hours,
                SUM(wh) / 1000.0 AS kwh,
                SUM(CASE WHEN {is_peak} THEN wh ELSE 0 END) / 1000.0 AS peak_kwh,
                SUM(CASE WHEN NOT ({is_peak}) THEN wh ELSE 0 END) / 1000.0 AS offpeak_kwh,
                AVG(wall_w) AS avg_wall_w,
                AVG(cpu_w) AS avg_cpu_w,
                AVG(gpu_w) AS avg_gpu_w,
                MAX(wall_w) AS max_wall_w
            FROM samples
            WHERE epoch >= ?
            GROUP BY day
            ORDER BY day ASC
            """,
            (start_dt.timestamp(),),
        ).fetchall()
        return [
            {
                "day": r["day"],
                "sample_count": r["sample_count"],
                "tracked_hours": round(r["tracked_hours"], 2),
                "kwh": round(r["kwh"], 4),
                "peak_kwh": round(r["peak_kwh"], 4),
                "offpeak_kwh": round(r["offpeak_kwh"], 4),
                "avg_wall_w": round(r["avg_wall_w"], 1),
                "avg_cpu_w": round(r["avg_cpu_w"], 1),
                "avg_gpu_w": round(r["avg_gpu_w"], 1),
                "max_wall_w": round(r["max_wall_w"], 1),
            }
            for r in rows
        ]


def get_app_breakdown(
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
    category: str = "",
    limit: int = 30,
    db_path: Path = DB_PATH,
) -> List[Dict[str, Any]]:
    clauses = []
    params: List[Any] = []
    if start_dt is not None:
        clauses.append("epoch_hour >= ?")
        params.append(start_dt.replace(minute=0, second=0, microsecond=0).timestamp())
    if end_dt is not None:
        clauses.append("epoch_hour <= ?")
        params.append(end_dt.timestamp())
    if category and category.lower() != "all":
        clauses.append("LOWER(category) = LOWER(?)")
        params.append(category)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                app_name,
                MAX(category) AS category,
                SUM(tracked_s) / 3600.0 AS tracked_hours,
                SUM(cpu_wh) / 1000.0 AS cpu_kwh,
                SUM(gpu_wh) / 1000.0 AS gpu_kwh,
                SUM(wall_wh) / 1000.0 AS wall_kwh,
                MAX(peak_w) AS peak_w
            FROM app_hourly
            {where_sql}
            GROUP BY app_name
            ORDER BY wall_kwh DESC
            LIMIT ?
            """,
            params + [int(limit)],
        ).fetchall()

        total_kwh_row = conn.execute(
            f"SELECT COALESCE(SUM(wall_wh), 0) / 1000.0 AS total_kwh FROM app_hourly {where_sql}",
            params,
        ).fetchone()
        total_kwh = max(1e-9, float(total_kwh_row["total_kwh"] or 0.0))

    results: List[Dict[str, Any]] = []
    for r in rows:
        hrs = float(r["tracked_hours"] or 0.0)
        wall_kwh = float(r["wall_kwh"] or 0.0)
        avg_w = (wall_kwh * 1000.0 / hrs) if hrs > 0 else 0.0
        results.append(
            {
                "app_name": r["app_name"],
                "category": r["category"],
                "tracked_hours": round(hrs, 2),
                "cpu_kwh": round(float(r["cpu_kwh"] or 0.0), 4),
                "gpu_kwh": round(float(r["gpu_kwh"] or 0.0), 4),
                "wall_kwh": round(wall_kwh, 4),
                "avg_wall_w": round(avg_w, 1),
                "peak_w": round(float(r["peak_w"] or 0.0), 1),
                "share_pct": round((wall_kwh / total_kwh) * 100.0, 1) if total_kwh > 1e-8 else 0.0,
            }
        )
    return results


def get_recent_series(hours: int = 24, max_points: int = 240, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    start_dt = datetime.now() - timedelta(hours=hours)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ts, cpu_w, gpu_w, wall_w
            FROM samples
            WHERE epoch >= ?
            ORDER BY epoch ASC
            """,
            (start_dt.timestamp(),),
        ).fetchall()

    if not rows:
        return []

    step = max(1, len(rows) // max_points)
    return [
        {
            "ts": rows[i]["ts"],
            "cpu_w": rows[i]["cpu_w"],
            "gpu_w": rows[i]["gpu_w"],
            "wall_w": rows[i]["wall_w"],
        }
        for i in range(0, len(rows), step)
    ]


def export_csv(start_dt: Optional[datetime] = None, end_dt: Optional[datetime] = None, db_path: Path = DB_PATH) -> str:
    clauses = []
    params: List[Any] = []
    if start_dt is not None:
        clauses.append("epoch >= ?")
        params.append(start_dt.timestamp())
    if end_dt is not None:
        clauses.append("epoch <= ?")
        params.append(end_dt.timestamp())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT ts, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh, gpu_util, gpu_pstate FROM samples {where_sql} ORDER BY epoch ASC",
            params,
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["timestamp", "interval_s", "cpu_w", "gpu_w", "overhead_w", "wall_w", "wh", "gpu_util_pct", "gpu_pstate"])
    for r in rows:
        writer.writerow([r["ts"], r["interval_s"], r["cpu_w"], r["gpu_w"], r["overhead_w"], r["wall_w"], r["wh"], r["gpu_util"], r["gpu_pstate"]])
    return output.getvalue()


def export_apps_csv(start_dt: Optional[datetime] = None, end_dt: Optional[datetime] = None, db_path: Path = DB_PATH) -> str:
    rows = get_app_breakdown(start_dt=start_dt, end_dt=end_dt, limit=200, db_path=db_path)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["app_name", "category", "tracked_hours", "avg_wall_w", "peak_w", "cpu_kwh", "gpu_kwh", "wall_kwh", "share_pct"])
    for r in rows:
        writer.writerow([r["app_name"], r["category"], r["tracked_hours"], r["avg_wall_w"], r["peak_w"], r["cpu_kwh"], r["gpu_kwh"], r["wall_kwh"], r["share_pct"]])
    return output.getvalue()


def get_db_stats(db_path: Path = DB_PATH) -> Dict[str, Any]:
    size_kb = round(db_path.stat().st_size / 1024.0, 1) if db_path.exists() else 0.0
    with get_connection(db_path) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
    return {"db_size_kb": size_kb, "sample_count": cnt}


def maintain_db(retention_days: int = 90, db_path: Path = DB_PATH) -> None:
    cutoff = (datetime.now() - timedelta(days=max(7, int(retention_days)))).timestamp()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM samples WHERE epoch < ?", (cutoff,))
        conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
