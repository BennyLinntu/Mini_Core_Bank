"""The posting engine. Every movement of money in the system goes through `post`."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from bank.domain.clock import Clock
from bank.domain.errors import IdempotencyConflict, NotFound, PostingRejected
from bank.domain.ledger import Entry, Journal, credit, debit, natural_change
from bank.domain.money import ZERO
from bank.observability import metrics
from bank.products.base import PostingContext, Product
from bank.products.registry import get_product
from bank.storage import accounts, journals, outbox, parameters
from bank.storage.accounts import Account
from bank.storage.database import Conn


@dataclass(frozen=True, slots=True)
class PostedTransaction:
    id: UUID
    kind: str
    value_date: date
    replayed: bool


def product_of(account: Account) -> Product:
    assert account.product_code is not None  # noqa: S101 - guaranteed by a table constraint
    assert account.product_version is not None  # noqa: S101
    return get_product(account.product_code, account.product_version)


class PostingEngine:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def post(
        self,
        conn: Conn,
        journal: Journal,
        *,
        key: str,
        created_by: UUID | None,
        value_date: date | None = None,
    ) -> PostedTransaction:
        """Post a journal once. The caller owns the database transaction.

        Order matters: look for a retry, lock, look again, check rules, then write. Checking
        rules first would refuse a retry whose first attempt had already used the money.
        """
        fingerprint = journal.fingerprint()
        if replay := self._replay(conn, key, fingerprint):
            return replay

        balances = accounts.lock_balances(conn, journal.account_ids)
        if replay := self._replay(conn, key, fingerprint):
            return replay

        involved = accounts.get_many(conn, journal.account_ids)
        if len(involved) != len(journal.account_ids):
            raise NotFound("There is no such account.")

        on = value_date or self._clock.today()
        entries = journal.entries + self._apply_rules(conn, journal, involved, balances, on)
        lines = self._new_balances(journal, entries, involved, balances)

        transaction_id = uuid4()
        inserted = journals.insert_transaction(
            conn,
            transaction_id=transaction_id,
            key=key,
            request_hash=fingerprint,
            journal=journal,
            posting_count=len(lines),
            value_date=on,
            booked_at=self._clock.now(),
            created_by=created_by,
        )
        if not inserted:
            # Another request with this key committed while we waited.
            replay = self._replay(conn, key, fingerprint)
            assert replay is not None  # noqa: S101 - the conflicting row is visible now
            return replay
        journals.insert_postings(conn, transaction_id, lines)
        for account_id, balance in balances.items():
            accounts.set_balance(conn, account_id, balance)
        outbox.add(
            conn,
            "transaction.posted",
            {
                "transaction_id": str(transaction_id),
                "kind": journal.kind,
                "value_date": on.isoformat(),
                "entries": [
                    {
                        "account_id": str(entry.account_id),
                        "direction": entry.direction,
                        "amount": str(entry.amount),
                    }
                    for entry in entries
                ],
            },
        )
        metrics.TRANSACTIONS.labels(kind=journal.kind, result="posted").inc()
        return PostedTransaction(transaction_id, journal.kind, on, replayed=False)

    def _replay(self, conn: Conn, key: str, fingerprint: str) -> PostedTransaction | None:
        stored = journals.find_by_key(conn, key)
        if stored is None:
            return None
        if stored.request_hash != fingerprint:
            raise IdempotencyConflict("Use a new key for a new request.")
        metrics.TRANSACTIONS.labels(kind=stored.kind, result="replayed").inc()
        return PostedTransaction(stored.id, stored.kind, stored.value_date, replayed=True)

    def _apply_rules(
        self,
        conn: Conn,
        journal: Journal,
        involved: dict[UUID, Account],
        balances: dict[UUID, Decimal],
        on: date,
    ) -> tuple[Entry, ...]:
        """Run the product hooks on each customer account and return the fee entries."""
        extra: list[Entry] = []
        for account in involved.values():
            if account.is_internal:
                continue
            if account.status == "closed":
                raise self._rejected(journal, "account_closed", "The account is closed.")
            if not journal.kind.customer_initiated:
                continue
            if account.status == "frozen":
                raise self._rejected(journal, "account_frozen", "The account is frozen.")
            product = product_of(account)
            context = PostingContext(
                kind=journal.kind,
                value_date=on,
                balance=balances[account.id],
                change=sum(
                    (
                        natural_change(account.ledger_category, entry)
                        for entry in journal.entries
                        if entry.account_id == account.id
                    ),
                    ZERO,
                ),
                overdraft_limit=account.overdraft_limit,
                withdrawals_this_month=journals.withdrawals_in_month(conn, account.id, on),
                parameters=parameters.effective(conn, product, on),
            )
            if rejection := product.before_posting(context):
                raise self._rejected(journal, rejection.code, rejection.detail)
            for fee in product.fees(context):
                extra += [debit(account.id, fee.amount), credit(accounts.FEE_INCOME, fee.amount)]
        return tuple(extra)

    def _new_balances(
        self,
        journal: Journal,
        entries: tuple[Entry, ...],
        involved: dict[UUID, Account],
        balances: dict[UUID, Decimal],
    ) -> list[tuple[Entry, Decimal | None]]:
        """Update `balances` in place and pair each entry with the balance after it."""
        lines: list[tuple[Entry, Decimal | None]] = []
        for entry in entries:
            if entry.account_id not in balances:
                lines.append((entry, None))
                continue
            account = involved[entry.account_id]
            balances[account.id] += natural_change(account.ledger_category, entry)
            lines.append((entry, balances[account.id]))
        for account_id, balance in balances.items():
            if balance < -involved[account_id].overdraft_limit:
                raise self._rejected(
                    journal, "insufficient_funds", "The available balance is too low."
                )
        return lines

    @staticmethod
    def _rejected(journal: Journal, code: str, detail: str) -> PostingRejected:
        metrics.TRANSACTIONS.labels(kind=journal.kind, result="rejected").inc()
        return PostingRejected(code, detail)
