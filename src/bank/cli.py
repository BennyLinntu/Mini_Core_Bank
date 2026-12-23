"""Command line for operators: `bank --help`."""

import base64
import json
import logging
import secrets
import signal
import threading
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer

from bank import container, demo
from bank.config import get_settings
from bank.observability import logs
from bank.products.registry import get_product, latest_product
from bank.products.simulator import simulate as run_simulation
from bank.security.permissions import Role
from bank.storage import migrations

app = typer.Typer(
    no_args_is_help=True,
    help="Mini Core Bank operations.",
    pretty_exceptions_enable=False,  # Rich tracebacks can print local variables, such as secrets.
)


@app.command()
def init_env(
    path: Path = Path(".env"), template: Path = Path(".env.example"), force: bool = False
) -> None:
    """Create .env from the template with new random secrets."""
    if path.exists() and not force:
        typer.echo(f"{path} already exists. Nothing was changed.")
        return
    text = template.read_text(encoding="utf-8")
    for name in ("OWNER_PASSWORD", "API_PASSWORD", "JWT_SECRET", "DEMO_PASSWORD"):
        text = text.replace(f"<{name}>", secrets.token_urlsafe(32))
    text = text.replace("<FIELD_KEY>", base64.b64encode(secrets.token_bytes(32)).decode())
    path.touch(mode=0o600)
    path.write_text(text, encoding="utf-8", newline="\n")
    typer.echo(f"Wrote {path} with new secrets.")


@app.command()
def migrate() -> None:
    """Apply database migrations."""
    settings = get_settings()
    url = settings.migration_database_url or settings.database_url
    applied = migrations.migrate(url.get_secret_value())
    typer.echo(f"Applied: {', '.join(applied) or 'nothing, already up to date'}")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the API and the web console."""
    import uvicorn

    uvicorn.run(
        "bank.api.app:create_app",
        factory=True,
        host=host,
        port=port,
        log_config=None,
        server_header=False,
    )


@app.command()
def worker(every_seconds: Annotated[float, typer.Option(min=0.1)] = 1.0) -> None:
    """Deliver events until stopped."""
    services = container.build(get_settings())
    logs.configure(services.settings.log_level)
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    services.db.open()
    try:
        while not stop.is_set():
            try:
                services.relay.deliver_pending()
            except Exception:  # Keep running through a database restart.
                logging.getLogger("bank.worker").exception("delivery round failed")
            stop.wait(every_seconds)
    finally:
        services.db.close()


@app.command()
def run_days() -> None:
    """Accrue and pay interest for every unfinished business day."""
    services = container.build(get_settings())
    logs.configure(services.settings.log_level)
    services.db.open()
    try:
        reports = services.interest.run_missing_days()
    finally:
        services.db.close()
    typer.echo(f"Completed {len(reports)} business days.")


@app.command()
def reconcile() -> None:
    """Check the books. The exit code is 1 when a check fails."""
    services = container.build(get_settings())
    services.db.open()
    try:
        report = services.reconciliation.run()
    finally:
        services.db.close()
    for check in report.checks:
        typer.echo(f"{'PASS' if check.passed else 'FAIL'}  {check.name}: {check.detail}")
    raise typer.Exit(0 if report.passed else 1)


@app.command()
def create_staff(
    username: str,
    role: Role,
    password: Annotated[str, typer.Option(prompt=True, confirmation_prompt=True, hide_input=True)],
) -> None:
    """Create a staff login. Customers are created by a teller."""
    if role is Role.CUSTOMER:
        raise typer.BadParameter("a teller registers customers through the API")
    services = container.build(get_settings())
    services.db.open()
    try:
        services.authentication.create_staff(username, password, role)
    finally:
        services.db.close()
    typer.echo(f"Created {username} with the role {role}.")


@app.command()
def seed_demo(password: Annotated[str, typer.Option(envvar="BANK_DEMO_PASSWORD")]) -> None:
    """Fill an empty database with 90 days of sample activity."""
    settings = get_settings()
    if settings.environment == "production":
        raise typer.BadParameter("demo data is not allowed in production")
    typer.echo(json.dumps(demo.seed(settings, password), indent=2))


@app.command()
def simulate(
    product: str,
    version: int | None = None,
    balance: str = "10000.00",
    days: Annotated[int, typer.Option(min=1, max=3650)] = 90,
    start: Annotated[str, typer.Option(help="YYYY-MM-DD")] = "2026-01-01",
) -> None:
    """Run a product in memory, without a database, and print the result."""
    chosen = get_product(product, version) if version else latest_product(product)
    result = run_simulation(
        chosen, start=date.fromisoformat(start), days=days, opening_balance=Decimal(balance)
    )
    for row in result.days:
        if row.events:
            typer.echo(f"{row.day}  balance {row.balance:>14}  {'; '.join(row.events)}")
    typer.echo(f"{chosen.name} v{chosen.version}: interest {result.interest} over {days} days")


if __name__ == "__main__":
    app()
