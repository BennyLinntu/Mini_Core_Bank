# Testing

A bank must be able to change its software without fear. Tests make that possible. This project has
241 tests, and every one can run on a laptop.

```bash
make test-fast   # unit and property tests, a few seconds, no database
make test        # everything, about two minutes
```

## Kinds of tests

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/test-pyramid-dark.svg">
  <img src="diagrams/test-pyramid-light.svg" alt="Five kinds of tests, from fast unit tests at the bottom to API and security tests at the top.">
</picture>

| Folder | Question it answers |
| --- | --- |
| [`tests/unit`](../tests/unit) | Is this rule right? Are the layers still apart? |
| [`tests/property`](../tests/property) | Is there any input that breaks it? |
| [`tests/bdd`](../tests/bdd) | Is it what the business asked for? |
| [`tests/integration`](../tests/integration) | Does it hold with a real database, many users and a crash? |
| [`tests/api`](../tests/api) | Can someone get in, or see too much? |

## TDD: test first

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/red-green-dark.svg">
  <img src="diagrams/red-green-light.svg" alt="Write a failing test, make it pass, tidy up, and start again.">
</picture>

An easy mistake in a posting engine is to check the balance first and look for a repeated key
second. This test finds it:

```python
def test_a_retry_succeeds_even_when_the_money_is_gone(self, world, alice):
    account = world.account(alice, opening="100.00")
    world.withdraw(account, "80.00", key="same-key")
    assert world.withdraw(account, "80.00", key="same-key").replayed
    assert world.balance(account) == Decimal("20.00")
```

Always watch the test fail first. A test that never failed may test nothing.

## BDD: agree on examples first

Business rules are written as examples in [Gherkin](../tests/bdd/features). People who do not
program can check them:

```gherkin
Scenario Outline: Interest for April
  Given a savings account opened on 2026-04-01 with <balance>
  And the customer pays tax at <tax> percent
  When April has ended
  Then the interest before tax is <gross>
  And the balance is <closing>

  Examples:
    | balance  | tax  | gross  | closing  |
    | 36500.00 | 33   | 90.00  | 36560.30 |
```

Describe behaviour, not buttons. "The customer withdraws 40.00" stays true when the screen changes.

BDD is the outer loop and TDD the inner one: a scenario says what is needed, and small tests lead to
code that makes the scenario pass.

## Property-based tests

An example checks one input. A property is a rule for all of them, and
[Hypothesis](https://hypothesis.readthedocs.io) searches for a case that breaks it:

```python
@given(principal=..., rate=..., months=st.integers(1, 84))
def test_a_loan_schedule_always_ends_at_zero(principal, rate, months):
    rows = repayment_schedule(principal, rate, months)
    assert rows[-1].remaining == 0
    assert sum(row.principal for row in rows) == principal
```

The strongest one, `test_random_activity_keeps_the_books_right`, makes random deposits, withdrawals
and transfers in the real system, compares the balances with a simple dictionary and then runs the
reconciliation.

## A real database

SQLite or a mock would hide the behaviour that matters most: row locks, deferred triggers and access
rights. So the tests use PostgreSQL, and connect with the same limited login as the API. Each test
gets its own database, copied from a template, because history in this system cannot be deleted.

Some tests worth reading:

| Test | What it does |
| --- | --- |
| `test_parallel_withdrawals_cannot_overdraw` | Ten withdrawals of 30.00 at once from 100.00. Exactly three succeed |
| `test_opposite_transfers_do_not_deadlock` | Sixty transfers in both directions at once |
| `test_the_job_continues_after_a_crash` | Stops the interest job in the middle, then runs it again |
| `test_every_role_on_every_route` | Tries every role on every route and compares the result with a table |

## Do the tests notice a bug?

Coverage shows which lines ran, not whether a test would notice a mistake. Break the code on purpose
and see if a test fails. Good places to try:

1. Remove `FOR UPDATE` in `lock_balances`.
2. Remove the second `_replay` in `PostingEngine.post`.
3. Return `None` from `_scope` in `api/routes/accounts.py`.
4. Change `ROUND_HALF_UP` to `ROUND_DOWN`.

Each of these makes at least one test fail.

## Write a new test

The `world` fixture gives short helpers for people, accounts and time:

```python
def test_a_new_rule(world):
    alice = world.customer("alice")
    account = world.account(alice, "savings", opening="100.00")
    world.next_day(30)
    world.withdraw(account, "10.00")
    assert world.balance(account) == Decimal("90.00")
    world.assert_books_are_right()
```
