"""Personal loan. The balance is what the customer owes, so it is an asset of the bank."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bank.domain.ledger import Category, TransactionKind
from bank.domain.money import ZERO, to_cents
from bank.products.base import (
    DAYS_IN_YEAR,
    Parameters,
    ParameterSpec,
    PostingContext,
    Product,
    Rejection,
)


class PersonalLoanV1(Product):
    code = "personal_loan"
    version = 1
    name = "Personal loan"
    category = Category.ASSET
    parameters = (
        ParameterSpec(
            "annual_rate",
            "Interest rate a year on the amount owed",
            default=Decimal("0.1095"),
            minimum=ZERO,
            maximum=Decimal("0.30"),
        ),
    )

    def before_posting(self, context: PostingContext) -> Rejection | None:
        if context.change > ZERO and context.kind is not TransactionKind.LOAN_DISBURSEMENT:
            return Rejection("loan_no_withdrawals", "Money cannot be drawn from a loan account.")
        if context.balance + context.change < ZERO:
            return Rejection("loan_overpayment", "The payment is more than the amount owed.")
        return None

    def daily_interest(self, balance: Decimal, on: date, parameters: Parameters) -> Decimal:
        return max(balance, ZERO) * parameters["annual_rate"] / DAYS_IN_YEAR


@dataclass(frozen=True, slots=True)
class Instalment:
    number: int
    payment: Decimal
    interest: Decimal
    principal: Decimal
    remaining: Decimal


def repayment_schedule(principal: Decimal, annual_rate: Decimal, months: int) -> list[Instalment]:
    """Equal monthly payments. The last one absorbs rounding, so it always ends at zero.

    The schedule is indicative: the ledger charges interest by the day, not by the month.
    """
    if months < 1 or principal <= ZERO:
        raise ValueError("principal and months must be positive")
    rate = annual_rate / 12
    if rate == ZERO:
        payment = to_cents(principal / months)
    else:
        payment = to_cents(principal * rate / (1 - (1 + rate) ** -months))
    rows: list[Instalment] = []
    remaining = principal
    for number in range(1, months + 1):
        interest = to_cents(remaining * rate)
        due = remaining + interest if number == months else min(payment, remaining + interest)
        remaining = remaining + interest - due
        rows.append(Instalment(number, due, interest, due - interest, remaining))
    return rows
