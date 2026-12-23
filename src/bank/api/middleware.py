"""Applied to every request: id, size limit, rate limit, security headers, log and metrics."""

import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response

from bank.api.problems import internal_error, problem
from bank.observability import metrics
from bank.observability.logs import request_id
from bank.security.rate_limit import RateLimiter

logger = logging.getLogger("bank.access")

MAX_BODY_BYTES = 64 * 1024

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}

Next = Callable[[Request], Awaitable[Response]]


class RequestGuard:
    def __init__(self, *, requests: RateLimiter, logins: RateLimiter) -> None:
        self._requests = requests
        self._logins = logins

    async def __call__(self, request: Request, call_next: Next) -> Response:
        current = request_id.set(uuid4().hex)
        started = time.perf_counter()
        try:
            response = self._refuse(request) or await self._answer(request, call_next)
            for name, value in SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
            response.headers["X-Request-ID"] = request_id.get()
            if request.url.path.startswith("/v1/"):
                response.headers["Cache-Control"] = "no-store"
            self._observe(request, response, time.perf_counter() - started)
            return response
        finally:
            request_id.reset(current)

    @staticmethod
    async def _answer(request: Request, call_next: Next) -> Response:
        try:
            return await call_next(request)
        except Exception:  # The client gets a request id; the details stay in the log.
            logger.exception("unhandled error")
            return internal_error()

    def _refuse(self, request: Request) -> Response | None:
        client = request.client.host if request.client else "unknown"
        if request.url.path.startswith("/health"):
            return None
        is_login = request.url.path == "/v1/auth/token"
        if not (self._logins if is_login else self._requests).allow(client):
            return problem(429, "too_many_requests", "Too many requests", "Wait and try again.")
        if request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return problem(411, "length_required", "Length required", "Send Content-Length.")
            if int(length) > MAX_BODY_BYTES:
                return problem(413, "too_large", "Request too large", "The limit is 64 KB.")
        return None

    @staticmethod
    def _observe(request: Request, response: Response, seconds: float) -> None:
        route = _route_template(request)
        status = str(response.status_code)
        metrics.REQUESTS.labels(method=request.method, route=route, status=status).inc()
        metrics.REQUEST_SECONDS.labels(method=request.method, route=route).observe(seconds)
        logger.info(
            "request",
            extra={
                "method": request.method,
                "route": route,
                "status": response.status_code,
                "milliseconds": round(seconds * 1000, 1),
            },
        )


def _route_template(request: Request) -> str:
    """`/v1/accounts/{account_id}`, not the real id: safe for logs and small for metrics."""
    route = request.scope.get("route")
    return str(getattr(route, "path_format", None) or getattr(route, "path", None) or "other")
