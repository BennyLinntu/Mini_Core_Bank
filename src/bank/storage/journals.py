"""Reads and writes transactions and postings."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from psycopg.rows import class_row

from bank.domain.errors import NotFound
from bank.domain.ledger import Direction, Entry, Journal, TransactionKind
from bank.storage.database import Conn, Row


@dataclass(frozen=True, slots=True)
class StoredTransaction:
    id: UUID
    idempotency_key: str
    request_hash: str
    kind: str
    description: str
    value_date: date
    booked_at: datetime
    created_by: UUID | None
    reverses_id: UUID | None


_COLUMNS = (
    "id, idempotency_key, request_hash, kind, description, value_date, booked_at, created_by, "
    "reverses_id"
)


def find_by_key(conn: Conn, key: str) -> StoredTransaction | None:
    with conn.cursor(row_factory=class_row(StoredTransaction)) as cursor:
        query = f"SELECT {_COLUMNS} FROM transactions WHERE idempotency_key = %s"  # noqa: S608
        return cursor.execute(query, [key]).fetchone()


def get(conn: Conn, transaction_id: UUID) -> StoredTransaction:
    with conn.cursor(row_factory=class_row(StoredTransaction)) as cursor:
        query = f"SELECT {_COLUMNS} FROM transactions WHERE id = %s"  # noqa: S608
        found = cursor.execute(query, [transaction_id]).fetchone()
    if found is None:
        raise NotFound("There is no such transaction.")
    return found


def entries_of(conn: Conn, transaction_id: UUID) -> tuple[Entry, ...]:
    rows = conn.execute(
        "SELECT account_id, direction, amount FROM postings WHERE transaction_id = %s ORDER BY id",
        [transaction_id],
    )
    return tuple(Entry(r["account_id"], Direction(r["direction"]), r["amount"]) for r in rows)


def insert_transaction(
    conn: Conn,
    *,
    transaction_id: UUID,
    key: str,
    request_hash: str,
    journal: Journal,
    posting_count: int,
    value_date: date,
    booked_at: datetime,
    created_by: UUID | None,
) -> bool:
    """Return False when another request already used the key."""
    cursor = conn.execute(
        "INSERT INTO transactions (id, idempotency_key, request_hash, kind, description, "
        "value_date, booked_at, created_by, reverses_id, posting_count) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (idempotency_key) DO NOTHING",
        [
            transaction_id,
            key,
            request_hash,
            journal.kind,
            journal.description,
            value_date,
            booked_at,
            created_by,
            journal.reverses_id,
            posting_count,
        ],
    )
    return cursor.rowcount == 1


def insert_postings(
    conn: Conn, transaction_id: UUID, lines: Sequence[tuple[Entry, Decimal | None]]
) -> None:
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO postings (transaction_id, account_id, direction, amount, balance_after) "
            "VALUES (%s, %s, %s, %s, %s)",
            [
                (transaction_id, entry.account_id, entry.direction, entry.amount, after)
                for entry, after in lines
            ],
        )


def withdrawals_in_month(conn: Conn, account_id: UUID, on: date) -> int:
    """Customer withdrawals and outgoing transfers this month that were not reversed."""
    row = conn.execute(
        "SELECT count(DISTINCT t.id) AS n FROM postings p "
        "JOIN transactions t ON t.id = p.transaction_id "
        "WHERE p.account_id = %s AND p.direction = 'D' "
        "AND t.kind = ANY(%s) AND t.value_date >= date_trunc('month', %s::date) "
        "AND t.value_date <= %s "
        "AND NOT EXISTS (SELECT FROM transactions r WHERE r.reverses_id = t.id)",
        [account_id, [TransactionKind.CASH_WITHDRAWAL, TransactionKind.TRANSFER], on, on],
    ).fetchone()
    return int(row["n"]) if row else 0


def balance_on(conn: Conn, account_id: UUID, *, debit_normal: bool, day: date) -> Decimal:
    """The balance at the end of a day, calculated from postings."""
    row = conn.execute(
        "SELECT coalesce(sum(CASE WHEN (p.direction = 'D') = %s THEN p.amount ELSE -p.amount END), "
        "0) AS balance FROM postings p JOIN transactions t ON t.id = p.transaction_id "
        "WHERE p.account_id = %s AND t.value_date <= %s",
        [debit_normal, account_id, day],
    ).fetchone()
    return row["balance"] if row else Decimal(0)


def statement(conn: Conn, account_id: UUID, *, before: int | None, limit: int) -> list[Row]:
    """Newest first. `before` is the id of the last line on the previous page."""
    return conn.execute(
        "SELECT p.id, p.transaction_id, t.kind, t.description, t.value_date, t.booked_at, "
        "p.direction, p.amount, p.balance_after "
        "FROM postings p JOIN transactions t ON t.id = p.transaction_id "
        "WHERE p.account_id = %(account)s AND (%(before)s::bigint IS NULL OR p.id < %(before)s) "
        "ORDER BY p.id DESC LIMIT %(limit)s",
        {"account": account_id, "before": before, "limit": limit},
    ).fetchall()
