"""Transaction monitoring. It reads ledger events and raises alerts for people to review.

The NZD 10,000 cash threshold is the New Zealand limit for prescribed transaction reports.
The other limits are examples. A real programme sets them from its own risk assessment.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from bank.domain.clock import Clock
from bank.domain.errors import Conflict, InvalidRequest, NotFound
from bank.domain.ledger import TransactionKind
from bank.observability import metrics
from bank.security.permissions import Actor, Permission
from bank.storage import accounts, audit
from bank.storage.database import Conn, Database, Row


@dataclass(frozen=True, slots=True)
class MonitoringRules:
    cash_report_threshold: Decimal = Decimal("10000.00")
    structuring_days: int = 7
    structuring_count: int = 3
    rapid_minimum: Decimal = Decimal("5000.00")
    rapid_share: Decimal = Decimal("0.80")


@dataclass(frozen=True, slots=True)
class Finding:
    rule: str
    severity: str
    account_id: UUID
    dedupe_key: str
    details: dict[str, object]


CASH_KINDS = (TransactionKind.CASH_DEPOSIT, TransactionKind.CASH_WITHDRAWAL)


@dataclass(frozen=True, slots=True)
class TransactionMonitor:
    """An outbox consumer."""

    clock: Clock
    rules: MonitoringRules = MonitoringRules()
    name: str = "aml-monitor"

    def handle(self, conn: Conn, topic: str, payload: Row) -> None:
        if topic != "transaction.posted":
            return
        kind = TransactionKind(payload["kind"])
        if not kind.customer_initiated:
            return
        day = date.fromisoformat(payload["value_date"])
        transaction_id = UUID(payload["transaction_id"])
        amounts = {
            UUID(entry["account_id"]): (entry["direction"], Decimal(entry["amount"]))
            for entry in reversed(payload["entries"])
        }
        involved = accounts.get_many(conn, amounts)
        for account_id, (direction, amount) in amounts.items():
            if involved[account_id].is_internal:
                continue
            findings = [
                self._large_cash(kind, account_id, transaction_id, amount),
                self._structuring(conn, kind, account_id, day, amount),
                self._rapid_movement(conn, account_id, day, direction),
            ]
            for finding in findings:
                if finding is not None:
                    self._raise_alert(conn, finding, transaction_id)

    def _large_cash(
        self, kind: TransactionKind, account_id: UUID, transaction_id: UUID, amount: Decimal
    ) -> Finding | None:
        if kind not in CASH_KINDS or amount < self.rules.cash_report_threshold:
            return None
        return Finding(
            "large_cash",
            "high",
            account_id,
            f"large_cash:{transaction_id}",
            {"amount": str(amount), "note": "Check if a prescribed transaction report is due."},
        )

    def _structuring(
        self, conn: Conn, kind: TransactionKind, account_id: UUID, day: date, amount: Decimal
    ) -> Finding | None:
        """Several cash deposits, each under the limit, that pass it together."""
        limit = self.rules.cash_report_threshold
        if kind is not TransactionKind.CASH_DEPOSIT or amount >= limit:
            return None
        since = day - timedelta(days=self.rules.structuring_days - 1)
        row = conn.execute(
            "SELECT count(*) AS n, coalesce(sum(p.amount), 0) AS total FROM postings p "
            "JOIN transactions t ON t.id = p.transaction_id "
            "WHERE p.account_id = %s AND p.direction = 'C' AND t.kind = 'cash_deposit' "
            "AND p.amount < %s AND t.value_date BETWEEN %s AND %s "
            "AND NOT EXISTS (SELECT FROM transactions r WHERE r.reverses_id = t.id)",
            [account_id, limit, since, day],
        ).fetchone()
        if row is None or row["n"] < self.rules.structuring_count or row["total"] < limit:
            return None
        return Finding(
            "structuring",
            "high",
            account_id,
            f"structuring:{account_id}:{day}",
            {"deposits": row["n"], "total": f"{row['total']:.2f}", "since": str(since)},
        )

    def _rapid_movement(
        self, conn: Conn, account_id: UUID, day: date, direction: str
    ) -> Finding | None:
        """Most of the money that arrived since yesterday has already left."""
        if direction != "D":
            return None
        row = conn.execute(
            "SELECT coalesce(sum(p.amount) FILTER (WHERE p.direction = 'C'), 0) AS incoming, "
            "coalesce(sum(p.amount) FILTER (WHERE p.direction = 'D'), 0) AS outgoing "
            "FROM postings p JOIN transactions t ON t.id = p.transaction_id "
            "WHERE p.account_id = %s AND t.value_date BETWEEN %s AND %s "
            "AND t.kind IN ('cash_deposit', 'cash_withdrawal', 'transfer')",
            [account_id, day - timedelta(days=1), day],
        ).fetchone()
        if row is None or row["incoming"] < self.rules.rapid_minimum:
            return None
        if row["outgoing"] < row["incoming"] * self.rules.rapid_share:
            return None
        return Finding(
            "rapid_movement",
            "medium",
            account_id,
            f"rapid_movement:{account_id}:{day}",
            {"incoming": f"{row['incoming']:.2f}", "outgoing": f"{row['outgoing']:.2f}"},
        )

    def _raise_alert(self, conn: Conn, finding: Finding, transaction_id: UUID) -> None:
        cursor = conn.execute(
            "INSERT INTO aml_alerts (id, rule, severity, account_id, transaction_id, details, "
            "dedupe_key, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (dedupe_key) DO NOTHING",
            [
                uuid4(),
                finding.rule,
                finding.severity,
                finding.account_id,
                transaction_id,
                Jsonb(finding.details),
                finding.dedupe_key,
                self.clock.now(),
            ],
        )
        if cursor.rowcount:
            metrics.ALERTS.labels(rule=finding.rule).inc()


@dataclass(frozen=True, slots=True)
class AlertService:
    db: Database
    clock: Clock

    def list_alerts(self, actor: Actor, *, status: str = "open") -> list[Row]:
        actor.require(Permission.ALERTS_MANAGE)
        with self.db.transaction() as conn:
            return conn.execute(
                "SELECT a.*, acc.number AS account_number FROM aml_alerts a "
                "JOIN accounts acc ON acc.id = a.account_id "
                "WHERE a.status = %s ORDER BY a.created_at LIMIT 200",
                [status],
            ).fetchall()

    def decide(self, actor: Actor, alert_id: UUID, *, status: str, note: str) -> None:
        actor.require(Permission.ALERTS_MANAGE)
        if status not in ("dismissed", "reported"):
            raise InvalidRequest("The status must be dismissed or reported.")
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT status FROM aml_alerts WHERE id = %s FOR UPDATE", [alert_id]
            ).fetchone()
            if row is None:
                raise NotFound("There is no such alert.")
            if row["status"] != "open":
                raise Conflict(f"The alert is already {row['status']}.")
            now = self.clock.now()
            conn.execute(
                "UPDATE aml_alerts SET status = %s, decided_by = %s, decided_at = %s, "
                "decision_note = %s WHERE id = %s",
                [status, actor.user_id, now, note, alert_id],
            )
            audit.record(
                conn,
                at=now,
                actor_id=actor.user_id,
                action=f"alert.{status}",
                entity="aml_alert",
                entity_id=alert_id,
            )
