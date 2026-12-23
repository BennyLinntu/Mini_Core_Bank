"""Appends to the audit log. The database links the hashes."""

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb

from bank.storage.database import Conn


def record(
    conn: Conn,
    *,
    at: datetime,
    actor_id: UUID | None,
    action: str,
    entity: str,
    entity_id: UUID | str,
    details: Mapping[str, object] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit_log (occurred_at, actor_id, action, entity, entity_id, details, "
        "prev_hash, hash) VALUES (%s, %s, %s, %s, %s, %s, '', '')",
        [at, actor_id, action, entity, str(entity_id), Jsonb(dict(details or {}))],
    )


def first_broken_entry(conn: Conn) -> int | None:
    row = conn.execute("SELECT first_broken_audit_entry() AS id").fetchone()
    return row["id"] if row else None
