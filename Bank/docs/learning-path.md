# Learning path

Read the code in this order. Each step has something to run and something to change.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/learning-path-dark.svg">
  <img src="diagrams/learning-path-light.svg" alt="Six steps: ledger, products, database, concurrency, security and delivery.">
</picture>

## 1. Ledger

- Read [Ledger](ledger.md), then [`domain/ledger.py`](../src/bank/domain/ledger.py) and its
  [tests](../tests/unit/test_ledger.py).
- Run `make test-fast`.
- **Try:** write the journal for a customer who pays 40.00 from savings into their loan. Which side is
  each entry on?

<details><summary>Answer</summary>

Debit the savings account, because the bank owes less. Credit the loan, because the customer owes
less. Both balances go down by 40.00.

</details>

## 2. Products

- Read [Products](products.md) and [`savings.py`](../src/bank/products/savings.py).
- Run `uv run bank simulate savings --version 1`, then the same with `--version 2`.
- **Build:** a term deposit with an end date. Withdrawals are refused before that date. Write the
  Gherkin scenario first. You need a place to store the date for each account.

## 3. Database

- Read [Database](database.md) and [`0003_ledger.sql`](../db/migrations/0003_ledger.sql).
- Run `make up demo`, connect with `psql` as `bank_api`, and try to update a posting.
- **Build:** a migration that adds a `reference` to transactions. Can old and new code run at the same
  time?

## 4. Concurrency

- Read [`posting.py`](../src/bank/services/posting.py) and `TestConcurrency` in
  [`test_payments.py`](../tests/integration/test_payments.py).
- **Break it:** remove `FOR UPDATE` in [`accounts.py`](../src/bank/storage/accounts.py). Which test
  fails, and what stops the account from going below zero?

<details><summary>Answer</summary>

`test_parallel_withdrawals_cannot_overdraw` fails, and usually one more. Two withdrawals read the same balance, and both
write their own result, so one of them is lost. The stored balance no longer matches the postings.
The `floor` constraint cannot see this, because the wrong balance is still above zero. The
reconciliation does.

</details>

## 5. Security

- Read [Security](security.md) and [`test_api_security.py`](../tests/api/test_api_security.py).
- **Try:** add a route without a permission check. Which test notices?
- **Build:** a second factor for staff, with one-time codes.

## 6. Delivery and operations

- Read [Delivery](delivery.md) and [Operations](operations.md).
- **Practise:** stop the database while you send transfers. What does the customer see? What do the
  metrics show? Start it again, retry with the same key and reconcile.
- **Build:** Prometheus alert rules for the table in the operations page.
