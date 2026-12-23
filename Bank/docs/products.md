# Products

A product is a Python class with a code, a version, parameters and three hooks. The platform calls
the hooks at the right moment. A product never opens the database and never asks for the time, so it
gives the same answer when a day is run again.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/hooks-dark.svg">
  <img src="diagrams/hooks-light.svg" alt="before_posting and fees run when money moves. daily_interest runs when a day ends.">
</picture>

| Hook | Gets | Returns |
| --- | --- | --- |
| `before_posting` | Balance, change, limit, withdrawals this month, parameters | `None`, or a `Rejection` with a code |
| `fees` | The same | Fees to add to the same transaction |
| `daily_interest` | End-of-day balance, date, parameters | Interest for one day, not rounded |

## Products in this bank

| Product | Rules |
| --- | --- |
| `everyday` v1 | No interest, no fees. An overdraft limit can be set for each account |
| `savings` v1 | One rate on the whole balance. One free withdrawal a month, then a fee |
| `savings` v2 | Two tiers with their own rates. The same withdrawal rules |
| `personal_loan` v1 | Interest on the amount owed. Repayments only, never more than the debt |

The rates in the code are examples, not offers.

## Version or parameter?

| Change | Do this |
| --- | --- |
| The savings rate goes from 3.00 % to 3.25 % | Change a parameter |
| The free withdrawals go from one to two | Change a parameter |
| Interest gets a third tier | Write a new version |

An account remembers the version it was opened with. When version 2 is released, version 1 accounts
keep the rules their owners agreed to.

### Parameters need two people

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/maker-checker-dark.svg">
  <img src="diagrams/maker-checker-light.svg" alt="One person asks for a new rate. Another person approves or rejects it.">
</picture>

A change starts tomorrow or later, because today's interest may already use the old value. Old
values stay in the table, so interest for any past day can be explained. The rule that the two
people are different exists twice: in the service and as a constraint in the database.

## Interest, from day to month

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/interest-dark.svg">
  <img src="diagrams/interest-light.svg" alt="Interest is accrued every day with five decimals and paid once a month in cents, less withholding tax.">
</picture>

Example: 36,500.00 at 3 % earns 3.00 a day. After 30 days in April the bank owes 90.00. With a tax
rate of 33 %, the customer gets 60.30 and the tax office gets 29.70.

Loans use the same job in the other direction. The interest is income, and once a month it is added
to the amount owed.

### The job can stop at any moment

Every account is its own database transaction, and the pair of account and date is unique. If the
server stops half way, run the job again. Finished accounts are skipped. If the job did not run for
three days, it does those three days in order.

```bash
uv run bank run-days
```

## Check a product before release

The simulator runs the same class in memory:

```bash
uv run bank simulate savings --version 1 --balance 25000.00 --days 365
```

`simulate()` in [`simulator.py`](../src/bank/products/simulator.py) also accepts planned movements,
so a test can describe a whole year.

## Add a product

This is a complete term deposit that refuses withdrawals:

```python
class TermDepositV1(Product):
    code = "term_deposit"
    version = 1
    name = "Term deposit"
    category = Category.LIABILITY
    parameters = (
        ParameterSpec(
            "annual_rate",
            "Interest rate a year",
            default=Decimal("0.0400"),
            minimum=ZERO,
            maximum=Decimal("0.25"),
        ),
    )

    def before_posting(self, context: PostingContext) -> Rejection | None:
        if context.change < ZERO:
            return Rejection("term_not_finished", "This deposit cannot be withdrawn yet.")
        return None

    def daily_interest(self, balance: Decimal, on: date, parameters: Parameters) -> Decimal:
        return max(balance, ZERO) * parameters["annual_rate"] / DAYS_IN_YEAR
```

Add it to `_ALL` in [`registry.py`](../src/bank/products/registry.py). The API, the daily job and the
simulator use it without other changes. A real term deposit also needs an end date, which makes a
good [exercise](learning-path.md).
