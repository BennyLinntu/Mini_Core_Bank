# 0003 Internal accounts have no stored balance

**Status:** accepted

**Context.** Every cash deposit uses the cash account. If its balance were stored in one row, every
deposit in the bank would wait for that row.

**Decision.** Store and lock balances for customer accounts only. Calculate the balance of internal
accounts from their postings.

**Result.** Deposits for different customers run in parallel. The cost: a report on internal accounts
must add up postings. If that becomes slow, store a total for each finished day.
