# 0002 The database enforces the ledger rules

**Status:** accepted

**Context.** The application checks that debits equal credits. A bug, a script or an attacker could
still write directly to the tables.

**Decision.** Repeat the most important rules in PostgreSQL: balanced transactions, no changes to
history and no balance below the limit. Give the application no right to update the ledger.

**Result.** A mistake stops at commit. During development a mistake in the trigger itself stopped the
first demo run, which is the right way to fail. The cost: some rules exist twice, and a check runs for
every posting at commit.
