"""Error responses in the RFC 9457 problem format. Internal details never leave the server."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import LockNotAvailable, QueryCanceled, SerializationFailure
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

from bank.domain import errors
from bank.observability.logs import request_id

logger = logging.getLogger(__name__)

_STATUS: tuple[tuple[type[errors.BankError], int], ...] = (
    (errors.NotFound, 404),
    (errors.Conflict, 409),
    (errors.PostingRejected, 422),
    (errors.InvalidRequest, 422),
    (errors.AuthenticationFailed, 401),
    (errors.PermissionDenied, 403),
)


def problem(status: int, code: str, title: str, detail: str, **extra: object) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    if status in (429, 503):
        headers = {"Retry-After": "5"}
    return JSONResponse(
        {
            "type": "about:blank",
            "status": status,
            "code": code,
            "title": title,
            "detail": detail,
            "request_id": request_id.get(),
            **extra,
        },
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


def install(app: FastAPI) -> None:
    @app.exception_handler(errors.BankError)
    def bank_error(_: Request, error: errors.BankError) -> JSONResponse:
        status = next((code for kind, code in _STATUS if isinstance(error, kind)), 500)
        if status == 500:
            logger.error("unexpected bank error", extra={"code": error.code})
            return internal_error()
        return problem(status, error.code, error.title, error.detail)

    @app.exception_handler(RequestValidationError)
    def invalid_input(_: Request, error: RequestValidationError) -> JSONResponse:
        # The rejected values are left out, because they may contain a password.
        fields = [
            {"field": ".".join(str(part) for part in item["loc"][1:]), "message": item["msg"]}
            for item in error.errors()
        ]
        return problem(
            422, "invalid_request", "The request is not valid", "Check the fields.", errors=fields
        )

    @app.exception_handler(HTTPException)
    def http_error(_: Request, error: HTTPException) -> JSONResponse:
        return problem(error.status_code, "http_error", str(error.detail), str(error.detail))

    def busy(_: Request, error: Exception) -> JSONResponse:
        logger.warning("database busy", extra={"error": type(error).__name__})
        return problem(
            503, "busy", "The service is busy", "Try again with the same Idempotency-Key."
        )

    for kind in (LockNotAvailable, QueryCanceled, SerializationFailure, PoolTimeout):
        app.add_exception_handler(kind, busy)


def internal_error() -> JSONResponse:
    return problem(
        500, "internal_error", "Something went wrong", "Quote the request id when you ask for help."
    )
