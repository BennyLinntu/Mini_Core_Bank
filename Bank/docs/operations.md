# Operations

How to see that the bank is healthy, and what to do when it is not.

## Is it healthy?

| Address | Meaning | Who asks |
| --- | --- | --- |
| `/health/live` | The process runs | The orchestrator. Restart when it fails |
| `/health/ready` | The database answers | The load balancer. Send no traffic when it fails |
| `:9100/metrics` | Numbers for Prometheus | Set `BANK_METRICS_PORT=9100` and keep the port private |

### Targets

| What | Target | Measured by |
| --- | --- | --- |
| Payments that get an answer other than 5xx | 99.9 % in 30 days | `bank_http_requests_total` |
| Payments answered within 250 ms | 99 % | `bank_http_request_seconds` |
| Business day finished by 04:00 | Every day | `business_days` table |
| Reconciliation differences | Zero | `bank reconcile` |

The first two allow a few failures. The last one does not: one wrong cent is an incident.

### Alerts that should wake someone

| Alert | Rule | Runbook |
| --- | --- | --- |
| Books do not balance | `bank reconcile` returns 1 | [Reconciliation failed](#reconciliation-failed) |
| Payments fail | More than 2 % of `/v1/transfers` are 5xx for 5 minutes | [Payments fail](#payments-fail) |
| Daily job is late | No row for yesterday at 04:00 | [Daily job failed](#the-daily-job-failed) |
| Events wait | `bank_outbox_backlog` grows for 15 minutes | [Events are not delivered](#events-are-not-delivered) |

Alert on what customers feel, not on every cause. High CPU alone should wake nobody.

## When an alert arrives

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/incident-dark.svg">
  <img src="diagrams/incident-light.svg" alt="Acknowledge, stop wrong postings, roll back or follow the runbook, check, then review.">
</picture>

Reduce the harm first and look for the cause later. Send an update every 20 minutes, even when there
is nothing new:

```text
[14:20] Some transfers fail with an error. Balances are correct.
We rolled back the 14:05 release and are checking the result.
Next update at 14:40.
```

## Runbooks

### Payments fail

1. Is it all payments or one kind? Look at `bank_transactions_total` by `kind` and `result`.
2. Many `rejected` and few 5xx: the rules refuse them. Check for a new parameter or product version.
3. `code: busy` in the answers: something holds locks. Find it:

   ```sql
   SELECT pid, now() - xact_start AS age, state, left(query, 80) AS query
     FROM pg_stat_activity
    WHERE application_name = 'mini-core-bank' AND xact_start IS NOT NULL
    ORDER BY age DESC;
   ```

4. `/health/ready` fails: the database is down or has no free connections.
5. Tell people that they can retry. The idempotency key makes it safe.

### The daily job failed

1. Read the log. The last line with `business day completed` shows where it stopped.
2. Do not change balances by hand.
3. Fix the cause and run `bank run-days` again. It skips finished accounts.
4. Run `bank reconcile`.

### Reconciliation failed

1. **Pause everything that writes:** the daily job, the worker and, if the cause is not clear, the API.
2. Read which check failed. [The ledger page](ledger.md#proving-that-it-is-right) says what each one finds.
3. Find the accounts:

   ```sql
   SELECT * FROM bank.balance_mismatches;
   ```

4. Compare with the newest backup to find when the difference began.
5. The postings are the truth, and the stored balance is a copy. Never change a posting to match a
   balance.
6. If `audit_chain` failed, treat it as a security incident. Keep the database as it is.

### Wrong postings

1. Stop the release or parameter that creates them.
2. List the affected transactions by `kind`, `booked_at` and account.
3. Write the correction as a script that uses `PaymentService.reverse`. Test it on a copy.
4. A second person reviews the list and the script.
5. Run it, reconcile, and tell the customers what happened.

### Events are not delivered

```sql
SELECT id, attempts, last_error, created_at
  FROM bank.outbox WHERE published_at IS NULL ORDER BY id LIMIT 20;
```

An event with five attempts is no longer tried. Fix the consumer, then set `attempts` back to 0.
Consumers remember what they handled, so nothing happens twice.

### A login may be stolen

1. Disable the user: `UPDATE bank.users SET is_active = false WHERE username = '…'`. It works from
   the next request.
2. Read the audit log and the transactions with that `created_by`.
3. If the signing key could be known, change `BANK_JWT_SECRET` and restart. Everyone must sign in again.

## After an incident

Write a short review. It describes the system and not the person: if one mistake can stop the bank,
the system needs another safeguard. Include the timeline, the effect on customers, the causes, what
went well, and actions with an owner and a date.

## Backup and restore

| | Goal | How |
| --- | --- | --- |
| Data that may be lost | Close to none | Continuous archive of the write-ahead log, and a replica in another place |
| Time to be back | Under one hour | A practised restore |

A backup that was never restored is only a hope. Practise every month: restore into an empty server,
run `bank reconcile`, and write down how long it took.
