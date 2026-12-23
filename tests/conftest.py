"""Shared fixtures. Database tests run against a real PostgreSQL server.

Each test gets its own database, copied from a migrated template. History cannot be deleted
in this system, so cleaning up between tests would not work.
"""

import base64
import os
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import count
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from bank import container
from bank.config import Settings
from bank.container import Container
from bank.domain.clock import FixedClock
from bank.security.permissions import Actor, Role
from bank.storage.migrations import migrate

ZONE = ZoneInfo("Pacific/Auckland")
PASSWORD = "correct horse battery staple"
SERVER = os.environ.get("BANK_TEST_DATABASE_URL")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "db_url" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.db)
            if not SERVER:
                item.add_marker(pytest.mark.skip(reason="BANK_TEST_DATABASE_URL is not set"))


@dataclass(frozen=True)
class TestServer:
    __test__ = False
    template: str
    api_user: str
    api_password: str

    def admin(self, database: str = "postgres") -> psycopg.Connection:
        assert SERVER
        return psycopg.connect(make_conninfo(SERVER, dbname=database), autocommit=True)


@pytest.fixture(scope="session")
def server() -> Iterator[TestServer]:
    assert SERVER
    suffix = secrets.token_hex(4)
    info = TestServer(f"bank_template_{suffix}", f"bank_test_{suffix}", secrets.token_hex(16))
    template, user = sql.Identifier(info.template), sql.Identifier(info.api_user)
    with info.admin() as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(template))
        migrate(make_conninfo(SERVER, dbname=info.template))
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} IN ROLE bank_app").format(
                user, sql.Literal(info.api_password)
            )
        )
    yield info
    with info.admin() as conn:
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(template))
        conn.execute(sql.SQL("DROP ROLE {}").format(user))


@pytest.fixture
def database(server: TestServer) -> Iterator[str]:
    name = f"bank_case_{secrets.token_hex(6)}"
    with server.admin() as conn:
        conn.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(name), sql.Identifier(server.template)
            )
        )
        yield name
        conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def db_url(server: TestServer, database: str) -> str:
    """Connects with the same limited rights as the real API."""
    assert SERVER
    return make_conninfo(
        SERVER, dbname=database, user=server.api_user, password=server.api_password
    )


@pytest.fixture
def owner(server: TestServer, database: str) -> Iterator[psycopg.Connection]:
    """A database administrator, used to simulate tampering."""
    with server.admin(database) as conn:
        conn.execute("SET search_path = bank")
        yield conn


@pytest.fixture
def settings(db_url: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=db_url,
        jwt_secret=secrets.token_urlsafe(48),
        field_encryption_key=base64.b64encode(secrets.token_bytes(32)).decode(),
        pool_size=12,
        login_rate_per_minute=1000,
        request_rate_per_minute=100_000,
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2026, 3, 10, 10, 0, tzinfo=ZONE).astimezone(UTC), ZONE)


@pytest.fixture
def bank(settings: Settings, clock: FixedClock) -> Iterator[Container]:
    services = container.build(settings, clock=clock)
    services.db.open()
    yield services
    services.db.close()


class World:
    """Short helpers, so that each test shows only what matters to it."""

    def __init__(self, bank: Container, clock: FixedClock) -> None:
        self.bank, self.clock = bank, clock
        self._keys = count(1)
        self.staff = {role: self._staff(role) for role in Role if role is not Role.CUSTOMER}
        self.teller = self.staff[Role.TELLER]

    def _staff(self, role: Role, name: str | None = None) -> Actor:
        name = name or f"{role}.one"
        return Actor(self.bank.authentication.create_staff(name, PASSWORD, role), name, role)

    def another(self, role: Role) -> Actor:
        return self._staff(role, f"{role}.{next(self._keys)}")

    def key(self) -> str:
        return f"test-key-{next(self._keys)}"

    def customer(self, name: str, *, rate: str | None = "0.33") -> Actor:
        customer_id = self.bank.customers.register(
            self.teller,
            full_name=name.title(),
            email=f"{name}@example.com",
            username=name,
            password=PASSWORD,
            tax_number="012345678" if rate else None,
            withholding_rate=Decimal(rate) if rate else None,
        )
        user = self.one("SELECT id FROM users WHERE customer_id = %s", customer_id)
        return Actor(user["id"], name, Role.CUSTOMER, customer_id)

    def account(
        self,
        customer: Actor,
        product: str = "everyday",
        *,
        version: int | None = None,
        opening: str | None = None,
        overdraft: str = "0.00",
    ) -> UUID:
        assert customer.customer_id
        account = self.bank.customers.open_account(
            self.teller,
            customer_id=customer.customer_id,
            product_code=product,
            product_version=version,
            name=product.title(),
            overdraft_limit=Decimal(overdraft),
        )
        if opening:
            self.deposit(account.id, opening)
        return account.id

    def deposit(self, account: UUID, amount: str, key: str | None = None):
        return self.bank.payments.deposit(
            self.teller, account_id=account, amount=Decimal(amount), key=key or self.key()
        )

    def withdraw(self, account: UUID, amount: str, key: str | None = None):
        return self.bank.payments.withdraw(
            self.teller, account_id=account, amount=Decimal(amount), key=key or self.key()
        )

    def transfer(
        self, actor: Actor, source: UUID, target: UUID, amount: str, key: str | None = None
    ):
        return self.bank.payments.transfer(
            actor,
            source_id=source,
            target_number=self.number(target),
            amount=Decimal(amount),
            description="",
            key=key or self.key(),
        )

    def number(self, account: UUID) -> str:
        return self.one("SELECT number FROM accounts WHERE id = %s", account)["number"]

    def balance(self, account: UUID) -> Decimal:
        row = self.one("SELECT balance FROM balances WHERE account_id = %s", account)
        return row["balance"]

    def one(self, query: str, *values: object) -> dict:
        with self.bank.db.transaction() as conn:
            row = conn.execute(query, values).fetchone()
        assert row is not None
        return row

    def many(self, query: str, *values: object) -> list[dict]:
        with self.bank.db.transaction() as conn:
            return conn.execute(query, values).fetchall()

    def next_day(self, days: int = 1) -> None:
        self.clock.moment += timedelta(days=days)

    def assert_books_are_right(self) -> None:
        report = self.bank.reconciliation.run()
        assert report.passed, [c for c in report.checks if not c.passed]


@pytest.fixture
def world(bank: Container, clock: FixedClock) -> World:
    return World(bank, clock)


@pytest.fixture
def new_id() -> Callable[[], UUID]:
    return uuid4
