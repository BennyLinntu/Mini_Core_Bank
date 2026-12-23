from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from bank.domain.errors import (
    Conflict,
    IdempotencyConflict,
    InvalidRequest,
    NotFound,
    PermissionDenied,
    PostingRejected,
)
from bank.security.permissions import Role
from tests.conftest import ZONE


@pytest.fixture
def alice(world):
    return world.customer("alice")


@pytest.fixture
def bob(world):
    return world.customer("bob")


class TestTransfers:
    def test_money_moves_and_the_books_balance(self, world, alice, bob):
        source, target = world.account(alice, opening="100.00"), world.account(bob)
        world.transfer(alice, source, target, "30.00")
        assert (world.balance(source), world.balance(target)) == (Decimal("70"), Decimal("30"))
        world.assert_books_are_right()

    def test_a_refused_transfer_changes_nothing(self, world, alice, bob):
        source, target = world.account(alice, opening="10.00"), world.account(bob)
        with pytest.raises(PostingRejected) as refused:
            world.transfer(alice, source, target, "10.01")
        assert refused.value.code == "insufficient_funds"
        assert world.balance(source) == Decimal("10.00")
        assert world.one("SELECT count(*) AS n FROM transactions")["n"] == 1

    def test_an_overdraft_can_be_used_to_its_limit(self, world, alice, bob):
        source, target = world.account(alice, overdraft="50.00"), world.account(bob)
        world.transfer(alice, source, target, "50.00")
        assert world.balance(source) == Decimal("-50.00")
        with pytest.raises(PostingRejected):
            world.transfer(alice, source, target, "0.01")

    def test_nobody_can_spend_from_someone_elses_account(self, world, alice, bob):
        target, victim = world.account(alice), world.account(bob, opening="100.00")
        with pytest.raises(NotFound):
            world.transfer(alice, victim, target, "1.00")

    def test_a_mistyped_number_is_caught_before_the_database(self, world, alice):
        source = world.account(alice, opening="5.00")
        with pytest.raises(InvalidRequest, match="typing mistake"):
            world.bank.payments.transfer(
                alice,
                source_id=source,
                target_number="MCB0000000001",
                amount=Decimal(1),
                description="",
                key="wrong-number",
            )

    def test_the_same_account_twice_is_refused(self, world, alice):
        source = world.account(alice, opening="5.00")
        with pytest.raises(InvalidRequest, match="different"):
            world.transfer(alice, source, source, "1.00")


class TestIdempotency:
    def test_a_retry_returns_the_first_result(self, world, alice):
        account = world.account(alice)
        first = world.deposit(account, "10.00", key="same-key")
        second = world.deposit(account, "10.00", key="same-key")
        assert (second.id, second.replayed) == (first.id, True)
        assert world.balance(account) == Decimal("10.00")

    def test_a_retry_succeeds_even_when_the_money_is_gone(self, world, alice):
        """Checking the balance before the key would refuse this retry."""
        account = world.account(alice, opening="100.00")
        world.withdraw(account, "80.00", key="same-key")
        assert world.withdraw(account, "80.00", key="same-key").replayed
        assert world.balance(account) == Decimal("20.00")

    def test_a_key_cannot_be_used_for_a_different_request(self, world, alice):
        account = world.account(alice)
        world.deposit(account, "10.00", key="same-key")
        with pytest.raises(IdempotencyConflict):
            world.deposit(account, "11.00", key="same-key")

    def test_two_people_may_choose_the_same_key(self, world, alice, bob):
        a, b = world.account(alice, opening="9.00"), world.account(bob, opening="9.00")
        world.transfer(alice, a, b, "1.00", key="same-key")
        assert not world.transfer(bob, b, a, "1.00", key="same-key").replayed


class TestConcurrency:
    def test_parallel_withdrawals_cannot_overdraw(self, world, alice):
        account = world.account(alice, opening="100.00")

        def attempt(_):
            try:
                world.withdraw(account, "30.00")
            except PostingRejected:
                return False
            return True

        with ThreadPoolExecutor(10) as pool:
            results = list(pool.map(attempt, range(10)))
        assert sum(results) == 3
        assert world.balance(account) == Decimal("10.00")
        world.assert_books_are_right()

    def test_parallel_retries_post_once(self, world, alice):
        account = world.account(alice)
        with ThreadPoolExecutor(10) as pool:
            jobs = [pool.submit(world.deposit, account, "5.00", "same-key") for _ in range(10)]
            results = [job.result() for job in jobs]
        assert len({result.id for result in results}) == 1
        assert sum(not result.replayed for result in results) == 1
        assert world.balance(account) == Decimal("5.00")

    def test_parallel_retries_succeed_when_the_first_one_uses_all_the_money(self, world, alice):
        account = world.account(alice, opening="50.00")
        with ThreadPoolExecutor(10) as pool:
            jobs = [pool.submit(world.withdraw, account, "50.00", "same-key") for _ in range(10)]
            results = [job.result() for job in jobs]
        assert sum(not result.replayed for result in results) == 1
        assert world.balance(account) == 0

    def test_the_same_key_on_two_accounts_at_once_posts_once(self, world, alice):
        """The accounts have different locks, so only the unique key can stop the second."""
        accounts = [world.account(alice) for _ in range(2)]

        def attempt(account):
            try:
                return world.deposit(account, "5.00", key="same-key").replayed
            except IdempotencyConflict:
                return "conflict"

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(attempt, accounts * 4))
        assert results.count(False) == 1
        assert sorted(world.balance(account) for account in accounts) == [0, Decimal("5.00")]

    def test_opposite_transfers_do_not_deadlock(self, world, alice, bob):
        a, b = world.account(alice, opening="500.00"), world.account(bob, opening="500.00")
        with ThreadPoolExecutor(10) as pool:
            jobs = [
                pool.submit(world.transfer, *((alice, a, b) if i % 2 else (bob, b, a)), "1.00")
                for i in range(60)
            ]
            for job in jobs:
                job.result()
        assert world.balance(a) == world.balance(b) == Decimal("500.00")
        world.assert_books_are_right()


class TestSavings:
    def test_the_second_withdrawal_has_a_fee_in_the_same_transaction(self, world, alice):
        account = world.account(alice, "savings", opening="100.00")
        world.withdraw(account, "10.00")
        posted = world.withdraw(account, "10.00")
        assert world.balance(account) == Decimal("79.00")
        lines = world.many("SELECT amount FROM postings WHERE transaction_id = %s", posted.id)
        assert len(lines) == 4

    def test_free_withdrawals_start_again_next_month(self, world, alice):
        account = world.account(alice, "savings", opening="100.00")
        world.withdraw(account, "10.00")
        world.clock.moment = datetime(2026, 4, 1, 9, tzinfo=ZONE).astimezone(UTC)
        world.withdraw(account, "10.00")
        assert world.balance(account) == Decimal("80.00")


class TestReversals:
    def test_a_reversal_restores_the_balance_and_keeps_history(self, world, alice):
        account = world.account(alice, "savings", opening="100.00")
        world.withdraw(account, "10.00")
        mistake = world.withdraw(account, "10.00")  # 10.00 and a 1.00 fee
        world.bank.payments.reverse(
            world.staff[Role.OPERATIONS], transaction_id=mistake.id, reason="Wrong", key="rev-1"
        )
        assert world.balance(account) == Decimal("90.00")
        assert world.one("SELECT count(*) AS n FROM transactions")["n"] == 4
        world.assert_books_are_right()

    def test_a_transaction_is_reversed_once(self, world, alice):
        operations = world.staff[Role.OPERATIONS]
        deposit = world.deposit(world.account(alice), "10.00")
        reverse = world.bank.payments.reverse
        first = reverse(operations, transaction_id=deposit.id, reason="Wrong", key="rev-1")
        again = reverse(operations, transaction_id=deposit.id, reason="Wrong", key="rev-1")
        assert (again.id, again.replayed) == (first.id, True)
        with pytest.raises(Conflict, match="already reversed"):
            reverse(operations, transaction_id=deposit.id, reason="Wrong", key="rev-2")
        with pytest.raises(Conflict, match="cannot be reversed"):
            reverse(operations, transaction_id=first.id, reason="Wrong", key="rev-3")

    def test_money_that_was_spent_cannot_be_taken_back(self, world, alice):
        account = world.account(alice)
        deposit = world.deposit(account, "10.00")
        world.withdraw(account, "10.00")
        with pytest.raises(PostingRejected):
            world.bank.payments.reverse(
                world.staff[Role.OPERATIONS], transaction_id=deposit.id, reason="Wrong", key="r-1"
            )

    def test_a_teller_cannot_reverse(self, world, alice):
        deposit = world.deposit(world.account(alice), "10.00")
        with pytest.raises(PermissionDenied):
            world.bank.payments.reverse(
                world.teller, transaction_id=deposit.id, reason="Wrong", key="rev-1"
            )


class TestAccountStatus:
    def test_a_frozen_account_stops_customer_payments_both_ways(self, world, alice, bob):
        compliance = world.staff[Role.COMPLIANCE]
        a, b = world.account(alice, opening="50.00"), world.account(bob, opening="50.00")
        world.bank.customers.freeze(compliance, a, "Under review")
        for actor, source, target in ((alice, a, b), (bob, b, a)):
            with pytest.raises(PostingRejected) as refused:
                world.transfer(actor, source, target, "1.00")
            assert refused.value.code == "account_frozen"
        world.bank.customers.unfreeze(compliance, a, "Review finished")
        world.transfer(alice, a, b, "1.00")

    def test_only_an_empty_account_can_close(self, world, alice):
        account = world.account(alice, opening="5.00")
        with pytest.raises(Conflict, match="balance"):
            world.bank.customers.close(world.teller, account)
        world.withdraw(account, "5.00")
        world.bank.customers.close(world.teller, account)
        with pytest.raises(PostingRejected) as refused:
            world.deposit(account, "1.00")
        assert refused.value.code == "account_closed"


class TestLoans:
    def open(self, world, customer, pay_to, amount="1000.00", key="loan-key"):
        return world.bank.customers.open_loan(
            world.teller,
            customer_id=customer.customer_id,
            pay_to_account_id=pay_to,
            amount=Decimal(amount),
            name="Car",
            key=key,
        )

    def test_a_loan_pays_out_and_can_be_repaid(self, world, alice):
        daily = world.account(alice)
        loan, _ = self.open(world, alice, daily)
        assert (world.balance(daily), world.balance(loan.id)) == (1000, 1000)
        world.transfer(alice, daily, loan.id, "400.00")
        assert (world.balance(daily), world.balance(loan.id)) == (600, 600)
        with pytest.raises(PostingRejected) as refused:
            world.transfer(alice, daily, loan.id, "600.01")
        assert refused.value.code in ("loan_overpayment", "insufficient_funds")
        world.assert_books_are_right()

    def test_a_retry_does_not_open_a_second_loan(self, world, alice):
        daily = world.account(alice)
        first, _ = self.open(world, alice, daily)
        second, posted = self.open(world, alice, daily)
        assert (second.id, posted.replayed) == (first.id, True)
        assert world.balance(daily) == 1000
        with pytest.raises(IdempotencyConflict):
            self.open(world, alice, daily, amount="2000.00")

    def test_a_loan_cannot_be_paid_to_someone_else(self, world, alice, bob):
        with pytest.raises(InvalidRequest):
            self.open(world, alice, world.account(bob))


def test_registering_twice_is_a_conflict(world, alice):
    with pytest.raises(Conflict, match="already in use"):
        world.customer("alice")


def test_unknown_customer(world):
    with pytest.raises(NotFound):
        world.bank.customers.open_account(
            world.teller,
            customer_id=uuid4(),
            product_code="everyday",
            product_version=None,
            name="x",
        )


@settings(
    max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["deposit", "withdraw", "transfer"]),
            st.integers(0, 2),
            st.integers(0, 2),
            st.integers(1, 20_000),
        ),
        min_size=5,
        max_size=25,
    )
)
def test_random_activity_keeps_the_books_right(world, steps):
    """Compares the real system with a dictionary of balances."""
    round_id = uuid4().hex[:12]
    owner = world.customer(f"c{round_id}")
    accounts = [world.account(owner) for _ in range(3)]
    expected = dict.fromkeys(accounts, Decimal(0))
    for action, i, j, cents in steps:
        amount, source, target = Decimal(cents) / 100, accounts[i], accounts[j]
        try:
            if action == "deposit":
                world.deposit(source, str(amount))
                expected[source] += amount
            elif action == "withdraw":
                world.withdraw(source, str(amount))
                expected[source] -= amount
            elif i != j:
                world.transfer(owner, source, target, str(amount))
                expected[source] -= amount
                expected[target] += amount
        except PostingRejected:
            assert expected[source] < amount
    assert {account: world.balance(account) for account in accounts} == expected
    world.assert_books_are_right()
