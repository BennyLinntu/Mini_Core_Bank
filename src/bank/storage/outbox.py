"""The outbox holds events until they are delivered."""

from collections.abc import Mapping

from psycopg.types.json import Jsonb

from bank.storage.database import Conn, Row


def add(conn: Conn, topic: str, payload: Mapping[str, object]) -> None:
    conn.execute(
        "INSERT INTO outbox (topic, payload) VALUES (%s, %s)", [topic, Jsonb(dict(payload))]
    )


def next_pending(conn: Conn, *, after: int, max_attempts: int) -> Row | None:
    """Take one event. SKIP LOCKED lets several workers run side by side."""
    return conn.execute(
        "SELECT id, topic, payload FROM outbox "
        "WHERE published_at IS NULL AND id > %s AND attempts < %s "
        "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED",
        [after, max_attempts],
    ).fetchone()


def mark_published(conn: Conn, event_id: int) -> None:
    conn.execute(
        "UPDATE outbox SET published_at = now(), attempts = attempts + 1 WHERE id = %s", [event_id]
    )


def mark_failed(conn: Conn, event_id: int, error: str) -> None:
    conn.execute(
        "UPDATE outbox SET attempts = attempts + 1, last_error = %s WHERE id = %s",
        [error[:500], event_id],
    )


def first_time(conn: Conn, consumer: str, event_id: int) -> bool:
    cursor = conn.execute(
        "INSERT INTO handled_events (consumer, event_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        [consumer, event_id],
    )
    return cursor.rowcount == 1


def backlog(conn: Conn) -> int:
    row = conn.execute("SELECT count(*) AS n FROM outbox WHERE published_at IS NULL").fetchone()
    return int(row["n"]) if row else 0
