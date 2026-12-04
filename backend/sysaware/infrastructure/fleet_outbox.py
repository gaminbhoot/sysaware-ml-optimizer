"""Persist completed Fleet reports until their hub acknowledges them."""

import json
import os
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import memoization
from .logging_utils import get_logger

logger = get_logger("sysaware.fleet.outbox")


def _outbox_path() -> Path:
    override = os.getenv("SYSAWARE_FLEET_OUTBOX_PATH")
    return Path(override) if override else Path(memoization.CACHE_FILE).with_name("fleet-outbox.db")


def queue_report(hub: str, payload: dict) -> str:
    path = _outbox_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    report_id = str(uuid.uuid4())
    report = {
        **payload,
        "report_id": report_id,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                report_id TEXT PRIMARY KEY,
                hub TEXT NOT NULL,
                payload TEXT NOT NULL,
                rejected_status INTEGER
            )
        """)
        conn.execute(
            "INSERT INTO reports (report_id, hub, payload) VALUES (?, ?, ?)",
            (report_id, hub.rstrip("/"), json.dumps(report, allow_nan=False)),
        )
    return report_id


def flush_reports(hub: str, headers: dict[str, str]) -> set[str]:
    """Try a bounded batch for the selected hub, keeping failures on disk."""
    path = _outbox_path()
    if not path.is_file():
        return set()

    hub = hub.rstrip("/")
    delivered = set()
    with closing(sqlite3.connect(path)) as conn:
        rows = conn.execute(
            "SELECT report_id, payload FROM reports WHERE hub = ? AND rejected_status IS NULL ORDER BY rowid LIMIT 20",
            (hub,),
        ).fetchall()
        for report_id, payload in rows:
            try:
                response = requests.post(
                    f"{hub}/api/telemetry/ingest", json=json.loads(payload),
                    headers=headers, timeout=5, allow_redirects=False,
                )
                if response.status_code == 200 and response.json().get("status") == "success":
                    with conn:
                        conn.execute("DELETE FROM reports WHERE report_id = ?", (report_id,))
                    delivered.add(report_id)
                elif response.status_code in {400, 422}:
                    with conn:
                        conn.execute("UPDATE reports SET rejected_status = ? WHERE report_id = ?", (response.status_code, report_id))
                    logger.warning("Fleet report %s was rejected (HTTP %s) and is retained at %s.", report_id, response.status_code, path)
                else:
                    logger.warning("Fleet delivery paused at %s (HTTP %s). Reports remain queued.", hub, response.status_code)
                    break
            except (requests.RequestException, ValueError, AttributeError) as exc:
                logger.warning("Fleet delivery paused at %s. Reports remain queued: %s", hub, exc)
                break
    return delivered
