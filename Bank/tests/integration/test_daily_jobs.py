from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from bank.domain.errors import Conflict, InvalidRequest, PermissionDenied
from bank.security.permissions import Role
from tests.conftest import ZONE


def at(year: int, month: int, day: int, hour: int = 10) -> datetime:
    return datetime(year, month, day, hour, tzinfo=ZONE).astimezone(UTC)


@pytest.fixture
def alice(world):
    return world.customer("alice")


class TestInterest:
    def test_a_month_of_interest_less_tax(self, world, alice):
        world.clock.moment = at(2026, 4, 1)
        account = world.account(alice, "savings", opening="36500.00")  # 3.00 a day
        world.clock.moment = at(2026, 5, 1)
        reports = world.bank.interest.run_missing_days()
        assert len(reports) == 30
        assert reports[-1].interest_paid
        # 30 days at 3.00 is 90.00. Tax at 33 percent is 29.70.
        assert world.balance(account) == Decimal("36560.30")
        paid = world.one("SELECT value_date FROM transactions WHERE kind = 'interest_payment'")
        assert paid["value_date"] == date(2026, 5, 1)
        world.assert_books_are_right()

    def test_without_a_tax_number_the_rate_is_45_percent(self, world):
        world.clock.moment = at(2026, 4, 1)
        account = world.account(world.customer("bob", rate=None), "savings", opening="36500.00")
        world.clock.moment = at(2026, 5, 1)
        world.bank.interest.run_missing_days()
        assert world.balance(account) == Decimal("36549.50")

    def test_running_again_changes_nothing(self, world, alice):
        world.clock.moment = at(2026, 4, 1)
        account = world.account(alice, "savings", opening="36500.00")
        world.clock.moment = at(2026, 5, 2)
        world.bank.interest.run_missing_days()
        before = world.balance(account)
        assert world.bank.interest.run_missing_days() == []
        assert world.balance(account) == before

    def test_the_job_continues_after_a_crash(self, world, alice, monkeypatch):
        """It stops half way through a day, then finishes without paying anyone twice."""
        world.clock.moment = at(2026, 4, 1)
        accounts = [world.account(alice, "savings", opening="36500.00") for _ in range(3)]
        world.clock.moment = at(2026, 5, 1)
        original = type(world.bank.interest)._pay
        calls = []

        def pay_then_crash(self, conn, account, day):
            calls.append(account.id)
            if len(calls) == 2:
                raise ConnectionError("the server stopped")
            original(self, conn, account, day)

        with monkeypatch.context() as patch:
            patch.setattr(type(world.bank.interest), "_pay", pay_then_crash)
            with pytest.raises(ConnectionError):
                world.bank.interest.run_missing_days()
        assert len(world.bank.interest.run_missing_days()) == 1
        assert {world.balance(account) for account in accounts} == {Decimal("36560.30")}
        world.assert_books_are_right()

    def test_loan_interest_is_added_to_the_debt(self, world, alice):
        world.clock.moment = at(2026, 4, 1)
        loan, _ = world.bank.customers.open_loan(
            world.teller,
            customer_id=alice.customer_id,
            pay_to_account_id=world.account(alice),
            amount=Decimal("1000.00"),
            name="Car",
            key="loan-key",
        )
        world.clock.moment = at(2026, 5, 1)
        world.bank.interest.run_missing_days()
        assert world.balance(loan.id) == Decimal("1009.00")  # 0.30 a day at 10.95 percent
        world.assert_books_are_right()

    def test_a_tiny_amount_waits_for_the_next_month(self, world, alice):
        world.clock.moment = at(2026, 4, 1)
        account = world.account(alice, "savings", opening="1.00")
        world.clock.moment = at(2026, 5, 1)
        world.bank.interest.run_missing_days()
        assert world.balance(account) == Decimal("1.00")
        world.clock.moment = at(2026, 8, 1)
        world.bank.interest.run_missing_days()
        assert world.balance(account) > Decimal("1.00")
        world.assert_books_are_right()

    def test_today_cannot_be_closed_early(self, world):
        with pytest.raises(Conflict, match="after it has ended"):
            world.bank.interest.run_missing_days(until=world.clock.today())

    def test_the_business_day_is_the_local_day(self, world, alice):
        """At 11:30 in Auckland it is still yesterday in UTC."""
        world.clock.moment = datetime(2026, 7, 1, 11, 30, tzinfo=ZONE).astimezone(UTC)
        assert world.clock.moment.date() == date(2026, 6, 30)
        posted = world.deposit(world.account(alice), "1.00")
        assert posted.value_date == date(2026, 7, 1)

    def test_only_one_job_runs_at_a_time(self, world):
        with world.bank.interest._only_one_runner(), pytest.raises(Conflict, match="already"):
            world.bank.interest.run_missing_days()


class TestParameterChanges:
    def request(self, world, actor, **changes):
        values = {
            "product_code": "savings",
            "product_version": 2,
            "name": "tier_1_rate",
            "value": Decimal("0.06"),
            "effective_from": date(2026, 4, 16),
            "reason": "Follow the market",
        }
        return world.bank.product_changes.request(actor, **{**values, **changes})

    def test_a_new_rate_starts_on_its_date(self, world, alice):
        world.clock.moment = at(2026, 4, 1)
        account = world.account(alice, "savings", opening="36500.00")
        change = self.request(world, world.staff[Role.OPERATIONS])
        world.bank.product_changes.decide(world.another(Role.OPERATIONS), change, approve=True)
        world.clock.moment = at(2026, 5, 1)
        world.bank.interest.run_missing_days()
        # 15 days at 3.00 and 15 days at 6.00 is 135.00, less 44.55 tax.
        assert world.balance(account) == Decimal("36590.45")

    def test_nobody_approves_their_own_request(self, world):
        operations = world.staff[Role.OPERATIONS]
        change = self.request(world, operations)
        with pytest.raises(PermissionDenied, match="Another person"):
            world.bank.product_changes.decide(operations, change, approve=True)

    def test_a_decision_is_final(self, world):
        change = self.request(world, world.staff[Role.OPERATIONS])
        other = world.another(Role.OPERATIONS)
        world.bank.product_changes.decide(other, change, approve=False)
        with pytest.raises(Conflict, match="already rejected"):
            world.bank.product_changes.decide(other, change, approve=True)

    @pytest.mark.parametrize(
        "bad",
        [
            {"value": Decimal("0.99")},
            {"name": "unknown"},
            {"effective_from": date(2026, 3, 10)},
        ],
    )
    def test_unsafe_requests_are_refused(self, world, bad):
        with pytest.raises(InvalidRequest):
            self.request(world, world.staff[Role.OPERATIONS], **bad)


class TestMonitoring:
    def alerts(self, world):
        world.bank.relay.deliver_pending()
        return world.bank.alerts.list_alerts(world.staff[Role.COMPLIANCE])

    def test_large_cash_is_reported(self, world, alice):
        account = world.account(alice)
        world.deposit(account, "9999.99")
        assert self.alerts(world) == []
        world.deposit(account, "10000.00")
        assert [alert["rule"] for alert in self.alerts(world)] == ["large_cash"]

    def test_splitting_a_large_deposit_is_noticed(self, world, alice):
        account = world.account(alice)
        for _ in range(3):
            world.deposit(account, "4000.00")
            world.next_day()
        (alert,) = self.alerts(world)
        assert alert["rule"] == "structuring"
        assert alert["details"]["total"] == "12000.00"

    def test_money_passing_through_is_noticed(self, world, alice):
        account, other = world.account(alice), world.account(world.customer("bob"))
        world.deposit(account, "6000.00")
        world.transfer(alice, account, other, "5000.00")
        assert [alert["rule"] for alert in self.alerts(world)] == ["rapid_movement"]

    def test_an_alert_is_decided_once(self, world, alice):
        world.deposit(world.account(alice), "20000.00")
        compliance = world.staff[Role.COMPLIANCE]
        (alert,) = self.alerts(world)
        decide = world.bank.alerts.decide
        decide(compliance, alert["id"], status="reported", note="Report filed")
        with pytest.raises(Conflict):
            decide(compliance, alert["id"], status="dismissed", note="Changed my mind")

    def test_a_failed_delivery_is_retried_and_handled_once(self, world, alice, monkeypatch):
        world.deposit(world.account(alice), "20000.00")
        monitor = type(world.bank.relay.consumers[0])
        with monkeypatch.context() as patch:
            patch.setattr(monitor, "handle", lambda *_: 1 / 0)
            assert world.bank.relay.deliver_pending() == 0
        row = world.one("SELECT attempts, last_error, published_at FROM outbox")
        assert (row["attempts"], row["last_error"]) == (1, "ZeroDivisionError")
        assert world.bank.relay.deliver_pending() == 1
        assert world.bank.relay.deliver_pending() == 0
        assert len(self.alerts(world)) == 1

    def test_an_event_that_arrives_twice_is_handled_once(self, world, alice, owner, monkeypatch):
        world.deposit(world.account(alice), "5.00")
        calls = []
        monitor = type(world.bank.relay.consumers[0])
        monkeypatch.setattr(monitor, "handle", lambda *_: calls.append(1))
        world.bank.relay.deliver_pending()
        owner.execute("UPDATE outbox SET published_at = NULL")  # As if the mark was lost.
        world.bank.relay.deliver_pending()
        assert calls == [1]


class TestTampering:
    """An attacker with administrator rights can change rows, but not without a trace."""

    def failed(self, world) -> list[str]:
        return [check.name for check in world.bank.reconciliation.run().checks if not check.passed]

    def test_a_changed_balance_is_found(self, world, alice, owner):
        world.account(alice, opening="10.00")
        owner.execute("UPDATE balances SET balance = 1000000")
        assert self.failed(world) == ["balances_match_postings"]

    def test_a_changed_posting_is_found(self, world, alice, owner):
        world.account(alice, opening="10.00")
        owner.execute("ALTER TABLE postings DISABLE TRIGGER postings_immutable")
        owner.execute("UPDATE postings SET amount = 999 WHERE direction = 'C'")
        assert "debits_equal_credits" in self.failed(world)

    @pytest.mark.parametrize(
        "attack",
        [
            "UPDATE audit_log SET action = 'nothing' WHERE id = 2",
            "DELETE FROM audit_log WHERE id = 2",
        ],
    )
    def test_a_changed_audit_log_is_found(self, world, owner, attack):
        assert self.failed(world) == []
        owner.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_immutable")
        owner.execute(attack)
        assert self.failed(world) == ["audit_chain"]


def test_clock_helper_moves_by_whole_days(world):
    before = world.clock.today()
    world.next_day(3)
    assert world.clock.today() - before == timedelta(days=3)
