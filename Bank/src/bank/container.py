"""Builds the services once and connects them. No framework is needed for this."""

from dataclasses import dataclass
from datetime import timedelta

from bank.config import Settings
from bank.domain.clock import Clock, SystemClock
from bank.security.encryption import FieldCipher
from bank.services.aml import AlertService, TransactionMonitor
from bank.services.authentication import AuthenticationService
from bank.services.customers import CustomerService
from bank.services.interest import InterestService
from bank.services.payments import PaymentService
from bank.services.posting import PostingEngine
from bank.services.product_changes import ProductChangeService
from bank.services.reconciliation import ReconciliationService
from bank.services.relay import OutboxRelay
from bank.storage.database import Database


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    db: Database
    clock: Clock
    authentication: AuthenticationService
    customers: CustomerService
    payments: PaymentService
    interest: InterestService
    product_changes: ProductChangeService
    alerts: AlertService
    reconciliation: ReconciliationService
    relay: OutboxRelay


def build(settings: Settings, *, clock: Clock | None = None) -> Container:
    clock = clock or SystemClock(settings.zone)
    db = Database(settings.database_url.get_secret_value(), pool_size=settings.pool_size)
    engine = PostingEngine(clock)
    return Container(
        settings=settings,
        db=db,
        clock=clock,
        authentication=AuthenticationService(
            db=db,
            clock=clock,
            jwt_secret=settings.jwt_secret.get_secret_value(),
            token_lifetime=timedelta(minutes=settings.access_token_minutes),
            max_failed=settings.max_failed_logins,
            lockout=timedelta(minutes=settings.lockout_minutes),
        ),
        customers=CustomerService(db, engine, clock, FieldCipher(settings.encryption_key_bytes)),
        payments=PaymentService(db, engine, clock),
        interest=InterestService(db, engine, clock),
        product_changes=ProductChangeService(db, clock),
        alerts=AlertService(db, clock),
        reconciliation=ReconciliationService(db),
        relay=OutboxRelay(db, [TransactionMonitor(clock)]),
    )
