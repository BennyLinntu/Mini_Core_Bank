"""Connects the sentences in the feature files to the real system."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from bank.domain.errors import PermissionDenied, PostingRejected
from bank.security.permissions import Role
from tests.conftest import ZONE

scenarios("features")


@pytest.fixture
def story() -> dict:
    """What the steps of one scenario share."""
    return {"tax": "0.33"}


def morning(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 9, tzinfo=ZONE).astimezone(UTC)


@given(
    parsers.parse("an everyday account with a balance of {opening} and an overdraft of {overdraft}")
)
def everyday_account(world, story, opening, overdraft):
    story["account"] = world.account(world.customer("alice"), opening=opening, overdraft=overdraft)


@given(parsers.parse("a savings account with a balance of {opening}"))
def savings_account(world, story, opening):
    story["account"] = world.account(world.customer("alice"), "savings", opening=opening)


@given(parsers.parse("a savings account opened on 2026-04-01 with {opening}"))
def april_account(world, story, opening):
    world.clock.moment = morning(2026, 4, 1)
    story["opening"] = opening


@given(parsers.parse("the customer pays tax at {percent} percent"))
def tax_rate(world, story, percent):
    customer = world.customer("alice", rate=str(Decimal(percent) / 100))
    story["account"] = world.account(customer, "savings", opening=story["opening"])


@when(parsers.parse("the customer withdraws {amount} but the reply is lost"))
def withdraw_without_reply(world, story, amount):
    story["amount"] = amount
    world.withdraw(story["account"], amount, key="only-key")


@when("the app sends the same request again")
def retry(world, story):
    world.withdraw(story["account"], story["amount"], key="only-key")
    story["result"] = "accepted"


@when(parsers.re(r"the customer withdraws (?P<amount>[\d.]+)$"))
def withdraw(world, story, amount):
    try:
        world.withdraw(story["account"], amount)
        story["result"] = "accepted"
    except PostingRejected:
        story["result"] = "refused"


@when("April has ended")
def april_ends(world):
    world.clock.moment = morning(2026, 5, 1)
    world.bank.interest.run_missing_days()


@then(parsers.parse("the withdrawal is {result}"))
def check_result(story, result):
    assert story["result"] == result


@then(parsers.parse("the balance is {amount}"))
def check_balance(world, story, amount):
    assert world.balance(story["account"]) == Decimal(amount)
    world.assert_books_are_right()


@then(parsers.parse("the interest before tax is {amount}"))
def check_gross(world, story, amount):
    row = world.one(
        "SELECT p.amount FROM postings p JOIN transactions t ON t.id = p.transaction_id "
        "WHERE t.kind = 'interest_payment' AND p.account_id = %s AND p.direction = 'C'",
        story["account"],
    )
    assert row["amount"] == Decimal(amount)


@given("a member of operations asks for a new savings rate")
def ask(world, story):
    story["change"] = world.bank.product_changes.request(
        world.staff[Role.OPERATIONS],
        product_code="savings",
        product_version=2,
        name="tier_1_rate",
        value=Decimal("0.04"),
        effective_from=date(2026, 4, 1),
        reason="Follow the market",
    )


@when("the same person tries to approve it")
def approve_own(world, story):
    try:
        world.bank.product_changes.decide(
            world.staff[Role.OPERATIONS], story["change"], approve=True
        )
        story["result"] = "approved"
    except PermissionDenied:
        story["result"] = "refused"


@then("the approval is refused")
def refused(story):
    assert story["result"] == "refused"


@when("a colleague approves it")
def approve(world, story):
    world.bank.product_changes.decide(world.another(Role.OPERATIONS), story["change"], approve=True)


@then("the change is approved")
def approved(world, story):
    row = world.one("SELECT status FROM parameter_changes WHERE id = %s", story["change"])
    assert row["status"] == "approved"
