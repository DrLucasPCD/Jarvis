from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agent.types import AuditRecord


@dataclass(slots=True)
class MemorySnapshot:
    short_term: list[dict[str, Any]]
    mid_term: dict[str, Any]
    long_term: dict[str, Any]


class MemoryStore:
    """SQLite-backed memory and audit store."""

    def __init__(self, db_path: str = "agent.db", short_ttl_minutes: int = 180, short_limit: int = 20) -> None:
        self.db_path = db_path
        self.short_ttl = timedelta(minutes=short_ttl_minutes)
        self.short_limit = short_limit
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS memory_short (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memory_kv (
                    user_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, scope, key)
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    message TEXT NOT NULL,
                    intent TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    risk TEXT NOT NULL,
                    model TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_memory_short_user_ts ON memory_short(user_id, ts);
                CREATE INDEX IF NOT EXISTS idx_audit_user_ts ON audit_log(user_id, ts);
                """
            )

    def add_short_term(self, user_id: str, item: dict[str, Any]) -> None:
        now = datetime.utcnow()
        payload = {"ts": now.isoformat(), **item}
        cutoff = (now - self.short_ttl).isoformat()

        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memory_short(user_id, ts, payload_json) VALUES (?, ?, ?)",
                (user_id, payload["ts"], json.dumps(payload, ensure_ascii=True)),
            )
            conn.execute("DELETE FROM memory_short WHERE user_id = ? AND ts < ?", (user_id, cutoff))

            rows = conn.execute(
                "SELECT id FROM memory_short WHERE user_id = ? ORDER BY ts DESC LIMIT -1 OFFSET ?",
                (user_id, self.short_limit),
            ).fetchall()
            if rows:
                conn.executemany("DELETE FROM memory_short WHERE id = ?", [(r["id"],) for r in rows])

    def _upsert_kv(self, user_id: str, scope: str, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memory_kv(user_id, scope, key, value_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, scope, key)
                DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (user_id, scope, key, json.dumps(value, ensure_ascii=True), datetime.utcnow().isoformat()),
            )

    def upsert_mid_term(self, user_id: str, key: str, value: Any) -> None:
        self._upsert_kv(user_id, "mid", key, value)

    def upsert_long_term(self, user_id: str, key: str, value: Any) -> None:
        self._upsert_kv(user_id, "long", key, value)

    def _delete_kv(self, user_id: str, scope: str, key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM memory_kv WHERE user_id = ? AND scope = ? AND key = ?",
                (user_id, scope, key),
            )

    def delete_mid_term(self, user_id: str, key: str) -> None:
        self._delete_kv(user_id, "mid", key)

    def delete_long_term(self, user_id: str, key: str) -> None:
        self._delete_kv(user_id, "long", key)

    def _load_scope(self, conn: sqlite3.Connection, user_id: str, scope: str) -> dict[str, Any]:
        rows = conn.execute(
            "SELECT key, value_json FROM memory_kv WHERE user_id = ? AND scope = ?",
            (user_id, scope),
        ).fetchall()
        out: dict[str, Any] = {}
        for r in rows:
            out[r["key"]] = json.loads(r["value_json"])
        return out

    def get_snapshot(self, user_id: str) -> MemorySnapshot:
        with self._connect() as conn:
            short_rows = conn.execute(
                "SELECT payload_json FROM memory_short WHERE user_id = ? ORDER BY ts DESC LIMIT ?",
                (user_id, self.short_limit),
            ).fetchall()
            short = [json.loads(r["payload_json"]) for r in reversed(short_rows)]
            return MemorySnapshot(
                short_term=short,
                mid_term=self._load_scope(conn, user_id, "mid"),
                long_term=self._load_scope(conn, user_id, "long"),
            )

    def append_audit(self, record: AuditRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log(user_id, ts, message, intent, decision, risk, model, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.user_id,
                    record.ts.isoformat(),
                    record.message,
                    record.intent.value,
                    record.decision.value,
                    record.risk.value,
                    record.model,
                    json.dumps(record.details, ensure_ascii=True),
                ),
            )
