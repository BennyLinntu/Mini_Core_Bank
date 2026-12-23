"""Parameter changes need two people: one asks, another approves."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from bank.domain.clock import Clock
from bank.domain.errors import Conflict, InvalidRequest, NotFound, PermissionDenied
from bank.products.registry import get_product
from bank.security.permissions import Actor, Permission
from bank.storage import audit
from bank.storage.database import Conn, Database, Row


@dataclass(frozen=True, slots=True)
class ProductChangeService:
    db: Database
    clock: Clock

    def request(
        self,
        actor: Actor,
        *,
        product_code: str,
        product_version: int,
        name: str,
        value: Decimal,
        effective_from: date,
        reason: str,
    ) -> UUID:
        actor.require(Permission.PARAMETERS_REQUEST)
        spec = get_product(product_code, product_version).spec(name)
        if spec is None:
            raise InvalidRequest(f"The product has no parameter {name}.")
        if not spec.accepts(value):
            raise InvalidRequest(f"{name} must be between {spec.minimum} and {spec.maximum}.")
        self._require_future(effective_from)
        change_id = uuid4()
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO parameter_changes (id, product_code, product_version, name, value, "
                "effective_from, reason, requested_by, requested_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    change_id,
                    product_code,
                    product_version,
                    name,
                    value,
                    effective_from,
                    reason,
                    actor.user_id,
                    self.clock.now(),
                ],
            )
            self._audit(
                conn, actor, "parameter.requested", change_id, {"name": name, "value": str(value)}
            )
        return change_id

    def decide(self, actor: Actor, change_id: UUID, *, approve: bool) -> None:
        actor.require(Permission.PARAMETERS_APPROVE)
        with self.db.transaction() as conn:
            change = conn.execute(
                "SELECT * FROM parameter_changes WHERE id = %s FOR UPDATE", [change_id]
            ).fetchone()
            if change is None:
                raise NotFound("There is no such change request.")
            if change["status"] != "pending":
                raise Conflict(f"The change is already {change['status']}.")
            if change["requested_by"] == actor.user_id:
                raise PermissionDenied("Another person must decide on your request.")
            if approve:
                self._require_future(change["effective_from"])
            conn.execute(
                "UPDATE parameter_changes SET status = %s, decided_by = %s, decided_at = %s "
                "WHERE id = %s",
                [
                    "approved" if approve else "rejected",
                    actor.user_id,
                    self.clock.now(),
                    change_id,
                ],
            )
            if approve:
                self._apply(conn, change)
            action = "parameter.approved" if approve else "parameter.rejected"
            self._audit(conn, actor, action, change_id, {})

    def list_changes(self, actor: Actor) -> list[Row]:
        actor.require(Permission.PARAMETERS_REQUEST)
        with self.db.transaction() as conn:
            return conn.execute(
                "SELECT * FROM parameter_changes ORDER BY requested_at DESC LIMIT 100"
            ).fetchall()

    def _require_future(self, effective_from: date) -> None:
        """Today's interest may already use the old value, so changes start tomorrow."""
        if effective_from <= self.clock.today():
            raise InvalidRequest("A change must take effect tomorrow or later.")

    @staticmethod
    def _apply(conn: Conn, change: Row) -> None:
        cursor = conn.execute(
            "INSERT INTO product_parameters (product_code, product_version, name, value, "
            "effective_from, change_id) VALUES (%(product_code)s, %(product_version)s, %(name)s, "
            "%(value)s, %(effective_from)s, %(id)s) ON CONFLICT DO NOTHING",
            change,
        )
        if cursor.rowcount == 0:
            raise Conflict("Another change for this parameter takes effect on the same day.")

    def _audit(
        self, conn: Conn, actor: Actor, action: str, change_id: UUID, details: dict[str, object]
    ) -> None:
        audit.record(
            conn,
            at=self.clock.now(),
            actor_id=actor.user_id,
            action=action,
            entity="parameter_change",
            entity_id=change_id,
            details=details,
        )
