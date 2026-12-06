import csv
import io
import os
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


def insert_sample(
    ts: datetime,
    interval_s: float,
    cpu_w: float,
    gpu_w: float,
    overhead_w: float,
    wall_w: float,
    gpu_util: Optional[float] = None,
    gpu_pstate: Optional[str] = None,
    db_path: Path = DB_PATH,
) -> None:
    wh = wall_w * (interval_s / 3600.0)
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO samples (ts, epoch, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh, gpu_util, gpu_pstate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts.isoformat(timespec="seconds"),
                ts.timestamp(),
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


def get_latest_sample(db_path: Path = DB_PATH) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM samples ORDER BY epoch DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


def get_summary(
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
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
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS sample_count,
                COALESCE(SUM(interval_s), 0) AS tracked_seconds,
                COALESCE(SUM(wh), 0) / 1000.0 AS kwh,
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
            "avg_wall_w": round(row["avg_wall_w"], 2),
            "avg_cpu_w": round(row["avg_cpu_w"], 2),
            "avg_gpu_w": round(row["avg_gpu_w"], 2),
            "max_wall_w": round(row["max_wall_w"], 2),
            "min_wall_w": round(row["min_wall_w"], 2),
        }


def get_daily_breakdown(days: int = 30, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    start_dt = (datetime.now() - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                substr(ts, 1, 10) AS day,
                COUNT(*) AS sample_count,
                SUM(interval_s) / 3600.0 AS tracked_hours,
                SUM(wh) / 1000.0 AS kwh,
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
                "avg_wall_w": round(r["avg_wall_w"], 1),
                "avg_cpu_w": round(r["avg_cpu_w"], 1),
                "avg_gpu_w": round(r["avg_gpu_w"], 1),
                "max_wall_w": round(r["max_wall_w"], 1),
            }
            for r in rows
        ]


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
