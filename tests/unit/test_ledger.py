from dataclasses import FrozenInstanceError
from decimal import Decimal
from uuid import UUID

import pytest

from bank.domain.errors import UnbalancedJournal
from bank.domain.ledger import (
    Category,
    Direction,
    Journal,
    TransactionKind,
    credit,
    debit,
    natural_change,
)

ALICE, BOB = UUID(int=2), UUID(int=1)
TEN = Decimal("10.00")


def transfer(amount: Decimal = TEN, description: str = "") -> Journal:
    entries = (debit(ALICE, amount), credit(BOB, amount))
    return Journal(TransactionKind.TRANSFER, entries, description)


def test_an_unbalanced_journal_cannot_exist():
    with pytest.raises(UnbalancedJournal, match="do not equal"):
        Journal(TransactionKind.TRANSFER, (debit(ALICE, TEN), credit(BOB, Decimal("9.99"))))


def test_a_journal_needs_two_entries():
    with pytest.raises(UnbalancedJournal):
        Journal(TransactionKind.TRANSFER, (debit(ALICE, TEN),))


@pytest.mark.parametrize("amount", ["0", "-5", "NaN"])
def test_an_entry_needs_a_positive_amount(amount):
    with pytest.raises(UnbalancedJournal):
        debit(ALICE, Decimal(amount))


def test_a_journal_cannot_be_edited():
    with pytest.raises(FrozenInstanceError):
        transfer().description = "changed"


def test_accounts_are_locked_in_a_fixed_order():
    ids = [UUID(int=number * 7919 % 1000) for number in range(1, 40)]
    entries = tuple(entry for i in ids for entry in (debit(i, TEN), credit(BOB, TEN)))
    assert Journal(TransactionKind.TRANSFER, entries).account_ids == sorted({*ids, BOB})


@pytest.mark.parametrize(
    ("category", "side"),
    [
        (Category.ASSET, Direction.DEBIT),
        (Category.EXPENSE, Direction.DEBIT),
        (Category.LIABILITY, Direction.CREDIT),
        (Category.EQUITY, Direction.CREDIT),
        (Category.INCOME, Direction.CREDIT),
    ],
)
def test_each_category_grows_on_its_normal_side(category, side):
    assert category.normal_side is side


def test_a_deposit_makes_the_bank_owe_more():
    assert natural_change(Category.LIABILITY, credit(ALICE, TEN)) == TEN
    assert natural_change(Category.LIABILITY, debit(ALICE, TEN)) == -TEN


def test_the_fingerprint_ignores_how_a_number_is_written():
    assert transfer(Decimal("10.00")).fingerprint() == transfer(Decimal("10")).fingerprint()


def test_the_fingerprint_notices_every_real_difference():
    different = {transfer(), transfer(Decimal("10.01")), transfer(description="rent")}
    assert len({journal.fingerprint() for journal in different}) == 3
