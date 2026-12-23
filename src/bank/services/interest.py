"""The end-of-day job: accrue interest every day, pay or charge it every month."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from bank.domain.clock import Clock
from bank.domain.errors import Conflict
from bank.domain.ledger import Category, Entry, Journal, TransactionKind, credit, debit
from bank.domain.money import ZERO, to_accrual, to_cents
from bank.services.posting import PostingEngine, product_of
from bank.storage import accounts, journals, parameters
from bank.storage.accounts import Account
from bank.storage.database import Conn, Database

logger = logging.getLogger(__name__)
ONE_DAY = timedelta(days=1)
_JOB_LOCK = 7_201_046


@dataclass(frozen=True, slots=True)
class DayReport:
    business_date: date
    accounts_accrued: int
    interest_paid: bool


@dataclass(frozen=True, slots=True)
class InterestService:
    db: Database
    engine: PostingEngine
    clock: Clock

    def run_missing_days(self, until: date | None = None) -> list[DayReport]:
        """Process every unfinished day up to yesterday, oldest first.

        Each account is one database transaction and every step has its own idempotency
        key. After a crash, run the job again: finished work is skipped.
        """
        last = until or self.clock.today() - ONE_DAY
        if last >= self.clock.today():
            raise Conflict("A business day can be processed only after it has ended.")
        reports: list[DayReport] = []
        with self._only_one_runner():
            day = self._next_day()
            while day is not None and day <= last:
                reports.append(self._run_day(day))
                day += ONE_DAY
        return reports

    def _run_day(self, day: date) -> DayReport:
        month_ends = (day + ONE_DAY).day == 1
        with self.db.transaction() as conn:
            open_accounts = [
                account
                for account in accounts.list_customer_accounts(conn)
                if account.status != "closed" and account.opened_on <= day
            ]
        for account in open_accounts:
            with self.db.transaction() as conn:
                self._accrue(conn, account, day)
            if month_ends:
                with self.db.transaction() as conn:
                    self._pay(conn, account, day)
        report = DayReport(day, len(open_accounts), month_ends)
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO business_days (business_date, accounts_accrued, interest_paid, "
                "completed_at) VALUES (%s, %s, %s, %s)",
                [day, report.accounts_accrued, month_ends, self.clock.now()],
            )
        logger.info(
            "business day completed",
            extra={"business_date": day.isoformat(), "accounts": report.accounts_accrued},
        )
        return report

    def _accrue(self, conn: Conn, account: Account, day: date) -> None:
        accounts.lock_balances(conn, [account.id])
        done = conn.execute(
            "SELECT 1 FROM interest_accruals WHERE account_id = %s AND accrual_date = %s",
            [account.id, day],
        ).fetchone()
        if done:
            return
        product = product_of(account)
        is_loan = account.ledger_category is Category.ASSET
        balance = journals.balance_on(conn, account.id, debit_normal=is_loan, day=day)
        values = parameters.effective(conn, product, day)
        amount = to_accrual(product.daily_interest(balance, day, values))
        transaction_id: UUID | None = None
        if amount > ZERO:
            from_id, to_id = (
                (accounts.INTEREST_RECEIVABLE, accounts.INTEREST_INCOME)
                if is_loan
                else (accounts.INTEREST_EXPENSE, accounts.INTEREST_PAYABLE)
            )
            entries = (debit(from_id, amount), credit(to_id, amount))
            transaction_id = self.engine.post(
                conn,
                Journal(TransactionKind.INTEREST_ACCRUAL, entries, f"Interest {account.number}"),
                key=f"accrual:{account.id}:{day}",
                created_by=None,
                value_date=day,
            ).id
        conn.execute(
            "INSERT INTO interest_accruals (account_id, accrual_date, balance, amount, "
            "transaction_id) VALUES (%s, %s, %s, %s, %s)",
            [account.id, day, balance, amount, transaction_id],
        )

    def _pay(self, conn: Conn, account: Account, month_end: date) -> None:
        """Pay deposit interest less tax, or add loan interest to the amount owed."""
        accounts.lock_balances(conn, [account.id])
        row = conn.execute(
            "SELECT coalesce(sum(amount), 0) AS accrued FROM interest_accruals "
            "WHERE account_id = %s AND paid_by IS NULL AND accrual_date <= %s",
            [account.id, month_end],
        ).fetchone()
        accrued: Decimal = row["accrued"] if row else ZERO
        gross = to_cents(accrued)
        if gross == ZERO:
            return  # Less than half a cent stays accrued until next month.
        if account.ledger_category is Category.ASSET:
            entries = _charge_loan(account.id, accrued, gross)
        else:
            entries = _pay_deposit(account.id, accrued, gross, _tax_rate(conn, account))
        posted = self.engine.post(
            conn,
            Journal(TransactionKind.INTEREST_PAYMENT, entries, f"Interest to {month_end}"),
            key=f"interest:{account.id}:{month_end}",
            created_by=None,
            value_date=month_end + ONE_DAY,
        )
        conn.execute(
            "UPDATE interest_accruals SET paid_by = %s "
            "WHERE account_id = %s AND paid_by IS NULL AND accrual_date <= %s",
            [posted.id, account.id, month_end],
        )

    def _next_day(self) -> date | None:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT (SELECT max(business_date) + 1 FROM business_days) AS following, "
                "(SELECT min(opened_on) FROM accounts WHERE NOT is_internal) AS first_opened"
            ).fetchone()
        assert row is not None  # noqa: S101 - a SELECT without FROM returns one row
        day: date | None = row["following"] or row["first_opened"]
        return day

    @contextmanager
    def _only_one_runner(self) -> Iterator[None]:
        """Hold a lock for the whole run, on its own connection."""
        with self.db.session() as conn:
            row = conn.execute("SELECT pg_try_advisory_lock(%s) AS taken", [_JOB_LOCK]).fetchone()
            if not (row and row["taken"]):
                raise Conflict("The end-of-day job is already running.")
            try:
                yield
            finally:
                conn.execute("SELECT pg_advisory_unlock(%s)", [_JOB_LOCK])


def _tax_rate(conn: Conn, account: Account) -> Decimal:
    row = conn.execute(
        "SELECT withholding_rate FROM customers WHERE id = %s", [account.customer_id]
    ).fetchone()
    assert row is not None  # noqa: S101 - guaranteed by a foreign key
    rate: Decimal = row["withholding_rate"]
    return rate


def _pay_deposit(
    account_id: UUID, accrued: Decimal, gross: Decimal, tax_rate: Decimal
) -> tuple[Entry, ...]:
    entries = [debit(accounts.INTEREST_PAYABLE, accrued), credit(account_id, gross)]
    entries += _rounding(accounts.INTEREST_EXPENSE, gross - accrued)
    tax = to_cents(gross * tax_rate)
    if tax > ZERO:
        entries += [debit(account_id, tax), credit(accounts.WITHHOLDING_TAX, tax)]
    return tuple(entries)


def _charge_loan(account_id: UUID, accrued: Decimal, gross: Decimal) -> tuple[Entry, ...]:
    entries = [debit(account_id, gross), credit(accounts.INTEREST_RECEIVABLE, accrued)]
    entries += _rounding(accounts.INTEREST_INCOME, accrued - gross)
    return tuple(entries)


def _rounding(account_id: UUID, missing_debit: Decimal) -> list[Entry]:
    """The fraction of a cent between five-decimal accruals and whole cents."""
    if missing_debit == ZERO:
        return []
    if missing_debit > ZERO:
        return [debit(account_id, missing_debit)]
    return [credit(account_id, -missing_debit)]
