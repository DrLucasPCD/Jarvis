from __future__ import annotations

from agent.config import Settings
from agent.memory.postgres_store import PostgresMemoryStore
from agent.memory.store import MemoryStore


def create_memory_store(settings: Settings):
    if settings.database_url.startswith("sqlite:///"):
        return MemoryStore(db_path=settings.sqlite_path())
    if settings.database_url.startswith("postgresql://") or settings.database_url.startswith("postgres://"):
        return PostgresMemoryStore(dsn=settings.database_url)
    raise ValueError("DATABASE_URL não suportada. Use sqlite:///... ou postgresql://...")
