"""Savings accounts. Version 2 adds interest tiers; version 1 accounts keep their rules."""

from datetime import date
from decimal import Decimal

from bank.domain.ledger import Category
from bank.domain.money import ZERO
from bank.products.base import (
    DAYS_IN_YEAR,
    Fee,
    Parameters,
    ParameterSpec,
    PostingContext,
    Product,
    Rejection,
    insufficient_funds,
)

ONE = Decimal(1)

FREE_WITHDRAWALS = ParameterSpec(
    "free_withdrawals_per_month",
    "Withdrawals each calendar month before the fee applies",
    default=ONE,
    minimum=ZERO,
    maximum=Decimal(100),
)
WITHDRAWAL_FEE = ParameterSpec(
    "withdrawal_fee",
    "Fee for each further withdrawal in the month",
    default=Decimal("1.00"),
    minimum=ZERO,
    maximum=Decimal("50.00"),
)


def _rate(name: str, description: str, default: str) -> ParameterSpec:
    return ParameterSpec(name, description, Decimal(default), ZERO, Decimal("0.25"))


class _Savings(Product):
    code = "savings"
    name = "Savings account"
    category = Category.LIABILITY

    def before_posting(self, context: PostingContext) -> Rejection | None:
        charges = sum((fee.amount for fee in self.fees(context)), ZERO)
        if context.change < ZERO and context.balance + context.change - charges < ZERO:
            return insufficient_funds()
        return None

    def fees(self, context: PostingContext) -> tuple[Fee, ...]:
        if context.change >= ZERO or not context.kind.customer_initiated:
            return ()
        fee = context.parameters["withdrawal_fee"]
        free = context.parameters["free_withdrawals_per_month"]
        if context.withdrawals_this_month < free or fee == ZERO:
            return ()
        return (Fee("withdrawal_fee", fee),)


class SavingsV1(_Savings):
    version = 1
    parameters = (
        _rate("annual_rate", "Interest rate a year on the whole balance", "0.0250"),
        FREE_WITHDRAWALS,
        WITHDRAWAL_FEE,
    )

    def daily_interest(self, balance: Decimal, on: date, parameters: Parameters) -> Decimal:
        return max(balance, ZERO) * parameters["annual_rate"] / DAYS_IN_YEAR


class SavingsV2(_Savings):
    """Each tier earns its own rate, like income tax brackets."""

    version = 2
    parameters = (
        _rate("tier_1_rate", "Interest rate a year up to the tier limit", "0.0300"),
        _rate("tier_2_rate", "Interest rate a year above the tier limit", "0.0200"),
        ParameterSpec(
            "tier_1_limit",
            "Balance that earns the first rate",
            default=Decimal("50000.00"),
            minimum=ZERO,
            maximum=Decimal("10000000.00"),
        ),
        FREE_WITHDRAWALS,
        WITHDRAWAL_FEE,
    )

    def daily_interest(self, balance: Decimal, on: date, parameters: Parameters) -> Decimal:
        limit = parameters["tier_1_limit"]
        lower = min(max(balance, ZERO), limit)
        upper = max(balance - limit, ZERO)
        year = lower * parameters["tier_1_rate"] + upper * parameters["tier_2_rate"]
        return year / DAYS_IN_YEAR
