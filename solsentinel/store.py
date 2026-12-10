"""SQLite persistence for SolSentinel autonomous patrol logs and mission history."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SentinelStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS patrol_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    cycle_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    mint TEXT NOT NULL,
                    pool_address TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    action TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    evidence_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS patrol_cycles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    cycle_id TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    pools_scanned INTEGER NOT NULL,
                    alerts_generated INTEGER NOT NULL,
                    duration_ms INTEGER NOT NULL
                )
                """
            )

    def record_cycle(self, cycle_id: str, pools_scanned: int, alerts: list[dict[str, Any]], duration_ms: int) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT INTO patrol_cycles (cycle_id, started_at, pools_scanned, alerts_generated, duration_ms) VALUES (?, ?, ?, ?, ?)",
                (cycle_id, now, pools_scanned, len(alerts), duration_ms),
            )
            for a in alerts:
                conn.execute(
                    """
                    INSERT INTO patrol_alerts
                    (created_at, cycle_id, symbol, mint, pool_address, severity, action, summary, evidence_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        now,
                        cycle_id,
                        a["symbol"],
                        a["mint"],
                        a.get("pool_address", ""),
                        a["severity"],
                        a["action"],
                        a["summary"],
                        json.dumps(a.get("evidence", {})),
                    ),
                )

    def list_alerts(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM patrol_alerts ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        out = []
        for r in rows:
            out.append(
                {
                    "id": r["id"],
                    "created_at": r["created_at"],
                    "cycle_id": r["cycle_id"],
                    "symbol": r["symbol"],
                    "mint": r["mint"],
                    "pool_address": r["pool_address"],
                    "severity": r["severity"],
                    "action": r["action"],
                    "summary": r["summary"],
                    "evidence": json.loads(r["evidence_json"]),
                }
            )
        return out

    def stats(self) -> dict[str, Any]:
        with self._lock, self._conn() as conn:
            c = conn.execute("SELECT COUNT(*) AS cnt, MAX(started_at) AS last_at FROM patrol_cycles").fetchone()
            a = conn.execute("SELECT COUNT(*) AS cnt FROM patrol_alerts").fetchone()
        return {
            "total_cycles": int(c["cnt"] or 0),
            "last_patrol_utc": c["last_at"],
            "total_alerts": int(a["cnt"] or 0),
        }
