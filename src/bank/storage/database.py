"""Connection pool and database transactions."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

Conn = Connection[DictRow]
Row = dict[str, Any]


class Database:
    def __init__(self, url: str, *, pool_size: int = 10) -> None:
        self._pool: ConnectionPool[Conn] = ConnectionPool(
            url,
            min_size=1,
            max_size=pool_size,
            open=False,
            timeout=5,
            kwargs={
                "row_factory": dict_row,
                "application_name": "mini-core-bank",
                # A stuck query or lock must not hold the ledger.
                "options": "-c search_path=bank -c statement_timeout=10s -c lock_timeout=5s "
                "-c idle_in_transaction_session_timeout=30s -c timezone=UTC",
            },
        )

    def open(self) -> None:
        self._pool.open(wait=True)

    def close(self) -> None:
        self._pool.close()

    @contextmanager
    def transaction(self, *, customer_id: UUID | None = None) -> Iterator[Conn]:
        """One database transaction: commit on success, roll back on any error.

        With `customer_id`, row-level security hides every other customer's rows.
        """
        with self._pool.connection() as conn, conn.transaction():
            if customer_id is not None:
                conn.execute("SELECT set_config('app.customer_id', %s, true)", [str(customer_id)])
            yield conn

    @contextmanager
    def session(self) -> Iterator[Conn]:
        """A connection in autocommit mode, for locks that outlive a transaction."""
        with self._pool.connection() as conn:
            conn.autocommit = True
            try:
                yield conn
            finally:
                conn.autocommit = False

    def is_ready(self) -> bool:
        try:
            with self.transaction() as conn:
                conn.execute("SELECT 1 FROM accounts LIMIT 1")
        except Exception:  # Readiness must answer, whatever went wrong.
            return False
        return True
