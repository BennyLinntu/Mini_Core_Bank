# Database

PostgreSQL does more than store rows here. It enforces the accounting rules, so they hold even when
the application is wrong. The schema is plain SQL in [`db/migrations`](../db/migrations).

## Tables

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/tables-dark.svg">
  <img src="diagrams/tables-light.svg" alt="The main tables. Accounts and transactions both have many postings.">
</picture>

Three more tables stand alone: `audit_log`, `business_days` (which days the daily job has finished)
and `schema_migrations`.

## Rules that the database enforces

| Rule | How |
| --- | --- |
| Debits equal credits | Deferred constraint trigger, checked at commit |
| No posting is added to an old transaction | `posting_count` is fixed at creation and compared at commit |
| History does not change | Triggers refuse `UPDATE`, `DELETE` and `TRUNCATE` |
| No account goes below its limit | `CHECK (balance >= floor)` |
| A key is used once | `UNIQUE (idempotency_key)` |
| A transaction is reversed once | `UNIQUE (reverses_id)` |
| Customers have whole cents | Trigger compares the amount with the scale of the account |
| Interest is accrued once a day | Primary key of account and date |
| Two different people change a parameter | `CHECK (decided_by <> requested_by)` |

A **deferred** trigger is needed for the first rule. The postings are inserted one after another, so
the transaction is unbalanced for a moment. The trigger waits until commit and then checks the
result.

## Who may do what

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/database-roles-dark.svg">
  <img src="diagrams/database-roles-light.svg" alt="Migrations use the owner login. The application and analysts use logins with fewer rights.">
</picture>

The API can update `accounts.status`, but not `accounts.overdraft_limit`. It can update
`balances.balance`, but not `balances.floor`. An attacker who controls the API process still cannot
rewrite the ledger.

### Row-level security

When a customer reads their accounts, the API sets a variable for that database transaction:

```sql
SELECT set_config('app.customer_id', '…', true);
SELECT * FROM accounts;  -- returns only this customer's rows
```

The second query has no `WHERE` clause. The policy on the table adds it. This protects customers
when a developer forgets a filter.

The posting engine does not set the variable, because a transfer must reach the receiver's account.
It checks ownership of the sending account in code.

## Queries and indexes

| Query | Index |
| --- | --- |
| One page of a statement | `postings (account_id, id DESC)` |
| All postings of a transaction | `postings (transaction_id)` |
| Unpaid interest of an account | `interest_accruals (account_id) WHERE paid_by IS NULL` |
| Next event to deliver | `outbox (id) WHERE published_at IS NULL` |
| Open alerts | `aml_alerts (created_at) WHERE status = 'open'` |

The last three are partial indexes. They hold only the rows that still need work, so they stay
small while the tables grow.

Statements use keyset pages: `id < last seen id`. Page 500 is as fast as page 1, and a new posting
does not move lines from one page to the next.

### Limits on waiting

Each connection has `lock_timeout` 5 s, `statement_timeout` 10 s and
`idle_in_transaction_session_timeout` 30 s. A blocked request gets a 503 answer and can be sent again
with the same key.

## Migrations

`bank migrate` runs each file once, in order, and stores its checksum. It stops if an applied file
was edited. An advisory lock lets only one migration run at a time.

To change a table that is in use, split the work so that old and new code can run together:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/expand-contract-dark.svg">
  <img src="diagrams/expand-contract-light.svg" alt="Change a column in five steps, so that old and new code both work at every moment.">
</picture>

Every step can be undone until the last one.
