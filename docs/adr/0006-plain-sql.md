# 0006 SQL is written by hand, without an ORM

**Status:** accepted

**Context.** The correctness of this system depends on exact SQL: which rows are locked, in which
order, and when constraints are checked.

**Decision.** Use psycopg and write the queries. Keep them in the `storage` folder. Write migrations as
SQL files.

**Result.** A reviewer sees exactly what runs. The cost: more text for simple queries, and the
database cannot be replaced easily.
