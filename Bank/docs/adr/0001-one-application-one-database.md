# 0001 One application and one database

**Status:** accepted

**Context.** A transfer changes two accounts, may charge a fee and creates an event. All of it must
happen, or none of it.

**Decision.** Build one Python application on one PostgreSQL database. Keep the layers apart with a
test, so that a part can become its own service later.

**Result.** A business action is one database transaction. There is no distributed transaction to
repair. The cost: the whole application is released together, and the database is the limit for
writes.
