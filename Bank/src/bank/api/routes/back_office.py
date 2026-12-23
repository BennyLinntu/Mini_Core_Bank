"""Products, AML alerts, reports and the audit log. Staff only."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from bank.api.dependencies import CurrentActor, Services, requires
from bank.api.schemas import (
    AlertDecision,
    AlertOut,
    AuditEntry,
    CheckOut,
    Created,
    NewParameterChange,
    ParameterChangeOut,
    ParameterOut,
    ProductOut,
    ReconciliationOut,
    TrialBalanceLine,
)
from bank.products.registry import all_products
from bank.security.permissions import Actor, Permission
from bank.storage import parameters

router = APIRouter(prefix="/v1", tags=["back office"])


@router.get("/products")
def list_products(_: CurrentActor, services: Services) -> list[ProductOut]:
    today = services.clock.today()
    result = []
    with services.db.transaction() as conn:
        for product in all_products():
            values = parameters.effective(conn, product, today)
            result.append(
                ProductOut(
                    code=product.code,
                    version=product.version,
                    name=product.name,
                    parameters=[
                        ParameterOut(
                            name=spec.name,
                            description=spec.description,
                            value=values[spec.name],
                            minimum=spec.minimum,
                            maximum=spec.maximum,
                        )
                        for spec in product.parameters
                    ],
                )
            )
    return result


@router.post("/products/{product_code}/parameter-changes", status_code=201)
def request_change(
    product_code: str, body: NewParameterChange, actor: CurrentActor, services: Services
) -> Created:
    change_id = services.product_changes.request(
        actor, product_code=product_code, **body.model_dump()
    )
    return Created(id=change_id)


@router.get("/parameter-changes")
def list_changes(actor: CurrentActor, services: Services) -> list[ParameterChangeOut]:
    rows = services.product_changes.list_changes(actor)
    return [ParameterChangeOut.model_validate(row) for row in rows]


@router.post("/parameter-changes/{change_id}/{decision}", status_code=204)
def decide_change(
    change_id: UUID,
    decision: Literal["approve", "reject"],
    actor: CurrentActor,
    services: Services,
) -> Response:
    services.product_changes.decide(actor, change_id, approve=decision == "approve")
    return Response(status_code=204)


@router.get("/aml/alerts")
def list_alerts(
    actor: CurrentActor,
    services: Services,
    status: Literal["open", "dismissed", "reported"] = "open",
) -> list[AlertOut]:
    rows = services.alerts.list_alerts(actor, status=status)
    names = AlertOut.model_fields.keys()
    return [AlertOut.model_validate({name: row[name] for name in names}) for row in rows]


@router.post("/aml/alerts/{alert_id}/decision", status_code=204)
def decide_alert(
    alert_id: UUID, body: AlertDecision, actor: CurrentActor, services: Services
) -> Response:
    services.alerts.decide(actor, alert_id, status=body.status, note=body.note)
    return Response(status_code=204)


CanReadReports = Annotated[Actor, Depends(requires(Permission.REPORTS_READ))]


@router.get("/reports/trial-balance")
def trial_balance(_: CanReadReports, services: Services) -> list[TrialBalanceLine]:
    rows = services.reconciliation.trial_balance()
    return [TrialBalanceLine.model_validate(row) for row in rows]


@router.get("/reports/reconciliation")
def reconciliation(_: CanReadReports, services: Services) -> ReconciliationOut:
    report = services.reconciliation.run()
    return ReconciliationOut(
        passed=report.passed, checks=[CheckOut.model_validate(check) for check in report.checks]
    )


@router.get("/audit-log")
def audit_log(
    _: Annotated[Actor, Depends(requires(Permission.AUDIT_READ))],
    services: Services,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AuditEntry]:
    with services.db.transaction() as conn:
        rows = conn.execute(
            "SELECT id, occurred_at, actor_id, action, entity, entity_id, details, hash "
            "FROM audit_log WHERE (%(before)s::bigint IS NULL OR id < %(before)s) "
            "ORDER BY id DESC LIMIT %(limit)s",
            {"before": before, "limit": limit},
        ).fetchall()
    return [AuditEntry.model_validate(row) for row in rows]
