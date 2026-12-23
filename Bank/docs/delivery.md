# Delivery

A change goes from an idea to production in small, checked steps.

## Git

The project uses trunk-based development: short branches that return to `main` within a day or two.
The longer a branch lives, the harder it is to merge.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/branches-dark.svg">
  <img src="diagrams/branches-light.svg" alt="Two short branches leave main and come back after one or two commits.">
</picture>

A good commit does one thing. The subject says what it does, and the body says why:

```text
Check for retries before the balance

A retried withdrawal was refused, because the first attempt had already
used the money. Look up the idempotency key first.
```

Set these rules for `main` on GitHub: a pull request is required, all checks must pass, one person
must review, and nobody can force a push.

## Pipeline

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/pipeline-dark.svg">
  <img src="diagrams/pipeline-light.svg" alt="A pull request passes lint, types, tests and security checks, a container test and a review.">
</picture>

| File | Runs |
| --- | --- |
| [`ci.yml`](../.github/workflows/ci.yml) | On every pull request and on `main` |
| [`security.yml`](../.github/workflows/security.yml) | The same, and every week |

The workflows have read access only, except for the job that publishes CodeQL results.

## Release to production

This repository stops at a tested image. This is how the last part should look:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/release-dark.svg">
  <img src="diagrams/release-light.svg" alt="A release goes to staging, waits for approval, migrates the database and starts with 5 % of the traffic.">
</picture>

- **Build once.** The image that was tested is the image that runs. Only its settings change.
- **Migrations come first and only add.** Then the old code still works, and going back is safe.
- **You can roll back code, but not money.** If a release posted wrong transactions, stop it, then
  correct them with reversals. See the [runbook](operations.md#wrong-postings).

## Container

The [`Dockerfile`](../Dockerfile) has two stages. The first installs the exact versions from
`uv.lock`. The second copies only the result, so the final image has no build tools. It runs as a
user without rights, and Compose adds a read-only file system and removes all Linux capabilities.

| Command | Use |
| --- | --- |
| `bank migrate` | Before each release |
| `bank serve` | The API |
| `bank worker` | The event worker |
| `bank run-days` | Once a day, soon after midnight in Auckland |
| `bank reconcile` | After `run-days`. Raise an alert when it fails |

## Settings

All settings are environment variables. [`.env.example`](../.env.example) lists the ones you need,
and [`config.py`](../src/bank/config.py) has the rest with their limits.

In production, set `BANK_ENVIRONMENT=production`. This turns off the API explorer and the demo data.
Take the secrets from a secret manager and not from a file.

## Run without containers

You need PostgreSQL 16 or later.

```bash
uv sync
uv run bank init-env
set -a; . ./.env; set +a
POSTGRES_USER=postgres sh db/init/01-roles.sh   # creates the logins and the database
uv run bank migrate
uv run bank seed-demo
uv run bank serve
```

`01-roles.sh` calls `psql`, so set `PGHOST` and `PGPASSWORD` if your server needs them.
