"""Rules that must hold for every input. Hypothesis searches for a counterexample."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from hypothesis import given
from hypothesis import strategies as st

from bank.domain.account_number import is_valid_account_number, make_account_number
from bank.domain.ledger import (
    Category,
    Direction,
    Journal,
    TransactionKind,
    credit,
    debit,
    natural_change,
    total,
)
from bank.domain.money import to_accrual, to_cents
from bank.products.loan import repayment_schedule
from bank.products.registry import all_products
from bank.products.savings import SavingsV2

cents = st.integers(1, 10**9).map(lambda n: Decimal(n) / 100)
balances = st.integers(0, 10**9).map(lambda n: Decimal(n) / 100)
ids = st.uuids()
DAY = date(2026, 1, 1)


@given(st.lists(st.tuples(ids, ids, cents), min_size=1, max_size=20))
def test_a_reversal_cancels_every_entry(moves: list[tuple[UUID, UUID, Decimal]]):
    entries = tuple(e for a, b, amount in moves for e in (debit(a, amount), credit(b, amount)))
    journal = Journal(TransactionKind.TRANSFER, entries)
    mirrored = tuple(entry.reversed() for entry in journal.entries)
    for account in journal.account_ids:
        change = sum(
            natural_change(Category.LIABILITY, entry)
            for entry in entries + mirrored
            if entry.account_id == account
        )
        assert change == 0
    assert total(mirrored, Direction.DEBIT) == total(entries, Direction.CREDIT)


@given(balances, balances)
def test_more_savings_never_earn_less(first: Decimal, second: Decimal):
    product = SavingsV2()
    low, high = sorted((first, second))
    values = product.defaults()
    assert product.daily_interest(low, DAY, values) <= product.daily_interest(high, DAY, values)


@given(balances)
def test_no_product_pays_negative_interest(balance: Decimal):
    for product in all_products():
        assert product.daily_interest(balance, DAY, product.defaults()) >= 0
        assert product.daily_interest(-balance, DAY, product.defaults()) == 0


@given(st.lists(st.integers(0, 10**7).map(lambda n: Decimal(n) / 10**7), max_size=31))
def test_paying_monthly_is_within_a_cent_of_the_exact_interest(days: list[Decimal]):
    accrued = sum((to_accrual(day) for day in days), Decimal(0))
    assert abs(to_cents(accrued) - sum(days, Decimal(0))) < Decimal("0.01")


@given(
    principal=st.integers(100, 10**7).map(lambda n: Decimal(n) / 100),
    rate=st.integers(0, 3000).map(lambda n: Decimal(n) / 10_000),
    months=st.integers(1, 84),
)
def test_a_loan_schedule_always_ends_at_zero(principal: Decimal, rate: Decimal, months: int):
    rows = repayment_schedule(principal, rate, months)
    assert rows[-1].remaining == 0
    assert sum(row.principal for row in rows) == principal
    assert all(row.payment >= 0 and row.remaining >= 0 for row in rows)
    assert all(row.payment == row.interest + row.principal for row in rows)


@given(st.integers(1, 999_999_999), st.integers(0, 9), st.integers(1, 9))
def test_one_wrong_digit_is_always_found(sequence: int, position: int, shift: int):
    number = make_account_number(sequence)
    digits = list(number.removeprefix("MCB"))
    digits[position] = str((int(digits[position]) + shift) % 10)
    assert is_valid_account_number(number)
    assert not is_valid_account_number("MCB" + "".join(digits))
