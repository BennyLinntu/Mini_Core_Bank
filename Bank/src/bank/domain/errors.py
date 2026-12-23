"""Errors the business understands. The API turns each one into a problem response."""


class BankError(Exception):
    """Base class. `code` is stable and safe to show to clients."""

    code = "bank_error"
    title = "The request could not be completed"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFound(BankError):
    code = "not_found"
    title = "Not found"


class Conflict(BankError):
    code = "conflict"
    title = "The request conflicts with the current state"


class IdempotencyConflict(Conflict):
    code = "idempotency_conflict"
    title = "This idempotency key was used for a different request"


class PostingRejected(BankError):
    """A product rule or an account state refused the movement."""

    title = "The transaction was rejected"

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


class UnbalancedJournal(BankError):
    code = "unbalanced_journal"
    title = "Debits and credits do not match"


class InvalidRequest(BankError):
    code = "invalid_request"
    title = "The request is not valid"


class AuthenticationFailed(BankError):
    code = "authentication_failed"
    title = "Authentication failed"


class PermissionDenied(BankError):
    code = "permission_denied"
    title = "You are not allowed to do this"
