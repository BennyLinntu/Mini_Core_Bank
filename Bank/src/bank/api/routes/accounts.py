"""Customers, accounts and statements."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from bank.api.dependencies import CurrentActor, Services, requires
from bank.api.schemas import (
    AccountOut,
    Created,
    NewAccount,
    NewCustomer,
    Statement,
    StatementLine,
    StatusChange,
)
from bank.domain.errors import NotFound, PermissionDenied
from bank.domain.ledger import Category, Direction, Entry, natural_change
from bank.security.permissions import Actor, Permission
from bank.storage import accounts, journals
from bank.storage.accounts import Account
from bank.storage.database import Conn

router = APIRouter(prefix="/v1", tags=["accounts"])


def _scope(actor: Actor) -> UUID | None:
    """The customer whose rows this request may read. None means all rows, for staff."""
    if actor.can(Permission.ACCOUNTS_READ_ALL):
        return None
    if actor.can(Permission.ACCOUNTS_READ_OWN) and actor.customer_id is not None:
        return actor.customer_id
    raise PermissionDenied("You cannot read accounts.")


def _present(account: Account, balance: Decimal) -> AccountOut:
    is_loan = account.ledger_category is Category.ASSET
    return AccountOut(
        id=account.id,
        number=account.number,
        name=account.name,
        product=f"{account.product_code}/v{account.product_version}",
        status=account.status,
        balance=balance,
        available=Decimal("0.00") if is_loan else balance + account.overdraft_limit,
        opened_on=account.opened_on,
    )


def _visible(conn: Conn, account_id: UUID) -> Account:
    account = accounts.get(conn, account_id)
    if account.is_internal:
        raise NotFound("There is no such account.")
    return account


@router.post("/customers", status_code=201)
def register_customer(body: NewCustomer, actor: CurrentActor, services: Services) -> Created:
    return Created(id=services.customers.register(actor, **body.model_dump()))


@router.post("/accounts", status_code=201)
def open_account(body: NewAccount, actor: CurrentActor, services: Services) -> AccountOut:
    account = services.customers.open_account(actor, **body.model_dump())
    return _present(account, Decimal("0.00"))


@router.get("/accounts")
def list_accounts(actor: CurrentActor, services: Services) -> list[AccountOut]:
    scope = _scope(actor)
    with services.db.transaction(customer_id=scope) as conn:
        found = accounts.list_customer_accounts(conn, scope)
        balances = accounts.balances(conn, [account.id for account in found])
    return [_present(account, balances[account.id]) for account in found]


@router.get("/accounts/{account_id}")
def read_account(account_id: UUID, actor: CurrentActor, services: Services) -> AccountOut:
    with services.db.transaction(customer_id=_scope(actor)) as conn:
        account = _visible(conn, account_id)
        balances = accounts.balances(conn, [account_id])
    return _present(account, balances[account_id])


@router.get("/accounts/{account_id}/statement")
def read_statement(
    account_id: UUID,
    actor: CurrentActor,
    services: Services,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Statement:
    """Newest first. Pass `next_before` as `before` to read the next page."""
    with services.db.transaction(customer_id=_scope(actor)) as conn:
        account = _visible(conn, account_id)
        rows = journals.statement(conn, account_id, before=before, limit=limit + 1)
    page = rows[:limit]
    lines = [
        StatementLine(
            id=row["id"],
            transaction_id=row["transaction_id"],
            kind=row["kind"],
            description=row["description"],
            value_date=row["value_date"],
            booked_at=row["booked_at"],
            change=natural_change(
                account.ledger_category,
                Entry(account_id, Direction(row["direction"]), row["amount"]),
            ).quantize(Decimal("0.01")),
            balance_after=row["balance_after"],
        )
        for row in page
    ]
    return Statement(lines=lines, next_before=page[-1]["id"] if len(rows) > limit else None)


@router.post("/accounts/{account_id}/close", status_code=204)
def close_account(account_id: UUID, actor: CurrentActor, services: Services) -> Response:
    services.customers.close(actor, account_id)
    return Response(status_code=204)


@router.post("/accounts/{account_id}/freeze", status_code=204)
def freeze_account(
    account_id: UUID,
    body: StatusChange,
    actor: Annotated[Actor, Depends(requires(Permission.ACCOUNTS_FREEZE))],
    services: Services,
) -> Response:
    services.customers.freeze(actor, account_id, body.reason)
    return Response(status_code=204)


@router.post("/accounts/{account_id}/unfreeze", status_code=204)
def unfreeze_account(
    account_id: UUID,
    body: StatusChange,
    actor: Annotated[Actor, Depends(requires(Permission.ACCOUNTS_FREEZE))],
    services: Services,
) -> Response:
    services.customers.unfreeze(actor, account_id, body.reason)
    return Response(status_code=204)
