"""Runs a product in memory, so that its behaviour can be checked before release."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from bank.domain.ledger import Category, TransactionKind
from bank.domain.money import ZERO, to_accrual, to_cents
from bank.products.base import Parameters, PostingContext, Product


@dataclass(frozen=True, slots=True)
class DayResult:
    day: date
    balance: Decimal
    accrued: Decimal
    events: tuple[str, ...]


@dataclass(slots=True)
class SimulationResult:
    days: list[DayResult] = field(default_factory=list)
    interest: Decimal = ZERO
    fees: Decimal = ZERO

    @property
    def closing_balance(self) -> Decimal:
        return self.days[-1].balance if self.days else ZERO


def simulate(
    product: Product,
    *,
    start: date,
    days: int,
    opening_balance: Decimal,
    movements: Mapping[date, list[Decimal]] | None = None,
    parameters: Parameters | None = None,
    overdraft_limit: Decimal = ZERO,
) -> SimulationResult:
    """Apply movements, charge fees, accrue daily and pay interest on the first of a month."""
    values = {**product.defaults(), **(parameters or {})}
    planned = movements or {}
    result = SimulationResult()
    balance, unpaid, withdrawals = opening_balance, ZERO, 0
    for offset in range(days):
        day = start + timedelta(days=offset)
        events: list[str] = []
        if day.day == 1 and offset > 0:
            withdrawals = 0
            paid = to_cents(unpaid)
            if paid > ZERO:
                balance, unpaid = balance + paid, ZERO
                result.interest += paid
                events.append(f"interest {paid}")
        for change in planned.get(day, []):
            context = PostingContext(
                kind=TransactionKind.TRANSFER,
                value_date=day,
                balance=balance,
                change=change,
                overdraft_limit=overdraft_limit,
                withdrawals_this_month=withdrawals,
                parameters=values,
            )
            rejection = product.before_posting(context)
            if rejection:
                events.append(f"rejected {change}: {rejection.code}")
                continue
            charged = sum((fee.amount for fee in product.fees(context)), ZERO)
            sign = -1 if product.category is Category.LIABILITY else 1
            balance += change + sign * charged
            result.fees += charged
            withdrawals += change < ZERO
            events.append(f"moved {change}" + (f", fee {charged}" if charged else ""))
        unpaid += to_accrual(product.daily_interest(balance, day, values))
        result.days.append(DayResult(day, balance, unpaid, tuple(events)))
    return result
