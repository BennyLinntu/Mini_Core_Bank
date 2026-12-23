"""Sample data. It uses the real services with a clock that moves through 90 days."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

from bank import container
from bank.config import Settings
from bank.domain.clock import FixedClock, SystemClock
from bank.domain.errors import Conflict
from bank.security.permissions import Actor, Role

DAYS = 90
STAFF = {
    "tina.teller": Role.TELLER,
    "omar.operations": Role.OPERATIONS,
    "olivia.operations": Role.OPERATIONS,
    "carl.compliance": Role.COMPLIANCE,
    "ada.auditor": Role.AUDITOR,
}


def seed(settings: Settings, password: str) -> dict[str, object]:
    today = SystemClock(settings.zone).today()
    clock = FixedClock(datetime.now(UTC), settings.zone)

    def go_to(days_ago: int) -> None:
        local = datetime.combine(today - timedelta(days=days_ago), time(10), settings.zone)
        clock.moment = local.astimezone(UTC)

    services = container.build(settings, clock=clock)
    services.db.open()
    try:
        with services.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise Conflict("The database already has users. Demo data needs an empty one.")
        go_to(DAYS)
        staff = {
            name: Actor(services.authentication.create_staff(name, password, role), name, role)
            for name, role in STAFF.items()
        }
        teller = staff["tina.teller"]
        customers = services.customers
        payments = services.payments

        def register(first: str, tax_number: str | None, rate: str | None) -> tuple[Actor, UUID]:
            customer_id = customers.register(
                teller,
                full_name=f"{first} Example",
                email=f"{first.lower()}@example.com",
                username=first.lower(),
                password=password,
                tax_number=tax_number,
                withholding_rate=Decimal(rate) if rate else None,
            )
            with services.db.transaction() as conn:
                row = conn.execute(
                    "SELECT id FROM users WHERE customer_id = %s", [customer_id]
                ).fetchone()
            assert row is not None  # noqa: S101 - register creates the user
            return Actor(row["id"], first.lower(), Role.CUSTOMER, customer_id), customer_id

        def open_account(customer: UUID, product: str, name: str, overdraft: str = "0.00") -> UUID:
            return customers.open_account(
                teller,
                customer_id=customer,
                product_code=product,
                product_version=None,
                name=name,
                overdraft_limit=Decimal(overdraft),
            ).id

        alice, alice_id = register("Alice", "012345678", "0.33")
        bob, bob_id = register("Bob", None, None)
        alice_daily = open_account(alice_id, "everyday", "Everyday", "500.00")
        alice_savings = open_account(alice_id, "savings", "House deposit")
        bob_daily = open_account(bob_id, "everyday", "Everyday")

        with services.db.transaction() as conn:
            numbers = {
                row["id"]: row["number"]
                for row in conn.execute("SELECT id, number FROM accounts WHERE NOT is_internal")
            }

        def transfer(actor: Actor, source: UUID, target: str, amount: str, text: str) -> None:
            payments.transfer(
                actor,
                source_id=source,
                target_number=target,
                amount=Decimal(amount),
                description=text,
                key=f"demo-{text}-{clock.today()}",
            )

        def deposit(account: UUID, amount: str) -> UUID:
            return payments.deposit(
                teller,
                account_id=account,
                amount=Decimal(amount),
                key=f"demo-{account}-{clock.today()}",
            ).id

        deposit(alice_daily, "8200.00")
        go_to(DAYS - 1)
        transfer(alice, alice_daily, numbers[alice_savings], "6000.00", "Start saving")
        loan, _ = customers.open_loan(
            teller,
            customer_id=bob_id,
            pay_to_account_id=bob_daily,
            amount=Decimal("5000.00"),
            name="Car loan",
            key="demo-loan-bob",
        )
        for days_ago in range(DAYS - 2, 4, -1):
            go_to(days_ago)
            services.interest.run_missing_days()
            day = clock.today().day
            if day == 15:
                deposit(alice_daily, "4100.00")
                transfer(alice, alice_daily, numbers[alice_savings], "750.00", "Monthly saving")
            if day == 16:
                transfer(alice, alice_daily, numbers[bob_daily], "620.00", "Rent share")
            if day == 20:
                transfer(bob, bob_daily, loan.number, "450.00", "Loan repayment")
        go_to(4)
        services.interest.run_missing_days()
        mistake = deposit(bob_daily, "90.00")
        payments.reverse(
            staff["omar.operations"],
            transaction_id=mistake,
            reason="Deposit entered on the wrong account",
            key="demo-reversal",
        )
        for days_ago in (3, 2, 1):  # Three deposits below the reporting limit, on purpose.
            go_to(days_ago)
            services.interest.run_missing_days()
            deposit(bob_daily, "4900.00")
        change = services.product_changes.request(
            staff["omar.operations"],
            product_code="savings",
            product_version=2,
            name="tier_1_rate",
            value=Decimal("0.0325"),
            effective_from=today + timedelta(days=7),
            reason="Follow the market rate",
        )
        go_to(0)
        services.interest.run_missing_days()
        events = services.relay.deliver_pending(limit=100_000)
        report = services.reconciliation.run()
        return {
            "logins": [*STAFF, "alice", "bob"],
            "pending_parameter_change": str(change),
            "events_delivered": events,
            "reconciliation_passed": report.passed,
        }
    finally:
        services.db.close()
