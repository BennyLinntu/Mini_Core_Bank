"""Double-entry bookkeeping without any database or framework."""

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from bank.domain.errors import UnbalancedJournal
from bank.domain.money import ZERO


class Direction(StrEnum):
    DEBIT = "D"
    CREDIT = "C"

    @property
    def opposite(self) -> "Direction":
        return Direction.CREDIT if self is Direction.DEBIT else Direction.DEBIT


class Category(StrEnum):
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"

    @property
    def normal_side(self) -> Direction:
        """The side that makes the balance grow."""
        if self in (Category.ASSET, Category.EXPENSE):
            return Direction.DEBIT
        return Direction.CREDIT


class TransactionKind(StrEnum):
    CASH_DEPOSIT = "cash_deposit"
    CASH_WITHDRAWAL = "cash_withdrawal"
    TRANSFER = "transfer"
    LOAN_DISBURSEMENT = "loan_disbursement"
    INTEREST_ACCRUAL = "interest_accrual"
    INTEREST_PAYMENT = "interest_payment"
    REVERSAL = "reversal"

    @property
    def customer_initiated(self) -> bool:
        return self in (
            TransactionKind.CASH_DEPOSIT,
            TransactionKind.CASH_WITHDRAWAL,
            TransactionKind.TRANSFER,
        )


@dataclass(frozen=True, slots=True)
class Entry:
    account_id: UUID
    direction: Direction
    amount: Decimal

    def __post_init__(self) -> None:
        if not self.amount.is_finite() or self.amount <= ZERO:
            raise UnbalancedJournal("every entry needs an amount greater than zero")

    def reversed(self) -> "Entry":
        return Entry(self.account_id, self.direction.opposite, self.amount)


def debit(account_id: UUID, amount: Decimal) -> Entry:
    return Entry(account_id, Direction.DEBIT, amount)


def credit(account_id: UUID, amount: Decimal) -> Entry:
    return Entry(account_id, Direction.CREDIT, amount)


def total(entries: tuple[Entry, ...], direction: Direction) -> Decimal:
    return sum((e.amount for e in entries if e.direction is direction), ZERO)


def natural_change(category: Category, entry: Entry) -> Decimal:
    """How much the entry changes a balance, seen from the account's normal side."""
    return entry.amount if entry.direction is category.normal_side else -entry.amount


@dataclass(frozen=True, slots=True)
class Journal:
    """One balanced set of entries. An unbalanced journal cannot be created."""

    kind: TransactionKind
    entries: tuple[Entry, ...]
    description: str = ""
    reverses_id: UUID | None = None

    def __post_init__(self) -> None:
        if len(self.entries) < 2:
            raise UnbalancedJournal("a journal needs at least two entries")
        debits = total(self.entries, Direction.DEBIT)
        credits = total(self.entries, Direction.CREDIT)
        if debits != credits:
            raise UnbalancedJournal(f"debits {debits} do not equal credits {credits}")

    @property
    def account_ids(self) -> list[UUID]:
        """Sorted, so that every caller locks accounts in the same order."""
        return sorted({entry.account_id for entry in self.entries})

    def fingerprint(self) -> str:
        """A stable hash. Two requests with the same key must have the same hash."""
        body = {
            "kind": self.kind,
            "description": self.description,
            "reverses": str(self.reverses_id) if self.reverses_id else None,
            "entries": [
                [str(e.account_id), e.direction, f"{e.amount.normalize():f}"] for e in self.entries
            ],
        }
        text = json.dumps(body, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()
