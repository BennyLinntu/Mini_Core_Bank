"""Request and response models. Unknown fields are refused. Money is always a string."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
)

from bank.domain.money import InvalidAmount, parse_amount


def _only_text(value: object) -> object:
    """JSON numbers may lose precision on the way, so amounts must arrive as text."""
    if not isinstance(value, str | Decimal):
        raise ValueError('send the amount as a string, for example "25.00"')
    return value


def _positive_cents(value: Decimal) -> Decimal:
    try:
        return parse_amount(value)
    except InvalidAmount as error:
        raise ValueError(str(error)) from None


def _plain(value: Decimal) -> str:
    return f"{value:f}"


Money = Annotated[Decimal, PlainSerializer(_plain, return_type=str, when_used="json")]
PositiveMoney = Annotated[Decimal, BeforeValidator(_only_text), AfterValidator(_positive_cents)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=140)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class Token(Model):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - this is the OAuth2 token type
    expires_in: int


class Me(Model):
    username: str
    role: str
    customer_id: UUID | None
    permissions: list[str]


class NewCustomer(Model):
    full_name: ShortText
    email: Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]
    username: Annotated[str, StringConstraints(pattern=r"^[a-z0-9._-]{3,40}$")]
    password: Annotated[str, StringConstraints(min_length=12, max_length=128)]
    tax_number: Annotated[str, StringConstraints(pattern=r"^\d{8,9}$")] | None = None
    withholding_rate: Decimal | None = None


class Created(Model):
    id: UUID


class NewAccount(Model):
    customer_id: UUID
    product_code: Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]
    product_version: int | None = Field(default=None, ge=1)
    name: ShortText
    overdraft_limit: Annotated[Decimal, BeforeValidator(_only_text)] = Decimal(0)


class AccountOut(Model):
    id: UUID
    number: str
    name: str
    product: str
    status: str
    balance: Money
    available: Money
    opened_on: date


class NewTransfer(Model):
    source_account_id: UUID
    target_account_number: Annotated[str, StringConstraints(pattern=r"^MCB\d{10}$")]
    amount: PositiveMoney
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=140)] = ""


class CashMovement(Model):
    account_id: UUID
    amount: PositiveMoney


class TransactionOut(Model):
    id: UUID
    kind: str
    value_date: date
    replayed: bool


class NewLoan(Model):
    customer_id: UUID
    pay_to_account_id: UUID
    amount: PositiveMoney
    name: ShortText = "Personal loan"


class LoanOut(Model):
    account_id: UUID
    account_number: str
    transaction: TransactionOut


class InstalmentOut(Model):
    number: int
    payment: Money
    interest: Money
    principal: Money
    remaining: Money


class ReverseTransaction(Model):
    reason: Reason


class StatementLine(Model):
    id: int
    transaction_id: UUID
    kind: str
    description: str
    value_date: date
    booked_at: datetime
    change: Money
    balance_after: Money


class Statement(Model):
    lines: list[StatementLine]
    next_before: int | None


class ParameterOut(Model):
    name: str
    description: str
    value: Money
    minimum: Money
    maximum: Money


class ProductOut(Model):
    code: str
    version: int
    name: str
    parameters: list[ParameterOut]


class NewParameterChange(Model):
    product_version: int = Field(ge=1)
    name: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,60}$")]
    value: Annotated[Decimal, BeforeValidator(_only_text)]
    effective_from: date
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]


class ParameterChangeOut(Model):
    id: UUID
    product_code: str
    product_version: int
    name: str
    value: Money
    effective_from: date
    reason: str
    status: str
    requested_by: UUID
    requested_at: datetime
    decided_by: UUID | None
    decided_at: datetime | None


class StatusChange(Model):
    reason: Reason


class AlertOut(Model):
    id: UUID
    rule: str
    severity: str
    account_number: str
    transaction_id: UUID
    details: dict[str, object]
    status: str
    created_at: datetime


class AlertDecision(Model):
    status: Literal["dismissed", "reported"]
    note: Reason


class TrialBalanceLine(Model):
    number: str
    name: str
    category: str
    debits: Money
    credits: Money


class CheckOut(Model):
    name: str
    passed: bool
    detail: str


class ReconciliationOut(Model):
    passed: bool
    checks: list[CheckOut]


class AuditEntry(Model):
    id: int
    occurred_at: datetime
    actor_id: UUID | None
    action: str
    entity: str
    entity_id: str
    details: dict[str, object]
    hash: str
