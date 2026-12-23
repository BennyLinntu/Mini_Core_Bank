"""Who may do what. Everything not listed here is denied."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from uuid import UUID

from bank.domain.errors import PermissionDenied


class Role(StrEnum):
    CUSTOMER = "customer"
    TELLER = "teller"
    OPERATIONS = "operations"
    COMPLIANCE = "compliance"
    AUDITOR = "auditor"


class Permission(StrEnum):
    TRANSFER_OWN = "transfer:own"
    ACCOUNTS_READ_OWN = "accounts:read-own"
    ACCOUNTS_READ_ALL = "accounts:read-all"
    CUSTOMERS_WRITE = "customers:write"
    ACCOUNTS_OPEN = "accounts:open"
    CASH_HANDLE = "cash:handle"
    LOANS_WRITE = "loans:write"
    TRANSACTIONS_REVERSE = "transactions:reverse"
    PARAMETERS_REQUEST = "parameters:request"
    PARAMETERS_APPROVE = "parameters:approve"
    ACCOUNTS_FREEZE = "accounts:freeze"
    ALERTS_MANAGE = "alerts:manage"
    REPORTS_READ = "reports:read"
    AUDIT_READ = "audit:read"


ROLE_PERMISSIONS: Mapping[Role, frozenset[Permission]] = MappingProxyType(
    {
        Role.CUSTOMER: frozenset({Permission.TRANSFER_OWN, Permission.ACCOUNTS_READ_OWN}),
        Role.TELLER: frozenset(
            {
                Permission.ACCOUNTS_READ_ALL,
                Permission.CUSTOMERS_WRITE,
                Permission.ACCOUNTS_OPEN,
                Permission.CASH_HANDLE,
                Permission.LOANS_WRITE,
            }
        ),
        Role.OPERATIONS: frozenset(
            {
                Permission.ACCOUNTS_READ_ALL,
                Permission.TRANSACTIONS_REVERSE,
                Permission.PARAMETERS_REQUEST,
                Permission.PARAMETERS_APPROVE,
                Permission.REPORTS_READ,
            }
        ),
        Role.COMPLIANCE: frozenset(
            {
                Permission.ACCOUNTS_READ_ALL,
                Permission.ACCOUNTS_FREEZE,
                Permission.ALERTS_MANAGE,
            }
        ),
        Role.AUDITOR: frozenset(
            {Permission.ACCOUNTS_READ_ALL, Permission.REPORTS_READ, Permission.AUDIT_READ}
        ),
    }
)


@dataclass(frozen=True, slots=True)
class Actor:
    """The signed-in user behind a request."""

    user_id: UUID
    username: str
    role: Role
    customer_id: UUID | None = None

    def can(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]

    def require(self, permission: Permission) -> None:
        if not self.can(permission):
            raise PermissionDenied(f"The role {self.role} does not include {permission}.")
