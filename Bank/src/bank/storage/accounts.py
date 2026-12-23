"""Reads and writes accounts and their balances."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from psycopg.rows import class_row

from bank.domain.account_number import make_account_number
from bank.domain.errors import NotFound
from bank.domain.ledger import Category
from bank.products.base import Product
from bank.storage.database import Conn

CASH = UUID("00000000-0000-0000-0000-000000001000")
INTEREST_RECEIVABLE = UUID("00000000-0000-0000-0000-000000001200")
INTEREST_PAYABLE = UUID("00000000-0000-0000-0000-000000002100")
WITHHOLDING_TAX = UUID("00000000-0000-0000-0000-000000002200")
INTEREST_INCOME = UUID("00000000-0000-0000-0000-000000004000")
FEE_INCOME = UUID("00000000-0000-0000-0000-000000004100")
INTEREST_EXPENSE = UUID("00000000-0000-0000-0000-000000005000")

_COLUMNS = (
    "id, number, name, category, is_internal, customer_id, product_code, product_version, "
    "overdraft_limit, status, opened_on"
)


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    number: str
    name: str
    category: str
    is_internal: bool
    customer_id: UUID | None
    product_code: str | None
    product_version: int | None
    overdraft_limit: Decimal
    status: str
    opened_on: date

    @property
    def ledger_category(self) -> Category:
        return Category(self.category)


def get(conn: Conn, account_id: UUID) -> Account:
    with conn.cursor(row_factory=class_row(Account)) as cursor:
        query = f"SELECT {_COLUMNS} FROM accounts WHERE id = %s"  # noqa: S608
        account = cursor.execute(query, [account_id]).fetchone()
    if account is None:
        raise NotFound("There is no such account.")
    return account


def get_many(conn: Conn, account_ids: Iterable[UUID]) -> dict[UUID, Account]:
    with conn.cursor(row_factory=class_row(Account)) as cursor:
        query = f"SELECT {_COLUMNS} FROM accounts WHERE id = ANY(%s)"  # noqa: S608
        return {account.id: account for account in cursor.execute(query, [list(account_ids)])}


def find_by_number(conn: Conn, number: str) -> Account | None:
    with conn.cursor(row_factory=class_row(Account)) as cursor:
        query = f"SELECT {_COLUMNS} FROM accounts WHERE number = %s AND NOT is_internal"  # noqa: S608
        return cursor.execute(query, [number]).fetchone()


def list_customer_accounts(conn: Conn, customer_id: UUID | None = None) -> list[Account]:
    with conn.cursor(row_factory=class_row(Account)) as cursor:
        query = (
            f"SELECT {_COLUMNS} FROM accounts WHERE NOT is_internal "  # noqa: S608
            "AND (%(customer)s::uuid IS NULL OR customer_id = %(customer)s) ORDER BY number"
        )
        return cursor.execute(query, {"customer": customer_id}).fetchall()


def create(
    conn: Conn,
    *,
    customer_id: UUID,
    product: Product,
    name: str,
    overdraft_limit: Decimal,
    opened_on: date,
) -> Account:
    row = conn.execute("SELECT nextval('account_number_seq') AS value").fetchone()
    assert row is not None  # noqa: S101 - nextval always returns a row
    account_id = uuid4()
    conn.execute(
        "INSERT INTO accounts (id, number, name, category, is_internal, customer_id, "
        "product_code, product_version, overdraft_limit, opened_on) "
        "VALUES (%s, %s, %s, %s, false, %s, %s, %s, %s, %s)",
        [
            account_id,
            make_account_number(row["value"]),
            name,
            product.category,
            customer_id,
            product.code,
            product.version,
            overdraft_limit,
            opened_on,
        ],
    )
    conn.execute(
        "INSERT INTO balances (account_id, floor) VALUES (%s, %s)", [account_id, -overdraft_limit]
    )
    return get(conn, account_id)


def lock_balances(conn: Conn, account_ids: Iterable[UUID]) -> dict[UUID, Decimal]:
    """Lock customer accounts until commit, always in the same order to avoid deadlocks."""
    rows = conn.execute(
        "SELECT account_id, balance FROM balances WHERE account_id = ANY(%s) "
        "ORDER BY account_id FOR UPDATE",
        [list(account_ids)],
    )
    return {row["account_id"]: row["balance"] for row in rows}


def balances(conn: Conn, account_ids: Iterable[UUID]) -> dict[UUID, Decimal]:
    rows = conn.execute(
        "SELECT account_id, balance FROM balances WHERE account_id = ANY(%s)", [list(account_ids)]
    )
    return {row["account_id"]: row["balance"] for row in rows}


def set_balance(conn: Conn, account_id: UUID, balance: Decimal) -> None:
    conn.execute(
        "UPDATE balances SET balance = %s, updated_at = now() WHERE account_id = %s",
        [balance, account_id],
    )


def set_status(conn: Conn, account_id: UUID, status: str, closed_on: date | None = None) -> None:
    conn.execute(
        "UPDATE accounts SET status = %s, closed_on = %s WHERE id = %s",
        [status, closed_on, account_id],
    )
