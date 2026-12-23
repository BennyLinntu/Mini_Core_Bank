"""Creates the web application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import start_http_server
from starlette.middleware.base import BaseHTTPMiddleware

from bank import __version__, container
from bank.api import problems
from bank.api.middleware import RequestGuard
from bank.api.routes import accounts, back_office, payments, session
from bank.config import Settings, get_settings
from bank.domain.clock import Clock
from bank.observability import logs
from bank.security.rate_limit import RateLimiter

WEB_FOLDER = Path(__file__).parent.parent / "web"

# The API explorer loads its files from a CDN. It is available in development only.
_EXPLORER_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'unsafe-inline' https://cdn.jsdelivr.net; connect-src 'self'; "
    "img-src data: https://fastapi.tiangolo.com"
)


def create_app(settings: Settings | None = None, *, clock: Clock | None = None) -> FastAPI:
    settings = settings or get_settings()
    services = container.build(settings, clock=clock)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logs.configure(settings.log_level)
        services.db.open()
        if settings.metrics_port:
            start_http_server(settings.metrics_port, addr=settings.metrics_host)
        try:
            yield
        finally:
            services.db.close()

    app = FastAPI(
        title="Mini Core Bank",
        version=__version__,
        description="A small core banking API built for learning. Not for real money.",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None if settings.environment == "production" else "/openapi.json",
    )
    app.state.container = services
    guard = RequestGuard(
        requests=RateLimiter(settings.request_rate_per_minute),
        logins=RateLimiter(settings.login_rate_per_minute),
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=guard)
    problems.install(app)
    for module in (session, accounts, payments, back_office):
        app.include_router(module.router)

    @app.get("/health/live", include_in_schema=False)
    def live() -> dict[str, str]:
        """The process runs. The orchestrator restarts it when this fails."""
        return {"status": "ok"}

    @app.get("/health/ready", include_in_schema=False)
    def ready(response: Response) -> dict[str, str]:
        """The database answers. The load balancer stops sending traffic when this fails."""
        if services.db.is_ready():
            return {"status": "ok"}
        response.status_code = 503
        return {"status": "database unavailable"}

    if settings.environment != "production":

        @app.get("/docs", include_in_schema=False)
        def explorer() -> Response:
            page = get_swagger_ui_html(openapi_url="/openapi.json", title="Mini Core Bank API")
            page.headers["Content-Security-Policy"] = _EXPLORER_POLICY
            return page

    @app.get("/", include_in_schema=False)
    def home() -> RedirectResponse:
        return RedirectResponse("/console/")

    @app.get("/console/", include_in_schema=False)
    def console() -> FileResponse:
        return FileResponse(WEB_FOLDER / "index.html")

    app.mount("/console", StaticFiles(directory=WEB_FOLDER / "static"), name="console")
    return app
