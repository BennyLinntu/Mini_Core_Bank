from datetime import date
from decimal import Decimal

import pytest

from bank.domain.errors import NotFound
from bank.domain.ledger import TransactionKind
from bank.products.base import PostingContext
from bank.products.everyday import EverydayV1
from bank.products.loan import PersonalLoanV1, repayment_schedule
from bank.products.registry import all_products, get_product, latest_product
from bank.products.savings import SavingsV1, SavingsV2
from bank.products.simulator import simulate

DAY = date(2026, 3, 10)


def context(product, *, balance, change, used=0, overdraft="0", kind=TransactionKind.TRANSFER):
    return PostingContext(
        kind=kind,
        value_date=DAY,
        balance=Decimal(balance),
        change=Decimal(change),
        overdraft_limit=Decimal(overdraft),
        withdrawals_this_month=used,
        parameters=product.defaults(),
    )


@pytest.mark.parametrize(
    ("balance", "change", "overdraft", "code"),
    [
        ("100.00", "-100.00", "0", None),
        ("100.00", "-100.01", "0", "insufficient_funds"),
        ("100.00", "-600.00", "500", None),
        ("100.00", "-600.01", "500", "insufficient_funds"),
        ("-50.00", "20.00", "0", None),
    ],
)
def test_everyday_account_stops_at_the_overdraft_limit(balance, change, overdraft, code):
    product = EverydayV1()
    result = product.before_posting(
        context(product, balance=balance, change=change, overdraft=overdraft)
    )
    assert (result.code if result else None) == code


def test_savings_charges_from_the_second_withdrawal():
    product = SavingsV2()
    first = context(product, balance="100", change="-10", used=0)
    second = context(product, balance="100", change="-10", used=1)
    assert product.fees(first) == ()
    assert [fee.amount for fee in product.fees(second)] == [Decimal("1.00")]


def test_savings_keeps_enough_money_for_the_fee():
    product = SavingsV2()
    assert product.before_posting(context(product, balance="10", change="-10", used=0)) is None
    refused = product.before_posting(context(product, balance="10", change="-10", used=1))
    assert refused is not None
    assert refused.code == "insufficient_funds"


def test_deposits_and_corrections_have_no_fee():
    product = SavingsV2()
    assert product.fees(context(product, balance="0", change="10", used=9)) == ()
    reversal = context(product, balance="50", change="-10", used=9, kind=TransactionKind.REVERSAL)
    assert product.fees(reversal) == ()


@pytest.mark.parametrize(
    ("balance", "expected_year"),
    [("0", "0"), ("50000", "1500"), ("60000", "1700"), ("-5", "0")],
)
def test_each_savings_tier_earns_its_own_rate(balance, expected_year):
    product = SavingsV2()
    daily = product.daily_interest(Decimal(balance), DAY, product.defaults())
    assert (daily * 365).quantize(Decimal("0.0001")) == Decimal(expected_year)


def test_old_accounts_keep_the_old_rules():
    values = SavingsV1().defaults()
    assert SavingsV1().daily_interest(Decimal(60000), DAY, values) * 365 == Decimal(1500)
    assert latest_product("savings").version == 2
    assert get_product("savings", 1).version == 1


def test_loan_accepts_repayments_only():
    product = PersonalLoanV1()
    assert product.before_posting(context(product, balance="500", change="-500")) is None
    over = product.before_posting(context(product, balance="500", change="-500.01"))
    draw = product.before_posting(context(product, balance="500", change="10"))
    assert (over.code, draw.code) == ("loan_overpayment", "loan_no_withdrawals")


def test_repayment_schedule_matches_the_annuity_formula():
    rows = repayment_schedule(Decimal("5000.00"), Decimal("0.12"), 12)
    assert rows[0].payment == Decimal("444.24")
    assert rows[0].interest == Decimal("50.00")
    assert rows[-1].remaining == 0
    assert sum(row.principal for row in rows) == Decimal("5000.00")


def test_a_loan_without_interest_is_split_evenly():
    rows = repayment_schedule(Decimal("100.00"), Decimal(0), 3)
    assert [row.payment for row in rows] == [Decimal("33.33"), Decimal("33.33"), Decimal("33.34")]


def test_unknown_products_are_not_found():
    for find in (lambda: get_product("savings", 99), lambda: latest_product("crypto")):
        with pytest.raises(NotFound):
            find()


def test_every_default_is_inside_its_own_limits():
    for product in all_products():
        for spec in product.parameters:
            assert spec.accepts(spec.default), f"{product.code} {spec.name}"
            assert not spec.accepts(spec.maximum + 1)
            assert not spec.accepts(Decimal("NaN"))


def test_simulation_shows_interest_fees_and_refusals():
    result = simulate(
        SavingsV2(),
        start=date(2026, 1, 1),
        days=32,
        opening_balance=Decimal("36500.00"),
        movements={
            date(2026, 1, 1): [Decimal("-100.00"), Decimal("-100.00")],
            date(2026, 1, 2): [Decimal("-99999.00")],
        },
    )
    assert result.fees == Decimal("1.00")
    assert result.days[1].events == ("rejected -99999.00: insufficient_funds",)
    assert result.interest == Decimal("92.49")  # 31 days on 36,299.00 at 3 percent
    assert result.closing_balance == Decimal("36391.49")
