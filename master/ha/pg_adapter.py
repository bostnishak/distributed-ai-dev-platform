"""Optional PostgreSQL Multi-Master HA Lease Adapter with automatic SQLite WAL fallback."""

from __future__ import annotations

import importlib
import importlib.util
import os
from typing import Any

PG_SCHEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS ha_leases ("
    "lease_key TEXT PRIMARY KEY, leader_id TEXT NOT NULL, expires_at TIMESTAMPTZ NOT NULL, "
    "term INTEGER NOT NULL DEFAULT 1, draining BOOLEAN NOT NULL DEFAULT FALSE, updated_at TIMESTAMPTZ NOT NULL)"
)


def detect_ha_backend() -> dict[str, Any]:
    """Detect whether PostgreSQL HA backend is configured & driver installed, else report SQLite WAL."""
    db_url = os.environ.get("DATABASE_URL", "").strip()
    is_pg = db_url.startswith(("postgresql://", "postgres://"))
    has_psycopg = importlib.util.find_spec("psycopg") is not None
    return {
        "active_backend": "postgresql" if (is_pg and has_psycopg) else "sqlite_wal",
        "postgres_configured": is_pg,
        "psycopg_installed": has_psycopg,
        "multi_master_ready": is_pg and has_psycopg,
    }

