<div align="center">

<img src="assets/icons/landmark.svg" width="72" alt="">

# Mini Core Bank

**A small core banking system you can read in a weekend.**<br>
Double-entry ledger, products as code, PostgreSQL, security and tests, in typed Python.

[![CI](https://github.com/BennyLinntu/Bank/actions/workflows/ci.yml/badge.svg)](https://github.com/BennyLinntu/Bank/actions/workflows/ci.yml)
[![Security](https://github.com/BennyLinntu/Bank/actions/workflows/security.yml/badge.svg)](https://github.com/BennyLinntu/Bank/actions/workflows/security.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/postgresql-16-4169E1?logo=postgresql&logoColor=white)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-0b8a77)](LICENSE)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Documentation](#documentation) · [Learning path](docs/learning-path.md)

</div>

This project shows how the system at the centre of a bank works. It opens accounts, moves money,
charges fees, pays interest after tax, lends money, watches for money laundering and proves every
day that its books are right.

> [!WARNING]
> It is a learning project. It has no banking licence, no external review and no real money.

![The console shows a customer's accounts, a statement and a transfer form](assets/screenshots/customer.png)

## What is inside

| | Area | What you can study |
| :---: | --- | --- |
| <img src="assets/icons/scale.svg" width="24" alt=""> | **[Ledger](docs/ledger.md)** | Double-entry postings, idempotent retries, row locks, reversals |
| <img src="assets/icons/blocks.svg" width="24" alt=""> | **[Products as code](docs/products.md)** | Savings, everyday account and loan as small versioned Python classes |
| <img src="assets/icons/database.svg" width="24" alt=""> | **[Database](docs/database.md)** | Constraints and triggers that refuse a wrong ledger, row-level security, least privilege |
| <img src="assets/icons/shield-check.svg" width="24" alt=""> | **[Security](docs/security.md)** | Threat model, Argon2id, short tokens, roles, two-person approval, encrypted fields, audit chain |
| <img src="assets/icons/calendar-clock.svg" width="24" alt=""> | **[Daily jobs](docs/products.md#interest-from-day-to-month)** | Interest accrual that can stop at any moment and continue safely |
| <img src="assets/icons/triangle-alert.svg" width="24" alt=""> | **[Compliance](docs/compliance.md)** | AML monitoring, withholding tax and the New Zealand rules behind them |
| <img src="assets/icons/flask-conical.svg" width="24" alt=""> | **[Testing](docs/testing.md)** | TDD, BDD, property-based, concurrency and security tests on a real database |
| <img src="assets/icons/rocket.svg" width="24" alt=""> | **[Delivery](docs/delivery.md)** | Git workflow, CI/CD, containers and safe releases |
| <img src="assets/icons/bell-ring.svg" width="24" alt=""> | **[Operations](docs/operations.md)** | Metrics, alerts, on-call runbooks, backup and restore |

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/BennyLinntu/Bank.git
cd Bank
make setup    # install packages and write .env with new random secrets
make up       # start PostgreSQL, the API and the event worker
make demo     # load 90 days of sample activity
```

<details>
<summary>On Windows, without <code>make</code></summary>

Start Docker Desktop, then run these commands in PowerShell, in the project folder:

```powershell
uv sync
uv run bank init-env
docker compose up --build --detach --wait
docker compose run --rm api seed-demo
```

The [Makefile](Makefile) shows the command behind every other `make` target. The `curl` examples
need Git Bash.

</details>

Open <http://localhost:8000> and sign in as one of these users. The password for all of them is
`BANK_DEMO_PASSWORD` in your `.env` file.

| Username | Role | Try this |
| --- | --- | --- |
| `alice`, `bob` | Customer | Read a statement, send a transfer |
| `tina.teller` | Teller | See every account |
| `omar.operations`, `olivia.operations` | Operations | Approve the waiting rate change (Omar asked for it, so Olivia must approve) |
| `carl.compliance` | Compliance | Decide on the open AML alert |
| `ada.auditor` | Auditor | Check the trial balance and the audit log |

The API explorer is at <http://localhost:8000/docs>. No Docker? See
[running without containers](docs/delivery.md#run-without-containers).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture-dark.svg">
  <img src="docs/diagrams/architecture-light.svg" alt="Requests pass the API and the services before they reach PostgreSQL. An event worker reads the outbox.">
</picture>

### One transfer, step by step

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/transfer-dark.svg">
  <img src="docs/diagrams/transfer-light.svg" alt="A transfer passes the API, the posting engine and the product rules. PostgreSQL stores it in one transaction.">
</picture>

### A product is a small Python class

The rules of a product are apart from the ledger. This is the savings account that charges for the
second withdrawal in a month ([full file](src/bank/products/savings.py)):

```python
class _Savings(Product):
    code = "savings"
    category = Category.LIABILITY  # the bank owes this money to the customer

    def before_posting(self, context: PostingContext) -> Rejection | None:
        charges = sum((fee.amount for fee in self.fees(context)), ZERO)
        if context.change < ZERO and context.balance + context.change - charges < ZERO:
            return insufficient_funds()
        return None

    def fees(self, context: PostingContext) -> tuple[Fee, ...]:
        if context.change >= ZERO or not context.kind.customer_initiated:
            return ()
        fee = context.parameters["withdrawal_fee"]
        free = context.parameters["free_withdrawals_per_month"]
        if context.withdrawals_this_month < free or fee == ZERO:
            return ()
        return (Fee("withdrawal_fee", fee),)
```

Try a product without a database:

```console
$ uv run bank simulate savings --balance 60000.00 --days 65
2026-02-01  balance       60144.38  interest 144.38
2026-03-01  balance       60275.01  interest 130.63
Savings account v2: interest 275.01 over 65 days
```

### Six layers can stop a bad movement

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/layers-dark.svg">
  <img src="docs/diagrams/layers-light.svg" alt="Six checks: identity, permission, input, product rules, balanced books and later review.">
</picture>

The green steps are the heart of the bank. The database repeats the most important check, so a bug
in Python still cannot store an unbalanced transaction:

```sql
IF lines IS DISTINCT FROM expected OR mismatch <> 0 THEN
    RAISE EXCEPTION 'transaction % is not balanced: % of % postings, difference %',
        target, lines, expected, mismatch
        USING ERRCODE = 'check_violation';
END IF;
```

## Use the API

```bash
API=http://localhost:8000/v1
PASSWORD=$(grep '^BANK_DEMO_PASSWORD=' .env | cut -d= -f2)
TOKEN=$(curl -s $API/auth/token -d username=alice --data-urlencode "password=$PASSWORD" | jq -r .access_token)
FROM=$(curl -s $API/accounts -H "Authorization: Bearer $TOKEN" | jq -r '.[0].id')

curl -s $API/transfers \
  -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: my-first-transfer" \
  -H "Content-Type: application/json" \
  -d "{\"source_account_id\": \"$FROM\", \"target_account_number\": \"MCB1000000032\", \"amount\": \"12.50\"}"
```

Run the last command twice. The second answer has `"replayed": true`, and the money moves once.
More examples are in [docs/api.md](docs/api.md).

## Documentation

| | Read | To learn |
| :---: | --- | --- |
| <img src="assets/icons/graduation-cap.svg" width="20" alt=""> | [Learning path](docs/learning-path.md) | An order to study the code, with exercises |
| <img src="assets/icons/layers.svg" width="20" alt=""> | [Architecture](docs/architecture.md) | Layers, folders and how the parts connect |
| <img src="assets/icons/scale.svg" width="20" alt=""> | [Ledger](docs/ledger.md) | Debits, credits, retries, locks and reversals |
| <img src="assets/icons/blocks.svg" width="20" alt=""> | [Products](docs/products.md) | Hooks, versions, parameters and interest |
| <img src="assets/icons/database.svg" width="20" alt=""> | [Database](docs/database.md) | Tables, constraints, roles and migrations |
| <img src="assets/icons/braces.svg" width="20" alt=""> | [API](docs/api.md) | Endpoints, errors and examples |
| <img src="assets/icons/shield-check.svg" width="20" alt=""> | [Security](docs/security.md) | Threats, controls and what is missing |
| <img src="assets/icons/flask-conical.svg" width="20" alt=""> | [Testing](docs/testing.md) | Kinds of tests and how to write one |
| <img src="assets/icons/git-branch.svg" width="20" alt=""> | [Delivery](docs/delivery.md) | Git, CI/CD, containers and releases |
| <img src="assets/icons/activity.svg" width="20" alt=""> | [Operations](docs/operations.md) | Monitoring, on-call, incidents and backup |
| <img src="assets/icons/clipboard-check.svg" width="20" alt=""> | [Compliance](docs/compliance.md) | New Zealand rules and what the code does |
| <img src="assets/icons/file-text.svg" width="20" alt=""> | [Decisions](docs/adr/README.md) | Why it was built this way |
| <img src="assets/icons/book-open-check.svg" width="20" alt=""> | [Glossary](docs/glossary.md) | Banking and engineering words |

## Built with

<p>
  <img src="assets/icons/tech/python.svg" height="28" alt="Python" title="Python">&nbsp;&nbsp;
  <img src="assets/icons/tech/fastapi.svg" height="28" alt="FastAPI" title="FastAPI">&nbsp;&nbsp;
  <img src="assets/icons/tech/postgresql.svg" height="28" alt="PostgreSQL" title="PostgreSQL">&nbsp;&nbsp;
  <img src="assets/icons/tech/pytest.svg" height="28" alt="pytest" title="pytest">&nbsp;&nbsp;
  <img src="assets/icons/tech/cucumber.svg" height="28" alt="Gherkin" title="Gherkin">&nbsp;&nbsp;
  <img src="assets/icons/tech/docker.svg" height="28" alt="Docker" title="Docker">&nbsp;&nbsp;
  <img src="assets/icons/tech/githubactions.svg" height="28" alt="GitHub Actions" title="GitHub Actions">&nbsp;&nbsp;
  <img src="assets/icons/tech/prometheus.svg" height="28" alt="Prometheus" title="Prometheus">
</p>

The code has 241 tests with 97 % coverage. Most of them run against a real PostgreSQL server.

## What it does not do

- Payments to other banks, cards and foreign currency
- Backdated transactions: every movement has today's date
- High availability, a message broker or several API servers with a shared rate limit
- Suspicious activity reports: it raises alerts, and people decide

## Contributing and licence

Read [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request, and
[SECURITY.md](SECURITY.md) before you report a security problem. The code has the
[MIT licence](LICENSE).

## Acknowledgements

- Built with the help of [Claude Code](https://claude.com/claude-code).
- The idea of products as code, separate from the ledger, is used by modern core banking platforms
  such as Thought Machine Vault. This project contains no vendor code and has no connection to any
  bank or vendor.
- Icons: [Lucide](https://lucide.dev) (ISC) and [Simple Icons](https://simpleicons.org) (CC0).
  See [assets/icons](assets/icons/README.md).
