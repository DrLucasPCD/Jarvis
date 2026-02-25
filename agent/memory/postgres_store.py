from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from agent.types import AuditRecord

try:
    import psycopg
except ImportError:  # pragma: no cover
    psycopg = None


@dataclass(slots=True)
class MemorySnapshot:
    short_term: list[dict[str, Any]]
    mid_term: dict[str, Any]
    long_term: dict[str, Any]


class PostgresMemoryStore:
    def __init__(self, dsn: str, short_ttl_minutes: int = 180, short_limit: int = 20) -> None:
        if psycopg is None:
            raise RuntimeError("Postgres selecionado, mas 'psycopg' não está instalado.")
        self.dsn = dsn
        self.short_ttl = timedelta(minutes=short_ttl_minutes)
        self.short_limit = short_limit
        self._init_db()

    def _connect(self):
        return psycopg.connect(self.dsn)

    def _init_db(self) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS memory_short (
                    id BIGSERIAL PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    ts TIMESTAMPTZ NOT NULL,
                    payload_json JSONB NOT NULL
                );

                CREATE TABLE IF NOT EXISTS memory_kv (
                    user_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value_json JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL,
                    PRIMARY KEY (user_id, scope, key)
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id BIGSERIAL PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    ts TIMESTAMPTZ NOT NULL,
                    message TEXT NOT NULL,
                    intent TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    risk TEXT NOT NULL,
                    model TEXT NOT NULL,
                    details_json JSONB NOT NULL
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_memory_short_user_ts ON memory_short(user_id, ts);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_user_ts ON audit_log(user_id, ts);")
            conn.commit()

    def add_short_term(self, user_id: str, item: dict[str, Any]) -> None:
        now = datetime.utcnow()
        payload = {"ts": now.isoformat(), **item}
        cutoff = now - self.short_ttl

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO memory_short(user_id, ts, payload_json) VALUES (%s, %s, %s::jsonb)",
                (user_id, now, json.dumps(payload, ensure_ascii=True)),
            )
            cur.execute("DELETE FROM memory_short WHERE user_id = %s AND ts < %s", (user_id, cutoff))
            cur.execute(
                """
                DELETE FROM memory_short
                WHERE id IN (
                    SELECT id FROM memory_short
                    WHERE user_id = %s
                    ORDER BY ts DESC
                    OFFSET %s
                )
                """,
                (user_id, self.short_limit),
            )
            conn.commit()

    def _upsert_kv(self, user_id: str, scope: str, key: str, value: Any) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO memory_kv(user_id, scope, key, value_json, updated_at)
                VALUES (%s, %s, %s, %s::jsonb, %s)
                ON CONFLICT(user_id, scope, key)
                DO UPDATE SET value_json = EXCLUDED.value_json, updated_at = EXCLUDED.updated_at
                """,
                (user_id, scope, key, json.dumps(value, ensure_ascii=True), datetime.utcnow()),
            )
            conn.commit()

    def upsert_mid_term(self, user_id: str, key: str, value: Any) -> None:
        self._upsert_kv(user_id, "mid", key, value)

    def upsert_long_term(self, user_id: str, key: str, value: Any) -> None:
        self._upsert_kv(user_id, "long", key, value)

    def _delete_kv(self, user_id: str, scope: str, key: str) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM memory_kv WHERE user_id = %s AND scope = %s AND key = %s",
                (user_id, scope, key),
            )
            conn.commit()

    def delete_mid_term(self, user_id: str, key: str) -> None:
        self._delete_kv(user_id, "mid", key)

    def delete_long_term(self, user_id: str, key: str) -> None:
        self._delete_kv(user_id, "long", key)

    def _load_scope(self, cur, user_id: str, scope: str) -> dict[str, Any]:
        cur.execute(
            "SELECT key, value_json::text FROM memory_kv WHERE user_id = %s AND scope = %s",
            (user_id, scope),
        )
        out: dict[str, Any] = {}
        for key, value_json in cur.fetchall():
            out[key] = json.loads(value_json)
        return out

    def get_snapshot(self, user_id: str) -> MemorySnapshot:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT payload_json::text FROM memory_short WHERE user_id = %s ORDER BY ts DESC LIMIT %s",
                (user_id, self.short_limit),
            )
            short_rows = cur.fetchall()
            short = [json.loads(row[0]) for row in reversed(short_rows)]
            return MemorySnapshot(
                short_term=short,
                mid_term=self._load_scope(cur, user_id, "mid"),
                long_term=self._load_scope(cur, user_id, "long"),
            )

    def append_audit(self, record: AuditRecord) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_log(user_id, ts, message, intent, decision, risk, model, details_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                """,
                (
                    record.user_id,
                    record.ts,
                    record.message,
                    record.intent.value,
                    record.decision.value,
                    record.risk.value,
                    record.model,
                    json.dumps(record.details, ensure_ascii=True),
                ),
            )
            conn.commit()
