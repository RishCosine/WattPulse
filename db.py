# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

import csv
import io
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# WATTPULSE_DATA_DIR lets a development copy run against its own database without touching the
# installed app's history in %LOCALAPPDATA%\WattPulse.
DATA_DIR = (
    Path(os.environ["WATTPULSE_DATA_DIR"])
    if os.environ.get("WATTPULSE_DATA_DIR")
    else Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "WattPulse"
)
DB_PATH = DATA_DIR / "wattage.db"
BACKUP_DIR = DATA_DIR / "backups"
USER_CONFIG_PATH = DATA_DIR / "config.json"


class _ClosingConnection(sqlite3.Connection):
    """`with get_connection() as conn:` commits (or rolls back) and then closes.

    A plain sqlite3 connection's context manager only ends the transaction and leaves the
    connection open until garbage collection, so every sample left a file handle behind."""

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=20, factory=_ClosingConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def _init_schema(conn: sqlite3.Connection) -> None:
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
            last_seen_epoch REAL NOT NULL DEFAULT 0,
            last_seen_ts TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (hour_bucket, app_name)
        );
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(app_hourly)").fetchall()}
    if "last_seen_epoch" not in cols:
        conn.execute("ALTER TABLE app_hourly ADD COLUMN last_seen_epoch REAL NOT NULL DEFAULT 0")
    if "last_seen_ts" not in cols:
        conn.execute("ALTER TABLE app_hourly ADD COLUMN last_seen_ts TEXT NOT NULL DEFAULT ''")
    conn.execute("UPDATE app_hourly SET last_seen_epoch = epoch_hour, last_seen_ts = hour_bucket WHERE last_seen_epoch = 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_app_hourly_epoch ON app_hourly(epoch_hour);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_app_hourly_cat ON app_hourly(category);")


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        _init_schema(conn)


def _sqlite_online_copy(src_path: Path, dst_path: Path) -> None:
    """Safely copy an SQLite DB (including WAL contents) using SQLite's online backup API."""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(src_path), timeout=20)
    dst_conn = sqlite3.connect(str(dst_path), timeout=20)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()


def _quick_check(db_path: Path) -> bool:
    if not db_path.exists() or db_path.stat().st_size == 0:
        return False
    try:
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            row = conn.execute("PRAGMA quick_check;").fetchone()
            return bool(row and row[0] == "ok")
        finally:
            conn.close()
    except Exception:
        return False


def migrate_legacy_data(repo_dir: Path) -> None:
    """Move legacy repo-local DB & config into persistent %LOCALAPPDATA%\\WattPulse\\."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    legacy_db = repo_dir / "data" / "wattage.db"
    if not DB_PATH.exists() and legacy_db.exists() and _quick_check(legacy_db):
        tmp = DATA_DIR / "wattage.migrate.tmp.db"
        try:
            _sqlite_online_copy(legacy_db, tmp)
            if _quick_check(tmp):
                os.replace(tmp, DB_PATH)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    legacy_cfg = repo_dir / "config.json"
    if not USER_CONFIG_PATH.exists() and legacy_cfg.exists():
        shutil.copy2(legacy_cfg, USER_CONFIG_PATH)


def _prune_backups() -> None:
    if not BACKUP_DIR.exists():
        return
    daily = sorted(BACKUP_DIR.glob("daily-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in daily[14:]:
        old.unlink(missing_ok=True)

    other = sorted(
        [p for p in BACKUP_DIR.glob("*.db") if not p.name.startswith("daily-")],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in other[20:]:
        old.unlink(missing_ok=True)


def create_backup(prefix: str = "manual", db_path: Path = DB_PATH) -> Path:
    """Create an atomic, verified SQLite snapshot inside BACKUP_DIR."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not db_path.exists():
        init_db(db_path)

    stamp = datetime.now().strftime("%Y-%m-%d" if prefix == "daily" else "%Y-%m-%d_%H%M%S")
    target = BACKUP_DIR / f"{prefix}-{stamp}.db"
    tmp = BACKUP_DIR / f".tmp-{prefix}-{os.getpid()}.db"
    try:
        _sqlite_online_copy(db_path, tmp)
        if not _quick_check(tmp):
            raise RuntimeError("Backup verification failed quick_check.")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)

    _prune_backups()
    return target


def maybe_create_daily_backup(db_path: Path = DB_PATH) -> Optional[Path]:
    if not db_path.exists():
        return None
    today_file = BACKUP_DIR / f"daily-{datetime.now().strftime('%Y-%m-%d')}.db"
    if today_file.exists():
        return None
    return create_backup(prefix="daily", db_path=db_path)


def ensure_db_healthy(db_path: Path = DB_PATH) -> None:
    """Verify DB integrity on startup; auto-recover from latest healthy backup if corrupt."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not db_path.exists():
        return
    if _quick_check(db_path):
        return

    corrupt_copy = DATA_DIR / f"wattage.corrupt.{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    try:
        os.replace(db_path, corrupt_copy)
    except Exception:
        pass

    backups = sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for b in backups:
        if _quick_check(b):
            _sqlite_online_copy(b, db_path)
            return


def list_backups() -> List[Dict[str, Any]]:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: List[Dict[str, Any]] = []
    for p in files:
        st = p.stat()
        btype = p.name.split("-")[0] if "-" in p.name else "backup"
        out.append(
            {
                "filename": p.name,
                "type": btype,
                "size_kb": round(st.st_size / 1024.0, 1),
                "created_at": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            }
        )
    return out


def validate_backup_path(filename: str) -> Path:
    clean = Path(filename).name
    if not filename or clean != filename or not clean.endswith(".db"):
        raise ValueError("Invalid backup filename.")
    target = BACKUP_DIR / clean
    if not target.exists():
        raise FileNotFoundError(f"Backup '{clean}' not found.")
    return target


def restore_backup(filename: str, db_path: Path = DB_PATH) -> Dict[str, Any]:
    target = validate_backup_path(filename)
    if not _quick_check(target):
        raise ValueError("Selected backup failed integrity verification.")

    if db_path.exists() and _quick_check(db_path):
        create_backup(prefix="pre-restore", db_path=db_path)

    src_conn = sqlite3.connect(str(target), timeout=20)
    dst_conn = sqlite3.connect(str(db_path), timeout=20)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()

    init_db(db_path)
    stats = get_db_stats(db_path)
    return {"restored": filename, **stats}


def create_temp_db_snapshot(db_path: Path = DB_PATH) -> Path:
    if not db_path.exists():
        init_db(db_path)
    fd, tmp_name = tempfile.mkstemp(prefix="wattpulse-export-", suffix=".db")
    os.close(fd)
    tmp_path = Path(tmp_name)
    _sqlite_online_copy(db_path, tmp_path)
    return tmp_path


def export_full_backup_json(config: Dict[str, Any], db_path: Path = DB_PATH) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        samples = [
            dict(r)
            for r in conn.execute(
                "SELECT ts, epoch, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh, gpu_util, gpu_pstate FROM samples ORDER BY epoch ASC"
            ).fetchall()
        ]
        app_hourly = [
            dict(r)
            for r in conn.execute(
                "SELECT hour_bucket, epoch_hour, app_name, category, tracked_s, cpu_wh, gpu_wh, wall_wh, peak_w, last_seen_epoch, last_seen_ts FROM app_hourly ORDER BY epoch_hour ASC"
            ).fetchall()
        ]

    return {
        "format": "wattpulse-backup-v1",
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "config": config,
        "samples": samples,
        "app_hourly": app_hourly,
    }


def _merge_or_replace_rows(
    conn: sqlite3.Connection,
    samples: List[Dict[str, Any]],
    app_hourly: List[Dict[str, Any]],
    mode: str,
) -> Dict[str, Any]:
    if mode == "replace":
        conn.execute("DELETE FROM samples")
        conn.execute("DELETE FROM app_hourly")

    existing_epochs = set()
    if mode != "replace":
        for r in conn.execute("SELECT ROUND(epoch, 1) AS ep FROM samples").fetchall():
            existing_epochs.add(r[0])

    sample_batch = []
    for s in samples:
        ep = float(s["epoch"])
        ep_key = round(ep, 1)
        if mode != "replace" and ep_key in existing_epochs:
            continue
        existing_epochs.add(ep_key)
        sample_batch.append(
            (
                str(s["ts"]),
                ep,
                float(s["interval_s"]),
                float(s["cpu_w"]),
                float(s["gpu_w"]),
                float(s.get("overhead_w", 18.0)),
                float(s["wall_w"]),
                float(s["wh"]),
                s.get("gpu_util"),
                s.get("gpu_pstate"),
            )
        )

    if sample_batch:
        conn.executemany(
            """
            INSERT INTO samples (ts, epoch, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh, gpu_util, gpu_pstate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            sample_batch,
        )

    app_batch = [
        (
            str(a["hour_bucket"]),
            float(a["epoch_hour"]),
            str(a["app_name"]),
            str(a.get("category", "App")),
            float(a.get("tracked_s", 0.0)),
            float(a.get("cpu_wh", 0.0)),
            float(a.get("gpu_wh", 0.0)),
            float(a.get("wall_wh", 0.0)),
            float(a.get("peak_w", 0.0)),
            float(a.get("last_seen_epoch") or a["epoch_hour"]),
            str(a.get("last_seen_ts") or a["hour_bucket"]),
        )
        for a in app_hourly
    ]

    if app_batch:
        conn.executemany(
            """
            INSERT INTO app_hourly (hour_bucket, epoch_hour, app_name, category, tracked_s, cpu_wh, gpu_wh, wall_wh, peak_w, last_seen_epoch, last_seen_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(hour_bucket, app_name) DO UPDATE SET
                category = excluded.category,
                tracked_s = MAX(app_hourly.tracked_s, excluded.tracked_s),
                cpu_wh = MAX(app_hourly.cpu_wh, excluded.cpu_wh),
                gpu_wh = MAX(app_hourly.gpu_wh, excluded.gpu_wh),
                wall_wh = MAX(app_hourly.wall_wh, excluded.wall_wh),
                peak_w = MAX(app_hourly.peak_w, excluded.peak_w),
                last_seen_epoch = MAX(app_hourly.last_seen_epoch, excluded.last_seen_epoch),
                last_seen_ts = CASE
                    WHEN excluded.last_seen_epoch >= app_hourly.last_seen_epoch THEN excluded.last_seen_ts
                    ELSE app_hourly.last_seen_ts
                END
            """,
            app_batch,
        )

    return {
        "imported_samples": len(sample_batch),
        "imported_app_rows": len(app_batch),
        "mode": mode,
    }


def import_backup_json(payload: Dict[str, Any], mode: str = "merge", db_path: Path = DB_PATH) -> Dict[str, Any]:
    if mode not in ("merge", "replace"):
        raise ValueError("mode must be 'merge' or 'replace'.")
    samples = payload.get("samples")
    app_hourly = payload.get("app_hourly", [])
    if not isinstance(samples, list) or not isinstance(app_hourly, list):
        raise ValueError("Invalid backup JSON: missing 'samples' list.")

    if db_path.exists() and _quick_check(db_path):
        create_backup(prefix="pre-import", db_path=db_path)

    with get_connection(db_path) as conn:
        _init_schema(conn)
        result = _merge_or_replace_rows(conn, samples, app_hourly, mode)

    return {**result, **get_db_stats(db_path)}


def import_backup_db(raw_bytes: bytes, mode: str = "merge", db_path: Path = DB_PATH) -> Dict[str, Any]:
    if mode not in ("merge", "replace"):
        raise ValueError("mode must be 'merge' or 'replace'.")
    if not raw_bytes.startswith(b"SQLite format 3\x00"):
        raise ValueError("Uploaded file is not a valid SQLite database.")

    fd, tmp_name = tempfile.mkstemp(prefix="wattpulse-import-", suffix=".db")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        tmp_path.write_bytes(raw_bytes)
        if not _quick_check(tmp_path):
            raise ValueError("Uploaded SQLite database failed integrity check.")

        src_conn = sqlite3.connect(str(tmp_path), timeout=15)
        src_conn.row_factory = sqlite3.Row
        try:
            tables = {
                r[0] for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "samples" not in tables:
                raise ValueError("Uploaded database does not contain a 'samples' table.")

            if db_path.exists() and _quick_check(db_path):
                create_backup(prefix="pre-import", db_path=db_path)

            if mode == "replace":
                dst_conn = sqlite3.connect(str(db_path), timeout=20)
                try:
                    src_conn.backup(dst_conn)
                    dst_conn.commit()
                finally:
                    dst_conn.close()
                init_db(db_path)
                stats = get_db_stats(db_path)
                return {
                    "imported_samples": stats["sample_count"],
                    "imported_app_rows": 0,
                    "mode": "replace",
                    **stats,
                }

            samples = [
                dict(r)
                for r in src_conn.execute(
                    "SELECT ts, epoch, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh, gpu_util, gpu_pstate FROM samples"
                ).fetchall()
            ]
            if "app_hourly" in tables:
                app_cols = {r[1] for r in src_conn.execute("PRAGMA table_info(app_hourly)").fetchall()}
                sel_extra = ", last_seen_epoch, last_seen_ts" if "last_seen_epoch" in app_cols else ""
                app_hourly = [
                    dict(r)
                    for r in src_conn.execute(
                        f"SELECT hour_bucket, epoch_hour, app_name, category, tracked_s, cpu_wh, gpu_wh, wall_wh, peak_w{sel_extra} FROM app_hourly"
                    ).fetchall()
                ]
            else:
                app_hourly = []
        finally:
            src_conn.close()

        with get_connection(db_path) as conn:
            _init_schema(conn)
            result = _merge_or_replace_rows(conn, samples, app_hourly, mode="merge")

        return {**result, **get_db_stats(db_path)}
    finally:
        tmp_path.unlink(missing_ok=True)


def get_min_gpu_w_in_pstate(pstate: str = "P8", days: int = 30, db_path: Path = DB_PATH) -> Optional[float]:
    """Lowest recorded GPU watts in a power state, used to seed the sensorless-GPU idle floor."""
    if not db_path.exists():
        return None
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT MIN(gpu_w) FROM samples WHERE gpu_pstate = ? AND gpu_w > 0 AND epoch >= ?",
            (pstate, (datetime.now() - timedelta(days=days)).timestamp()),
        ).fetchone()
    return float(row[0]) if row and row[0] is not None else None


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
                INSERT INTO app_hourly (hour_bucket, epoch_hour, app_name, category, tracked_s, cpu_wh, gpu_wh, wall_wh, peak_w, last_seen_epoch, last_seen_ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(hour_bucket, app_name) DO UPDATE SET
                    category = excluded.category,
                    tracked_s = app_hourly.tracked_s + excluded.tracked_s,
                    cpu_wh = app_hourly.cpu_wh + excluded.cpu_wh,
                    gpu_wh = app_hourly.gpu_wh + excluded.gpu_wh,
                    wall_wh = app_hourly.wall_wh + excluded.wall_wh,
                    peak_w = MAX(app_hourly.peak_w, excluded.peak_w),
                    last_seen_epoch = MAX(app_hourly.last_seen_epoch, excluded.last_seen_epoch),
                    last_seen_ts = CASE
                        WHEN excluded.last_seen_epoch >= app_hourly.last_seen_epoch THEN excluded.last_seen_ts
                        ELSE app_hourly.last_seen_ts
                    END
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
                        epoch,
                        ts_str,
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


def get_monthly_breakdown(
    peak_start_hour: int = 14,
    peak_end_hour: int = 22,
    db_path: Path = DB_PATH,
) -> List[Dict[str, Any]]:
    is_peak = _peak_hour_sql_expr(peak_start_hour, peak_end_hour)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                substr(ts, 1, 7) AS month,
                COUNT(DISTINCT substr(ts, 1, 10)) AS active_days,
                COUNT(*) AS sample_count,
                COALESCE(SUM(interval_s), 0) / 3600.0 AS tracked_hours,
                COALESCE(SUM(wh), 0) / 1000.0 AS kwh,
                COALESCE(SUM(CASE WHEN {is_peak} THEN wh ELSE 0 END), 0) / 1000.0 AS peak_kwh,
                COALESCE(SUM(CASE WHEN NOT ({is_peak}) THEN wh ELSE 0 END), 0) / 1000.0 AS offpeak_kwh,
                COALESCE(AVG(wall_w), 0) AS avg_wall_w,
                COALESCE(AVG(cpu_w), 0) AS avg_cpu_w,
                COALESCE(AVG(gpu_w), 0) AS avg_gpu_w,
                COALESCE(MAX(wall_w), 0) AS max_wall_w
            FROM samples
            GROUP BY month
            ORDER BY month DESC
            """
        ).fetchall()
        return [
            {
                "month": r["month"],
                "active_days": int(r["active_days"]),
                "sample_count": int(r["sample_count"]),
                "tracked_hours": round(float(r["tracked_hours"]), 2),
                "kwh": round(float(r["kwh"]), 4),
                "peak_kwh": round(float(r["peak_kwh"]), 4),
                "offpeak_kwh": round(float(r["offpeak_kwh"]), 4),
                "avg_wall_w": round(float(r["avg_wall_w"]), 1),
                "avg_cpu_w": round(float(r["avg_cpu_w"]), 1),
                "avg_gpu_w": round(float(r["avg_gpu_w"]), 1),
                "max_wall_w": round(float(r["max_wall_w"]), 1),
            }
            for r in rows
            if r["month"]
        ]


def get_month_summary(
    year_month: str,
    peak_start_hour: int = 14,
    peak_end_hour: int = 22,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    parts = year_month.strip().split("-")
    if len(parts) != 2:
        raise ValueError("Invalid month format, expected YYYY-MM.")
    y, m = int(parts[0]), int(parts[1])
    start_dt = datetime(y, m, 1, 0, 0, 0)
    next_month = datetime(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1, 0, 0, 0)
    end_dt = next_month - timedelta(microseconds=1)

    summary = get_summary(start_dt, end_dt, peak_start_hour, peak_end_hour, db_path=db_path)
    with get_connection(db_path) as conn:
        active_days = conn.execute(
            "SELECT COUNT(DISTINCT substr(ts, 1, 10)) FROM samples WHERE epoch >= ? AND epoch <= ?",
            (start_dt.timestamp(), end_dt.timestamp()),
        ).fetchone()[0]
    summary["month"] = f"{y:04d}-{m:02d}"
    summary["active_days"] = int(active_days or 0)
    return summary


def get_app_breakdown(
    start_dt: Optional[datetime] = None,
    end_dt: Optional[datetime] = None,
    category: str = "",
    sort_by: str = "cost",
    limit: int = 40,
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

    order_map = {
        "cost": "wall_kwh DESC",
        "wall": "wall_kwh DESC",
        "recent": "last_seen_epoch DESC, wall_kwh DESC",
        "gpu": "gpu_kwh DESC, wall_kwh DESC",
        "cpu": "cpu_kwh DESC, wall_kwh DESC",
        "peak": "peak_w DESC, wall_kwh DESC",
        "name": "LOWER(app_name) ASC",
    }
    order_sql = order_map.get(sort_by, "wall_kwh DESC")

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
                MAX(peak_w) AS peak_w,
                MAX(last_seen_epoch) AS last_seen_epoch,
                MAX(last_seen_ts) AS last_seen_ts
            FROM app_hourly
            {where_sql}
            GROUP BY app_name
            ORDER BY {order_sql}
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
        cpu_kwh = float(r["cpu_kwh"] or 0.0)
        gpu_kwh = float(r["gpu_kwh"] or 0.0)
        wall_kwh = float(r["wall_kwh"] or 0.0)
        avg_w = (wall_kwh * 1000.0 / hrs) if hrs > 0 else 0.0
        avg_cpu_w = (cpu_kwh * 1000.0 / hrs) if hrs > 0 else 0.0
        avg_gpu_w = (gpu_kwh * 1000.0 / hrs) if hrs > 0 else 0.0
        results.append(
            {
                "app_name": r["app_name"],
                "category": r["category"],
                "tracked_hours": round(hrs, 2),
                "cpu_kwh": round(cpu_kwh, 4),
                "gpu_kwh": round(gpu_kwh, 4),
                "wall_kwh": round(wall_kwh, 4),
                "avg_wall_w": round(avg_w, 1),
                "avg_cpu_w": round(avg_cpu_w, 1),
                "avg_gpu_w": round(avg_gpu_w, 1),
                "peak_w": round(float(r["peak_w"] or 0.0), 1),
                "last_seen_epoch": float(r["last_seen_epoch"] or 0.0),
                "last_seen_ts": str(r["last_seen_ts"] or ""),
                "share_pct": round((wall_kwh / total_kwh) * 100.0, 1) if total_kwh > 1e-8 else 0.0,
            }
        )
    return results


def get_recent_series(hours: float = 24.0, max_points: int = 240, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    start_dt = datetime.now() - timedelta(hours=float(hours))
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ts, epoch, cpu_w, gpu_w, wall_w
            FROM samples
            WHERE epoch >= ?
            ORDER BY epoch ASC
            """,
            (start_dt.timestamp(),),
        ).fetchall()

    if not rows:
        return []

    step = max(1, len(rows) // max_points)
    indices = list(range(0, len(rows), step))
    if indices[-1] != len(rows) - 1:
        indices.append(len(rows) - 1)
    return [
        {
            "ts": rows[i]["ts"],
            "epoch": rows[i]["epoch"],
            "cpu_w": rows[i]["cpu_w"],
            "gpu_w": rows[i]["gpu_w"],
            "wall_w": rows[i]["wall_w"],
        }
        for i in indices
    ]


def get_telemetry_series(hours: float = 1.0, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Return resampled line-graph series across [now - hours, now] with window-appropriate smoothing."""
    hours = max(0.25, min(720.0, float(hours)))
    start_ep = (datetime.now() - timedelta(hours=hours)).timestamp()

    if hours <= 0.25:
        bucket_sec = 0
    elif hours <= 1.0:
        bucket_sec = 30
    elif hours <= 6.0:
        bucket_sec = 300
    elif hours <= 24.0:
        bucket_sec = 900
    elif hours <= 168.0:
        bucket_sec = 3600
    else:
        bucket_sec = 14400

    with get_connection(db_path) as conn:
        if bucket_sec == 0:
            rows = conn.execute(
                """
                SELECT ts, epoch, cpu_w, gpu_w, wall_w, wall_w AS peak_w
                FROM samples
                WHERE epoch >= ?
                ORDER BY epoch ASC
                """,
                (start_ep,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    MAX(ts) AS ts,
                    AVG(epoch) AS epoch,
                    AVG(cpu_w) AS cpu_w,
                    AVG(gpu_w) AS gpu_w,
                    AVG(wall_w) AS wall_w,
                    MAX(wall_w) AS peak_w
                FROM samples
                WHERE epoch >= ?
                GROUP BY CAST(epoch / ? AS INTEGER)
                ORDER BY CAST(epoch / ? AS INTEGER) ASC
                """,
                (start_ep, bucket_sec, bucket_sec),
            ).fetchall()

    points = [
        {
            "ts": r["ts"],
            "epoch": round(float(r["epoch"]), 2),
            "cpu_w": round(float(r["cpu_w"]), 2),
            "gpu_w": round(float(r["gpu_w"]), 2),
            "wall_w": round(float(r["wall_w"]), 2),
            "peak_w": round(float(r["peak_w"]), 2),
        }
        for r in rows
    ]
    return {"bucket_sec": bucket_sec, "points": points}


def get_bucketed_series(hours: float, bucket_minutes: int, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    """Return uniform time-aligned buckets across [now - hours, now] for bar charts (6H/24H/7D)."""
    now = datetime.now()
    buckets: List[Dict[str, Any]] = []

    if bucket_minutes == 1440:
        # 7D: 7 local-midnight day buckets
        days = max(1, int(round(hours / 24.0)))
        today_mid = now.replace(hour=0, minute=0, second=0, microsecond=0)
        grid_start = today_mid - timedelta(days=days - 1)
        day_keys = []
        for i in range(days):
            b_start = grid_start + timedelta(days=i)
            b_end = b_start + timedelta(days=1)
            key = b_start.strftime("%Y-%m-%d")
            day_keys.append(key)
            buckets.append({
                "key": key,
                "label": b_start.strftime("%b %d"),
                "start_epoch": b_start.timestamp(),
                "end_epoch": b_end.timestamp(),
                "samples": 0,
                "avg_wall_w": 0.0,
                "avg_cpu_w": 0.0,
                "avg_gpu_w": 0.0,
                "peak_w": 0.0,
                "kwh": 0.0,
            })

        with get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    substr(ts, 1, 10) AS k,
                    COUNT(*) AS cnt,
                    AVG(wall_w) AS aw,
                    AVG(cpu_w) AS ac,
                    AVG(gpu_w) AS ag,
                    MAX(wall_w) AS pw,
                    SUM(wh) / 1000.0 AS kwh
                FROM samples
                WHERE epoch >= ?
                GROUP BY k
                """,
                (grid_start.timestamp(),),
            ).fetchall()

        by_key = {r["k"]: r for r in rows}
        for b in buckets:
            r = by_key.get(b["key"])
            if r:
                b["samples"] = int(r["cnt"])
                b["avg_wall_w"] = round(float(r["aw"] or 0.0), 1)
                b["avg_cpu_w"] = round(float(r["ac"] or 0.0), 1)
                b["avg_gpu_w"] = round(float(r["ag"] or 0.0), 1)
                b["peak_w"] = round(float(r["pw"] or 0.0), 1)
                b["kwh"] = round(float(r["kwh"] or 0.0), 4)
        return buckets

    if bucket_minutes == 60:
        # 24H: 24 local clock-hour buckets
        n_buckets = max(1, int(round(hours)))
        cur_hour = now.replace(minute=0, second=0, microsecond=0)
        grid_start = cur_hour - timedelta(hours=n_buckets - 1)
        for i in range(n_buckets):
            b_start = grid_start + timedelta(hours=i)
            b_end = b_start + timedelta(hours=1)
            buckets.append({
                "key": b_start.strftime("%Y-%m-%dT%H"),
                "label": b_start.strftime("%H:%M"),
                "start_epoch": b_start.timestamp(),
                "end_epoch": b_end.timestamp(),
                "samples": 0,
                "avg_wall_w": 0.0,
                "avg_cpu_w": 0.0,
                "avg_gpu_w": 0.0,
                "peak_w": 0.0,
                "kwh": 0.0,
            })

        with get_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    substr(ts, 1, 13) AS k,
                    COUNT(*) AS cnt,
                    AVG(wall_w) AS aw,
                    AVG(cpu_w) AS ac,
                    AVG(gpu_w) AS ag,
                    MAX(wall_w) AS pw,
                    SUM(wh) / 1000.0 AS kwh
                FROM samples
                WHERE epoch >= ?
                GROUP BY k
                """,
                (grid_start.timestamp(),),
            ).fetchall()

        by_key = {r["k"]: r for r in rows}
        for b in buckets:
            r = by_key.get(b["key"])
            if r:
                b["samples"] = int(r["cnt"])
                b["avg_wall_w"] = round(float(r["aw"] or 0.0), 1)
                b["avg_cpu_w"] = round(float(r["ac"] or 0.0), 1)
                b["avg_gpu_w"] = round(float(r["ag"] or 0.0), 1)
                b["peak_w"] = round(float(r["pw"] or 0.0), 1)
                b["kwh"] = round(float(r["kwh"] or 0.0), 4)
        return buckets

    # 15-min buckets (6H -> 24 buckets)
    step_sec = bucket_minutes * 60
    cur_slot_min = (now.minute // bucket_minutes) * bucket_minutes
    cur_slot = now.replace(minute=cur_slot_min, second=0, microsecond=0)
    n_buckets = max(1, int(round((hours * 60.0) / bucket_minutes)))
    grid_start = cur_slot - timedelta(seconds=step_sec * (n_buckets - 1))
    grid_start_ep = grid_start.timestamp()

    agg = [{"cnt": 0, "wall": 0.0, "cpu": 0.0, "gpu": 0.0, "peak": 0.0, "wh": 0.0} for _ in range(n_buckets)]
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT epoch, cpu_w, gpu_w, wall_w, wh FROM samples WHERE epoch >= ? ORDER BY epoch ASC",
            (grid_start_ep,),
        ).fetchall()

    for r in rows:
        idx = int((float(r["epoch"]) - grid_start_ep) // step_sec)
        if 0 <= idx < n_buckets:
            a = agg[idx]
            ww = float(r["wall_w"])
            a["cnt"] += 1
            a["wall"] += ww
            a["cpu"] += float(r["cpu_w"])
            a["gpu"] += float(r["gpu_w"])
            if ww > a["peak"]:
                a["peak"] = ww
            a["wh"] += float(r["wh"])

    for i in range(n_buckets):
        b_start = grid_start + timedelta(seconds=step_sec * i)
        b_end = b_start + timedelta(seconds=step_sec)
        a = agg[i]
        cnt = a["cnt"]
        buckets.append({
            "key": b_start.strftime("%Y-%m-%dT%H:%M"),
            "label": b_start.strftime("%H:%M"),
            "start_epoch": b_start.timestamp(),
            "end_epoch": b_end.timestamp(),
            "samples": cnt,
            "avg_wall_w": round(a["wall"] / cnt, 1) if cnt else 0.0,
            "avg_cpu_w": round(a["cpu"] / cnt, 1) if cnt else 0.0,
            "avg_gpu_w": round(a["gpu"] / cnt, 1) if cnt else 0.0,
            "peak_w": round(a["peak"], 1) if cnt else 0.0,
            "kwh": round(a["wh"] / 1000.0, 4),
        })
    return buckets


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
        # MAX(id) - MIN(id) reads two index pages instead of scanning every row like COUNT(*).
        # Rows are only ever deleted from the old end (retention pruning), so the result is exact
        # except after a merge import, where it is a close upper bound.
        row = conn.execute("SELECT MIN(id), MAX(id) FROM samples").fetchone()
    cnt = (row[1] - row[0] + 1) if row and row[0] is not None else 0
    return {"db_size_kb": size_kb, "sample_count": cnt}


def maintain_db(retention_days: int = 90, db_path: Path = DB_PATH) -> None:
    cutoff = (datetime.now() - timedelta(days=max(7, int(retention_days)))).timestamp()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM samples WHERE epoch < ?", (cutoff,))
        conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
    maybe_create_daily_backup(db_path)


def correct_gpu_history(
    correction_w: float,
    before_epoch: float,
    psu_eff: Callable[[float], float],
    min_raw_w: float = 0.0,
    dry_run: bool = False,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Apply the sensorless-GPU correction to samples recorded before it existed.

    Each sample before ``before_epoch`` gets ``gpu_w - correction_w`` (not below 0). Wall watts are
    recomputed from the new DC total with the PSU efficiency at that load, keeping the sample's own
    calibration factor, and ``wh`` follows. Per-app hourly GPU energy is reduced for the same hour:
    apps share the dynamic part (above the 8 W idle floor given to System & Idle) and are scaled
    by how much of it remains; System & Idle absorbs the rest. App wall energy drops by the removed
    GPU energy times the hour's wall/DC ratio.
    """
    floor = 8.0  # matches gpu_floor in process_monitor attribution
    conn = sqlite3.connect(str(db_path), timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, ts, interval_s, cpu_w, gpu_w, overhead_w, wall_w, wh FROM samples "
            "WHERE epoch < ? AND gpu_w >= ? ORDER BY epoch, id",
            # Raw driver estimates never fall below the learned floor; anything lower is already corrected.
            (before_epoch, max(0.01, min_raw_w)),
        ).fetchall()

        updates: List[Tuple[float, float, float, int]] = []
        hours: Dict[str, Dict[str, float]] = {}
        day_old: Dict[str, float] = {}
        day_new: Dict[str, float] = {}
        for r in rows:
            hrs = float(r["interval_s"] or 0.0) / 3600.0
            cpu, gpu, ovh = float(r["cpu_w"]), float(r["gpu_w"]), float(r["overhead_w"])
            wall_old, wh_old = float(r["wall_w"]), float(r["wh"] or 0.0)
            dc_old = cpu + gpu + ovh
            gpu_new = max(0.0, gpu - correction_w)
            dc_new = cpu + gpu_new + ovh
            # wall = dc / eff(dc) * cal  ->  keep this sample's cal, re-evaluate eff at the new load
            cal = (wall_old * psu_eff(dc_old) / dc_old) if dc_old > 0 else 1.0
            wall_new = dc_new / psu_eff(dc_new) * cal if dc_new > 0 else 0.0
            wh_new = wall_new * hrs
            updates.append((round(gpu_new, 2), round(wall_new, 2), round(wh_new, 6), int(r["id"])))

            h = hours.setdefault(str(r["ts"])[:13], {"g_old": 0.0, "g_new": 0.0, "d_old": 0.0, "d_new": 0.0, "w_old": 0.0, "dc_old": 0.0})
            h["g_old"] += gpu * hrs
            h["g_new"] += gpu_new * hrs
            h["d_old"] += max(0.0, gpu - floor) * hrs
            h["d_new"] += max(0.0, gpu_new - floor) * hrs
            h["w_old"] += wall_old * hrs
            h["dc_old"] += dc_old * hrs
            day = str(r["ts"])[:10]
            day_old[day] = day_old.get(day, 0.0) + wh_old
            day_new[day] = day_new.get(day, 0.0) + wh_new

        result = {
            "dry_run": dry_run,
            "correction_w": round(correction_w, 2),
            "samples_corrected": len(updates),
            "kwh_before": round(sum(day_old.values()) / 1000.0, 4),
            "kwh_after": round(sum(day_new.values()) / 1000.0, 4),
            "days": [
                {"day": d, "kwh_before": round(day_old[d] / 1000.0, 4), "kwh_after": round(day_new[d] / 1000.0, 4)}
                for d in sorted(day_old)
            ],
        }
        if dry_run or not updates:
            return result

        with conn:
            conn.executemany("UPDATE samples SET gpu_w = ?, wall_w = ?, wh = ? WHERE id = ?", updates)
            for hour, h in hours.items():
                removed = h["g_old"] - h["g_new"]
                if removed <= 0:
                    continue
                k = h["w_old"] / h["dc_old"] if h["dc_old"] > 0 else 1.0
                apps = conn.execute(
                    "SELECT app_name, gpu_wh FROM app_hourly WHERE substr(hour_bucket, 1, 13) = ?", (hour,)
                ).fetchall()
                if not apps:
                    continue
                f_dyn = h["d_new"] / h["d_old"] if h["d_old"] > 0 else 1.0
                left = removed
                cuts: Dict[str, float] = {}
                for a in apps:
                    if a["app_name"] != "System & Idle":
                        cut = min(float(a["gpu_wh"]) * (1.0 - f_dyn), left)
                        cuts[a["app_name"]] = cut
                        left -= cut
                for a in apps:
                    if a["app_name"] == "System & Idle":
                        cuts[a["app_name"]] = min(float(a["gpu_wh"]), max(0.0, left))
                conn.executemany(
                    """
                    UPDATE app_hourly SET
                        gpu_wh = MAX(0, gpu_wh - ?1),
                        wall_wh = MAX(0, wall_wh - ?1 * ?2)
                    WHERE substr(hour_bucket, 1, 13) = ?3 AND app_name = ?4
                    """,
                    [(cut, k, hour, name) for name, cut in cuts.items() if cut > 0],
                )
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        return result
    finally:
        conn.close()


def repair_duplicate_samples(
    poll_interval_s: float,
    dry_run: bool = False,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Undo double counting left by several trackers writing to one database at once.

    Before v1.3.0 more than one tracker could run at the same time. Each wrote a full
    sample every poll, so the same wall energy was stored several times. This walks the
    samples in time order, drops any sample closer than 60% of the poll interval to the
    last one kept, and trims each kept sample's interval to the real gap since the one
    before it. Per-app hourly totals are scaled by the same correction for their hour.
    Normal single-tracker data is left as it is.
    """
    min_gap = max(1.0, 0.6 * float(poll_interval_s))
    conn = sqlite3.connect(str(db_path), timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, ts, epoch, interval_s, wall_w, wh FROM samples ORDER BY epoch, id"
        ).fetchall()

        delete_ids: List[int] = []
        updates: List[Tuple[float, float, int]] = []
        hour_old_wh: Dict[str, float] = {}
        hour_new_wh: Dict[str, float] = {}
        hour_old_s: Dict[str, float] = {}
        hour_new_s: Dict[str, float] = {}
        changed_hours: set = set()
        day_old_wh: Dict[str, float] = {}
        day_new_wh: Dict[str, float] = {}
        prev_epoch: Optional[float] = None

        for r in rows:
            hour = str(r["ts"])[:13]
            day = hour[:10]
            old_wh = float(r["wh"] or 0.0)
            old_s = float(r["interval_s"] or 0.0)
            hour_old_wh[hour] = hour_old_wh.get(hour, 0.0) + old_wh
            hour_old_s[hour] = hour_old_s.get(hour, 0.0) + old_s
            day_old_wh[day] = day_old_wh.get(day, 0.0) + old_wh
            epoch = float(r["epoch"])

            if prev_epoch is not None and epoch - prev_epoch < min_gap:
                delete_ids.append(int(r["id"]))
                changed_hours.add(hour)
                continue

            new_s = old_s
            if prev_epoch is not None:
                gap = max(1.0, epoch - prev_epoch)
                if gap < old_s * 0.9:
                    new_s = gap
            new_wh = old_wh
            if new_s != old_s:
                new_wh = float(r["wall_w"] or 0.0) * new_s / 3600.0
                updates.append((round(new_s, 3), round(new_wh, 6), int(r["id"])))
                changed_hours.add(hour)
            hour_new_wh[hour] = hour_new_wh.get(hour, 0.0) + new_wh
            hour_new_s[hour] = hour_new_s.get(hour, 0.0) + new_s
            day_new_wh[day] = day_new_wh.get(day, 0.0) + new_wh
            prev_epoch = epoch

        hour_factors: List[Tuple[float, float, str]] = []
        for hour in sorted(changed_hours):
            old_wh = hour_old_wh.get(hour, 0.0)
            old_s = hour_old_s.get(hour, 0.0)
            f_wh = hour_new_wh.get(hour, 0.0) / old_wh if old_wh > 0 else 1.0
            f_s = hour_new_s.get(hour, 0.0) / old_s if old_s > 0 else 1.0
            hour_factors.append((f_s, f_wh, hour))

        days = []
        for day in sorted(day_old_wh):
            before = day_old_wh[day] / 1000.0
            after = day_new_wh.get(day, 0.0) / 1000.0
            if abs(before - after) > 0.0005:
                days.append({"day": day, "kwh_before": round(before, 4), "kwh_after": round(after, 4)})

        result = {
            "dry_run": dry_run,
            "min_gap_s": round(min_gap, 2),
            "samples_before": len(rows),
            "samples_deleted": len(delete_ids),
            "samples_trimmed": len(updates),
            "app_hours_scaled": len(hour_factors),
            "kwh_before": round(sum(day_old_wh.values()) / 1000.0, 4),
            "kwh_after": round(sum(day_new_wh.values()) / 1000.0, 4),
            "days": days,
        }
        if dry_run or (not delete_ids and not updates):
            return result

        with conn:
            conn.executemany("DELETE FROM samples WHERE id = ?", [(i,) for i in delete_ids])
            conn.executemany("UPDATE samples SET interval_s = ?, wh = ? WHERE id = ?", updates)
            conn.executemany(
                """
                UPDATE app_hourly SET
                    tracked_s = tracked_s * ?1,
                    cpu_wh = cpu_wh * ?2,
                    gpu_wh = gpu_wh * ?2,
                    wall_wh = wall_wh * ?2
                WHERE substr(hour_bucket, 1, 13) = ?3
                """,
                hour_factors,
            )
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        return result
    finally:
        conn.close()
