# 0004 Products are versioned code

**Status:** accepted

**Context.** Banks change products often. Configuration tables cannot express every rule, and rules
inside the ledger code make both hard to change.

**Decision.** Each product version is a small Python class with a few hooks. It gets all its data as
arguments and has no access to the database or the clock. Values that change often are parameters.

**Result.** Products are reviewed, tested and simulated like other code. Accounts keep the version
they were opened with. The cost: a new rule needs a release, and moving old accounts to a new version
is a project of its own.
