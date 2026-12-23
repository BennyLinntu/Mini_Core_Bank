"""Money rules. Every amount in the system is a Decimal; floats are never used."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal(0)
CENT = Decimal("0.01")
ACCRUAL_UNIT = Decimal("0.00001")
MAX_AMOUNT = Decimal("1000000000.00")


class InvalidAmount(ValueError):
    """The text or number is not a valid amount of money."""


def to_cents(value: Decimal) -> Decimal:
    """Round to whole cents. Use only when money reaches a customer."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def to_accrual(value: Decimal) -> Decimal:
    """Round to five decimals. Daily interest keeps this precision until it is paid."""
    return value.quantize(ACCRUAL_UNIT, rounding=ROUND_HALF_UP)


def parse_amount(value: str | Decimal) -> Decimal:
    """Read a positive amount with at most two decimals, or raise InvalidAmount."""
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise InvalidAmount("amount is not a number") from None
    if not amount.is_finite():
        raise InvalidAmount("amount must be a finite number")
    if amount <= ZERO:
        raise InvalidAmount("amount must be greater than zero")
    if amount > MAX_AMOUNT:
        raise InvalidAmount("amount is too large")
    if amount != to_cents(amount):
        raise InvalidAmount("amount must have at most two decimal places")
    return to_cents(amount)
