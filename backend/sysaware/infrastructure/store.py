import sqlite3
import json
import os
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path
from sysaware.api import config

def _resolve_db_path() -> str:
    env_path = os.getenv("SYSAWARE_DB_PATH")
    if env_path:
        return os.path.abspath(env_path)

    default = config.PROJECT_ROOT / "data" / "telemetry.db"
    legacy = config.PROJECT_ROOT / "backend" / "data" / "telemetry.db"
    if (not default.exists() or default.stat().st_size == 0) and legacy.is_file() and legacy.stat().st_size > 0:
        # Keep using the existing SQLite file so committed WAL data stays available.
        return str(legacy)
    return str(default)

DB_PATH = _resolve_db_path()

def get_db_diagnostics() -> dict:
    exists = os.path.exists(DB_PATH)
    size = os.path.getsize(DB_PATH) if exists else 0
    tables: list[str] = []
    fleet_count = 0
    telemetry_count = 0
    try:
        if exists and size > 0:
            conn = sqlite3.connect(DB_PATH, timeout=5)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
            tables = [r[0] for r in cur.fetchall()]
            if "fleet_nodes" in tables:
                cur.execute("SELECT COUNT(*) FROM fleet_nodes")
                fleet_count = cur.fetchone()[0]
            if "telemetry" in tables:
                cur.execute("SELECT COUNT(*) FROM telemetry")
                telemetry_count = cur.fetchone()[0]
            conn.close()
    except Exception:
        pass
    return {
        "db_path": DB_PATH,
        "exists": exists,
        "size_bytes": size,
        "tables": tables,
        "fleet_count": fleet_count,
        "telemetry_count": telemetry_count,
    }

@contextmanager
def get_db():
    """Context manager for database connections with performance optimizations."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        # Performance: Enable WAL mode for better concurrent read/writes
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        yield conn
    finally:
        conn.close()

def init_db():
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS telemetry (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                machine_id TEXT,
                model_hash TEXT,
                hardware_profile TEXT,
                goal TEXT,
                latency_range TEXT,
                memory_mb REAL,
                decode_tokens_per_sec REAL,
                prefill_latency_ms REAL,
                timestamp DATETIME,
                last_seen DATETIME,
                report_id TEXT
            )
        """)
        if not any(row["name"] == "report_id" for row in cursor.execute("PRAGMA table_info(telemetry)")):
            cursor.execute("ALTER TABLE telemetry ADD COLUMN report_id TEXT")
        cursor.execute("CREATE TABLE IF NOT EXISTS telemetry_receipts (report_id TEXT PRIMARY KEY)")
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS blacklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                machine_id TEXT,
                backend TEXT,
                reason TEXT,
                timestamp DATETIME
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fleet_nodes (
                machine_id TEXT PRIMARY KEY,
                hardware_profile TEXT,
                status TEXT,
                last_seen DATETIME,
                activity_seen DATETIME
            )
        """)
        if not any(row["name"] == "activity_seen" for row in cursor.execute("PRAGMA table_info(fleet_nodes)")):
            cursor.execute("ALTER TABLE fleet_nodes ADD COLUMN activity_seen DATETIME")
            cursor.execute("UPDATE fleet_nodes SET activity_seen = last_seen")
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_nodes (
                machine_id TEXT PRIMARY KEY,
                status TEXT,
                timestamp DATETIME
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT UNIQUE,
                name TEXT,
                created_at DATETIME
            )
        """)

        # Senior ML Engineer: Model Registry for Versioning and Reference Baselining
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS model_registry (
                model_hash TEXT PRIMARY KEY,
                model_name TEXT,
                reference_latency REAL,
                reference_memory_mb REAL,
                reference_throughput REAL,
                metadata TEXT,
                timestamp DATETIME
            )
        """)
        conn.commit()

def add_device(token_hash: str, name: str):
    with get_db() as conn, conn:
        conn.execute(
            "INSERT INTO devices (token_hash, name, created_at) VALUES (?, ?, ?)",
            (token_hash, name, datetime.now(timezone.utc).isoformat()),
        )

def is_device(token_hash: str) -> bool:
    with get_db() as conn:
        return conn.execute("SELECT 1 FROM devices WHERE token_hash = ?", (token_hash,)).fetchone() is not None

def list_devices() -> list[dict]:
    with get_db() as conn:
        return [dict(row) for row in conn.execute("SELECT id, name, created_at FROM devices ORDER BY id")]

def remove_device(device_id: int) -> bool:
    with get_db() as conn, conn:
        return conn.execute("DELETE FROM devices WHERE id = ?", (device_id,)).rowcount > 0

def register_reference_model(model_hash: str, name: str, latency: float, memory: float, throughput: float = 0.0, metadata: dict = None):
    """Registers a model as a reference/baseline for drift detection."""
    with get_db() as conn:
        cursor = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()
        cursor.execute("""
            INSERT INTO model_registry (model_hash, model_name, reference_latency, reference_memory_mb, reference_throughput, metadata, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(model_hash) DO UPDATE SET
                model_name = excluded.model_name,
                reference_latency = excluded.reference_latency,
                reference_memory_mb = excluded.reference_memory_mb,
                reference_throughput = excluded.reference_throughput,
                metadata = excluded.metadata,
                timestamp = excluded.timestamp
        """, (model_hash, name, latency, memory, throughput, json.dumps(metadata or {}), now))
        conn.commit()

def detect_drift(model_hash: str, current_latency: float, current_throughput: float = None) -> dict:
    """
    Senior ML Engineer Practice: Detect performance drift against reference baseline.
    Returns drift percentages and status.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM model_registry WHERE model_hash = ?", (model_hash,))
        row = cursor.fetchone()
        if not row:
            return {"status": "no_reference", "drift_detected": False}
        
        ref = dict(row)
        latency_drift = ((current_latency - ref['reference_latency']) / ref['reference_latency']) * 100
        
        throughput_drift = 0.0
        if current_throughput and ref['reference_throughput'] > 0:
            throughput_drift = ((current_throughput - ref['reference_throughput']) / ref['reference_throughput']) * 100

        # Thresholds: >10% latency increase or >10% throughput decrease is a warning
        is_drifting = latency_drift > 10 or (throughput_drift < -10 if current_throughput else False)
        
        return {
            "status": "success",
            "drift_detected": is_drifting,
            "latency_drift_pct": round(latency_drift, 2),
            "throughput_drift_pct": round(throughput_drift, 2),
            "reference_latency": ref['reference_latency'],
            "reference_throughput": ref['reference_throughput']
        }

def create_join_request(machine_id):
    with get_db() as conn:
        cursor = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()
        cursor.execute("""
            INSERT INTO pending_nodes (machine_id, status, timestamp)
            VALUES (?, 'pending', ?)
            ON CONFLICT(machine_id) DO UPDATE SET timestamp = excluded.timestamp
        """, (machine_id, now))
        conn.commit()

def mark_node_active(machine_id):
    """Make a node show up in /api/fleet/active immediately on join.

    Heartbeats carry the real hardware_profile and will overwrite the empty
    placeholder within seconds; we only set last_seen + status so the node is
    visible to the dashboard without waiting for the first heartbeat.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()
        cursor.execute("""
            INSERT INTO pending_nodes (machine_id, status, timestamp)
            VALUES (?, 'approved', ?)
            ON CONFLICT(machine_id) DO UPDATE SET
                status = excluded.status, timestamp = excluded.timestamp
        """, (machine_id, now))
        cursor.execute("""
            INSERT INTO fleet_nodes (machine_id, hardware_profile, status, last_seen)
            VALUES (?, '{}', 'idle', ?)
            ON CONFLICT(machine_id) DO UPDATE SET
                last_seen = excluded.last_seen
        """, (machine_id, now))
        conn.commit()

def set_node_approval(machine_id, approved: bool):
    with get_db() as conn:
        cursor = conn.cursor()
        status = 'approved' if approved else 'rejected'
        cursor.execute("UPDATE pending_nodes SET status = ? WHERE machine_id = ?", (status, machine_id))
        conn.commit()

def get_node_join_status(machine_id) -> str:
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM pending_nodes WHERE machine_id = ?", (machine_id,))
        row = cursor.fetchone()
        if row:
            return row[0]
        # Older hubs tracked approved nodes only in fleet_nodes.
        cursor.execute("SELECT 1 FROM fleet_nodes WHERE machine_id = ?", (machine_id,))
        return "approved" if cursor.fetchone() else "unknown"

def update_heartbeat(machine_id, hardware_profile=None, status="idle"):
    now = datetime.now(timezone.utc).isoformat()
    profile = json.dumps(hardware_profile) if hardware_profile is not None else None
    activity_seen = now if status is not None else None
    with get_db() as conn:
        conn.execute("""
            INSERT INTO fleet_nodes (machine_id, hardware_profile, status, last_seen, activity_seen)
            VALUES (?, COALESCE(?, '{}'), COALESCE(?, 'idle'), ?, ?)
            ON CONFLICT(machine_id) DO UPDATE SET
                hardware_profile = COALESCE(?, fleet_nodes.hardware_profile),
                status = COALESCE(?, fleet_nodes.status),
                last_seen = excluded.last_seen,
                activity_seen = COALESCE(excluded.activity_seen, fleet_nodes.activity_seen)
        """, (machine_id, profile, status, now, activity_seen, profile, status))
        conn.commit()
    return now

def get_active_nodes(minutes=None):
    if minutes is None:
        # SYSAWARE_FLEET_LIVENESS_MIN is authoritative; fallback to 5 if config not importable (e.g., tests without full app)
        try:
            from sysaware.api.config import SYSAWARE_FLEET_LIVENESS_MIN
            minutes = int(SYSAWARE_FLEET_LIVENESS_MIN)
        except Exception:
            minutes = 5
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT machine_id, hardware_profile, last_seen,
                CASE WHEN status = 'benchmarking' AND activity_seen <= ?
                    THEN 'idle' ELSE status END AS status
            FROM fleet_nodes
            WHERE last_seen > ?
        """, (cutoff, cutoff))
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            d = dict(row)
            try:
                d['hardware_profile'] = json.loads(d['hardware_profile']) if d['hardware_profile'] else {}
            except Exception:
                d['hardware_profile'] = {}
            results.append(d)
        return results

def delete_node(machine_id):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM fleet_nodes WHERE machine_id = ?", (machine_id,))
        cursor.execute("DELETE FROM pending_nodes WHERE machine_id = ?", (machine_id,))
        cursor.execute("DELETE FROM telemetry WHERE machine_id = ?", (machine_id,))
        conn.commit()

def add_to_blacklist(machine_id, backend, reason):
    with get_db() as conn:
        cursor = conn.cursor()
        now = datetime.now(timezone.utc).isoformat()
        cursor.execute("""
            INSERT INTO blacklist (machine_id, backend, reason, timestamp)
            VALUES (?, ?, ?, ?)
        """, (machine_id, backend, reason, now))
        # Keep only the last 500 blacklist entries to prevent unbounded growth
        cursor.execute("""
            DELETE FROM blacklist 
            WHERE id NOT IN (
                SELECT id FROM blacklist 
                ORDER BY timestamp DESC 
                LIMIT 500
            )
        """)
        conn.commit()

def get_blacklist():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM blacklist ORDER BY timestamp DESC")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

def insert_telemetry(machine_id, hardware_profile, goal, latency_range, memory_mb, model_hash="unknown", decode_tokens_per_sec=None, prefill_latency_ms=None, report_id=None, recorded_at=None):
    with get_db() as conn:
        cursor = conn.cursor()
        if report_id is not None:
            cursor.execute("""
                INSERT INTO telemetry_receipts (report_id) VALUES (?)
                ON CONFLICT(report_id) DO NOTHING
            """, (report_id,))
            if cursor.rowcount == 0:
                return None

        now = datetime.now(timezone.utc)
        timestamp = min(now, recorded_at).astimezone(timezone.utc).isoformat() if recorded_at else now.isoformat()
        cursor.execute("""
            INSERT INTO telemetry (machine_id, model_hash, hardware_profile, goal, latency_range, memory_mb, decode_tokens_per_sec, prefill_latency_ms, timestamp, last_seen, report_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            machine_id,
            model_hash,
            json.dumps(hardware_profile),
            goal,
            json.dumps(latency_range),
            memory_mb,
            decode_tokens_per_sec,
            prefill_latency_ms,
            timestamp,
            now.isoformat(),
            report_id
        ))
        row_id = cursor.lastrowid
        # Keep only the last 5000 telemetry records to prevent database bloat
        cursor.execute("""
            DELETE FROM telemetry 
            WHERE id NOT IN (
                SELECT id FROM telemetry 
                ORDER BY timestamp DESC, id DESC
                LIMIT 5000
            )
        """)
        conn.commit()
        return {"id": row_id, "timestamp": timestamp, "last_seen": now.isoformat()}

def get_recent_telemetry(limit=50, offset=0):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM telemetry ORDER BY timestamp DESC, id DESC LIMIT ? OFFSET ?", (limit, offset))
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            d = dict(row)
            d['hardware_profile'] = json.loads(d['hardware_profile'])
            d['latency_range'] = json.loads(d['latency_range'])
            results.append(d)
        return results

def clear_telemetry_history(range_type="all"):
    with get_db() as conn:
        cursor = conn.cursor()
        
        if range_type == "today":
            cursor.execute("DELETE FROM telemetry WHERE datetime(timestamp) >= datetime('now', 'start of day')")
        elif range_type == "week":
            cursor.execute("DELETE FROM telemetry WHERE datetime(timestamp) >= datetime('now', '-7 days')")
        elif range_type == "month":
            cursor.execute("DELETE FROM telemetry WHERE datetime(timestamp) >= datetime('now', '-30 days')")
        elif range_type == "all":
            cursor.execute("DELETE FROM telemetry")
        else:
            raise ValueError(f"Unknown telemetry range: {range_type}")
            
        conn.commit()
