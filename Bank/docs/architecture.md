# Architecture

The system is one Python application and one PostgreSQL database. A bank with several teams might
split it. For one team, a single application is easier to understand, test and keep correct,
because one database transaction can cover a whole business action.

## Parts that run

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/deployment-dark.svg">
  <img src="diagrams/deployment-light.svg" alt="One container image runs the API, the event worker and the daily jobs. All three use PostgreSQL.">
</picture>

The API, the worker and the jobs use a login that can add ledger rows but cannot change them. Only
migrations use the owner login.

## Layers in the code

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/code-layers-dark.svg">
  <img src="diagrams/code-layers-light.svg" alt="The api and cli layers use the services. Services use products and storage. Every layer may use the domain, and the domain uses none of them.">
</picture>

An arrow means "may import". `domain` and `products` know nothing about SQL or HTTP, so their tests
need no setup and run in milliseconds. `tests/unit/test_architecture.py` fails when someone breaks
this rule.

| Folder | Holds | Start reading at |
| --- | --- | --- |
| `src/bank/domain` | Money, journals, account numbers, clock, errors | [`ledger.py`](../src/bank/domain/ledger.py) |
| `src/bank/products` | One class for each product version | [`savings.py`](../src/bank/products/savings.py) |
| `src/bank/services` | What the bank can do | [`posting.py`](../src/bank/services/posting.py) |
| `src/bank/storage` | SQL queries and transactions | [`accounts.py`](../src/bank/storage/accounts.py) |
| `src/bank/security` | Passwords, tokens, permissions, encryption | [`permissions.py`](../src/bank/security/permissions.py) |
| `src/bank/api` | HTTP only, no business rules | [`payments.py`](../src/bank/api/routes/payments.py) |
| `src/bank/web` | The console, without a build step | [`app.js`](../src/bank/web/static/app.js) |
| `db/migrations` | The database, as SQL files | [`0003_ledger.sql`](../db/migrations/0003_ledger.sql) |

## Events

Other systems need to know when money moves. Sending a message after the commit can lose it, and
sending it before can announce something that never happened. The outbox avoids both problems: the
event is a row in the same database transaction as the money.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/outbox-dark.svg">
  <img src="diagrams/outbox-light.svg" alt="The posting and its event are stored in one database transaction. The worker reads the event later.">
</picture>

An event may arrive twice, for example after a crash. The table `handled_events` makes the second
delivery do nothing. After five failures an event stays in the outbox for a person to look at; see
[Operations](operations.md#events-are-not-delivered).

## Time

Nothing in the core reads the clock directly. A `Clock` is passed in, so a test can move from
31 March to 1 April in one line. The business date is the date in Auckland, not in UTC: at 11:30 in
the morning in New Zealand it can still be yesterday in UTC.

## If it had to grow

| Problem | First step |
| --- | --- |
| More API traffic | Run more API containers. Move the rate limit to the gateway |
| More read traffic | Send statements and reports to a read replica |
| The daily job takes too long | Split accounts into groups and run several workers. Each account is already its own transaction |
| `postings` becomes very large | Partition the table by month |
| Many consumers | Let the worker publish to a broker such as Kafka. The outbox stays |
