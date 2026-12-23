"""The contract every banking product follows.

A product is plain Python with no database access and no clock. The posting engine and
the daily job call its hooks and act on what they return.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

from bank.domain.ledger import Category, TransactionKind
from bank.domain.money import ZERO

DAYS_IN_YEAR = Decimal(365)

Parameters = Mapping[str, Decimal]


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    """A value that staff may change without a new product version."""

    name: str
    description: str
    default: Decimal
    minimum: Decimal
    maximum: Decimal

    def accepts(self, value: Decimal) -> bool:
        return value.is_finite() and self.minimum <= value <= self.maximum


@dataclass(frozen=True, slots=True)
class PostingContext:
    """Everything a product may know about one movement on one account."""

    kind: TransactionKind
    value_date: date
    balance: Decimal
    change: Decimal
    overdraft_limit: Decimal
    withdrawals_this_month: int
    parameters: Parameters


@dataclass(frozen=True, slots=True)
class Rejection:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class Fee:
    code: str
    amount: Decimal


class Product(ABC):
    code: ClassVar[str]
    version: ClassVar[int]
    name: ClassVar[str]
    category: ClassVar[Category]
    parameters: ClassVar[tuple[ParameterSpec, ...]] = ()

    @abstractmethod
    def before_posting(self, context: PostingContext) -> Rejection | None:
        """Hook: runs before money moves. Return a Rejection to stop it."""

    def fees(self, context: PostingContext) -> tuple[Fee, ...]:
        """Hook: fees to post in the same transaction as the movement."""
        return ()

    def daily_interest(self, balance: Decimal, on: date, parameters: Parameters) -> Decimal:
        """Hook: interest for one day on the end-of-day balance, unrounded."""
        return ZERO

    def defaults(self) -> dict[str, Decimal]:
        return {spec.name: spec.default for spec in self.parameters}

    def spec(self, name: str) -> ParameterSpec | None:
        return next((spec for spec in self.parameters if spec.name == name), None)


def insufficient_funds() -> Rejection:
    return Rejection("insufficient_funds", "The available balance is too low.")
