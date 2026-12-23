"""Transfers, cash, loans and reversals. Every route needs an Idempotency-Key header."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from bank.api.dependencies import CurrentActor, IdempotencyKey, Services
from bank.api.schemas import (
    CashMovement,
    InstalmentOut,
    LoanOut,
    NewLoan,
    NewTransfer,
    ReverseTransaction,
    TransactionOut,
)
from bank.products.loan import repayment_schedule
from bank.products.registry import latest_product
from bank.storage import parameters

router = APIRouter(prefix="/v1", tags=["payments"])


@router.post("/transfers", status_code=201)
def transfer(
    body: NewTransfer, actor: CurrentActor, services: Services, key: IdempotencyKey
) -> TransactionOut:
    """Move money from your own account to any account in the bank, or repay a loan."""
    posted = services.payments.transfer(
        actor,
        source_id=body.source_account_id,
        target_number=body.target_account_number,
        amount=body.amount,
        description=body.description,
        key=key,
    )
    return TransactionOut.model_validate(posted)


@router.post("/cash/deposits", status_code=201)
def deposit(
    body: CashMovement, actor: CurrentActor, services: Services, key: IdempotencyKey
) -> TransactionOut:
    posted = services.payments.deposit(
        actor, account_id=body.account_id, amount=body.amount, key=key
    )
    return TransactionOut.model_validate(posted)


@router.post("/cash/withdrawals", status_code=201)
def withdraw(
    body: CashMovement, actor: CurrentActor, services: Services, key: IdempotencyKey
) -> TransactionOut:
    posted = services.payments.withdraw(
        actor, account_id=body.account_id, amount=body.amount, key=key
    )
    return TransactionOut.model_validate(posted)


@router.post("/loans", status_code=201)
def open_loan(
    body: NewLoan, actor: CurrentActor, services: Services, key: IdempotencyKey
) -> LoanOut:
    loan, posted = services.customers.open_loan(actor, **body.model_dump(), key=key)
    return LoanOut(
        account_id=loan.id,
        account_number=loan.number,
        transaction=TransactionOut.model_validate(posted),
    )


@router.get("/loans/quote")
def quote_loan(
    _: CurrentActor,
    services: Services,
    amount: Annotated[Decimal, Query(gt=0, le=1_000_000, decimal_places=2)],
    months: Annotated[int, Query(ge=1, le=84)],
) -> list[InstalmentOut]:
    """An indicative repayment table at today's rate."""
    product = latest_product("personal_loan")
    with services.db.transaction() as conn:
        rate = parameters.effective(conn, product, services.clock.today())["annual_rate"]
    rows = repayment_schedule(amount, rate, months)
    return [InstalmentOut.model_validate(row) for row in rows]


@router.post("/transactions/{transaction_id}/reversal", status_code=201)
def reverse(
    transaction_id: UUID,
    body: ReverseTransaction,
    actor: CurrentActor,
    services: Services,
    key: IdempotencyKey,
) -> TransactionOut:
    posted = services.payments.reverse(
        actor, transaction_id=transaction_id, reason=body.reason, key=key
    )
    return TransactionOut.model_validate(posted)
