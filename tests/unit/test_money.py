from decimal import Decimal

import pytest

from bank.domain.money import InvalidAmount, parse_amount, to_accrual, to_cents


def test_reads_an_exact_amount():
    assert parse_amount("25.50") == Decimal("25.50")
    assert str(parse_amount("7")) == "7.00"


@pytest.mark.parametrize(
    "text",
    ["0", "-1", "1.001", "NaN", "Infinity", "-Infinity", "abc", "", "1e30", "1000000000.01"],
)
def test_refuses_anything_that_is_not_a_payable_amount(text):
    with pytest.raises(InvalidAmount):
        parse_amount(text)


def test_half_a_cent_rounds_up():
    assert to_cents(Decimal("0.005")) == Decimal("0.01")
    assert to_cents(Decimal("2.345")) == Decimal("2.35")


def test_rounding_every_day_would_pay_the_wrong_interest():
    daily = Decimal("1234.56") * Decimal("0.04") / 365
    assert to_cents(to_accrual(daily) * 30) == Decimal("4.06")
    assert to_cents(daily) * 30 == Decimal("4.20")
