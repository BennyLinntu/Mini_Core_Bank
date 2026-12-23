# Ledger

The ledger records every movement of money. It answers one question with certainty: how much, on
which account, and why.

## Double-entry in two minutes

Every transaction has at least two entries, and total debits equal total credits. Money moves from
one account to another. It never appears or disappears.

Debit means left and credit means right, nothing more. Which side makes a balance grow depends on
the kind of account:

| Kind | Grows on | Example here |
| --- | --- | --- |
| Asset | Debit | Cash, loans to customers |
| Expense | Debit | Interest paid to savers |
| Liability | Credit | Customer deposits, tax to pass on |
| Income | Credit | Loan interest, fees |

A customer's deposit is a **liability** of the bank, because the bank owes that money. This is why
a deposit is a credit on a statement: it is written from the bank's side.

| What happens | Debit | Credit |
| --- | --- | --- |
| Alice pays in 100.00 in cash | Cash 100.00 | Alice 100.00 |
| Alice sends 30.00 to Bob | Alice 30.00 | Bob 30.00 |
| Bob takes a loan of 5,000.00 | Bob's loan 5,000.00 | Bob's everyday account 5,000.00 |
| Alice's second savings withdrawal, 10.00 | Alice 10.00, Alice 1.00 | Cash 10.00, Fee income 1.00 |

In code, an unbalanced journal cannot be created:

```python
journal = Journal(
    TransactionKind.TRANSFER,
    (debit(alice, Decimal("30.00")), credit(bob, Decimal("30.00"))),
)
```

## The posting engine

`PostingEngine.post` is the only code that writes to the ledger. The order of its steps matters.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/posting-dark.svg">
  <img src="diagrams/posting-light.svg" alt="The posting engine checks the key, locks the balances, checks the key again, then the accounts and the product rules, and writes everything in one transaction.">
</picture>

### Retries

Networks lose replies. The app cannot know if a transfer worked, so it sends the request again with
the same `Idempotency-Key`. The engine finds the key and returns the first result.

Two details are easy to miss:

1. **Look for the key before checking the balance.** Suppose an account has 100.00 and a withdrawal
   of 80.00 succeeds, but the reply is lost. The retry finds only 20.00. If the balance is checked
   first, the customer is told that the withdrawal failed.
2. **Look again after taking the lock.** Two copies of one request can arrive together. Both find no
   key, and one then waits for the lock. When it continues, the key exists.

The same key with a different amount is an error, because it means that the client has a bug. The
key is stored with the caller's id, so nobody can block or probe another person's keys.

### Concurrency

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/lock-race-dark.svg">
  <img src="diagrams/lock-race-light.svg" alt="Two withdrawals of 80.00 from a balance of 100.00. The second one waits for the lock and is then refused.">
</picture>

Locks are always taken in the order of the account id. Without that rule, a transfer from A to B and
one from B to A could each hold one lock and wait for the other forever.

The bank's own accounts, such as cash, have no balance row. Every deposit in the bank uses the cash
account, so one shared lock would force all of them into a queue. Their balances are calculated from
the postings when someone needs them.

### Fees

Fees are part of the same transaction as the withdrawal. Either both happen or neither does. The
balance check includes the fee, so a fee can never overdraw a savings account.

## Correcting a mistake

A posting is never edited or deleted. A reversal posts its mirror image and points to the original:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/reversal-dark.svg">
  <img src="diagrams/reversal-light.svg" alt="A wrong deposit stays in the books. A reversal cancels it and a new deposit goes to the right account.">
</picture>

Anyone who reads the ledger later sees the mistake, the correction, the reason and who did it. A
transaction can be reversed once, only by the operations role, and only while the money is still
there.

## Precision

Money is `Decimal` in Python and `numeric` in PostgreSQL. A float cannot store 0.10 exactly.
Customer accounts hold whole cents. Accrued interest keeps five decimals, because rounding every day
gives a wrong total:

| 1,234.56 at 4 % for 30 days | Per day | Total |
| --- | --- | --- |
| Round to cents every day | 0.14 | 4.20 |
| Keep five decimals, round once | 0.13529 | 4.06 |

## Proving that it is right

`bank reconcile` runs four independent checks and returns exit code 1 when one fails:

| Check | Finds |
| --- | --- |
| Debits equal credits | A posting that was changed or lost |
| Balances match postings | A balance that was changed without a posting |
| Accruals match the ledger | Interest that was calculated but not booked, or the reverse |
| Audit chain | An audit row that was changed or removed |

The tests change data as a database administrator and check that these alarms ring. An auditor sees
the same checks and the trial balance in the console:

![The console shows four passed checks and the trial balance](../assets/screenshots/auditor.png)
