# 0005 Events use an outbox

**Status:** accepted

**Context.** AML monitoring must see every transaction. A message sent after the commit can be lost.
One sent before it may describe something that was rolled back.

**Decision.** Write each event to the `outbox` table in the same transaction as the postings. A worker
delivers events at least once, and consumers remember what they handled.

**Result.** No event is lost and none is handled twice. The cost: events arrive a moment later, and
the table needs cleaning when it becomes large.
