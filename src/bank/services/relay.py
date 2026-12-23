"""Delivers outbox events to consumers, at least once."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from bank.observability import metrics
from bank.storage import outbox
from bank.storage.database import Conn, Database, Row

logger = logging.getLogger(__name__)


class Consumer(Protocol):
    @property
    def name(self) -> str: ...

    def handle(self, conn: Conn, topic: str, payload: Row) -> None: ...


@dataclass(frozen=True, slots=True)
class OutboxRelay:
    db: Database
    consumers: Sequence[Consumer]
    max_attempts: int = 5

    def deliver_pending(self, *, limit: int = 1000) -> int:
        """Return how many events were delivered. Failed events are retried next time."""
        delivered = last_id = 0
        for _ in range(limit):
            result = self._deliver_one(after=last_id)
            if result is None:
                break
            last_id, succeeded = result
            delivered += succeeded
        with self.db.transaction() as conn:
            metrics.OUTBOX_BACKLOG.set(outbox.backlog(conn))
        return delivered

    def _deliver_one(self, *, after: int) -> tuple[int, bool] | None:
        with self.db.transaction() as conn:
            event = outbox.next_pending(conn, after=after, max_attempts=self.max_attempts)
            if event is None:
                return None
            try:
                with conn.transaction():  # A savepoint: a failure undoes only the consumers.
                    for consumer in self.consumers:
                        if outbox.first_time(conn, consumer.name, event["id"]):
                            consumer.handle(conn, event["topic"], event["payload"])
            except Exception as error:
                logger.exception("event delivery failed", extra={"event_id": event["id"]})
                outbox.mark_failed(conn, event["id"], type(error).__name__)
                return event["id"], False
            outbox.mark_published(conn, event["id"])
            return event["id"], True
