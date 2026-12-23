"""Cash, transfers and reversals."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from bank.domain.account_number import is_valid_account_number
from bank.domain.clock import Clock
from bank.domain.errors import Conflict, InvalidRequest, NotFound
from bank.domain.ledger import Direction, Journal, TransactionKind, credit, debit
from bank.security.permissions import Actor, Permission
from bank.services.posting import PostedTransaction, PostingEngine
from bank.storage import accounts, audit, journals
from bank.storage.accounts import Account
from bank.storage.database import Conn, Database


@dataclass(frozen=True, slots=True)
class PaymentService:
    db: Database
    engine: PostingEngine
    clock: Clock

    def transfer(
        self,
        actor: Actor,
        *,
        source_id: UUID,
        target_number: str,
        amount: Decimal,
        description: str,
        key: str,
    ) -> PostedTransaction:
        """Move money from the actor's own account. The target may be anyone's account."""
        actor.require(Permission.TRANSFER_OWN)
        if not is_valid_account_number(target_number):
            raise InvalidRequest("The account number is not valid. Check for a typing mistake.")
        with self.db.transaction() as conn:
            source = self._own_account(conn, actor, source_id)
            target = accounts.find_by_number(conn, target_number)
            if target is None:
                raise NotFound("There is no account with that number.")
            if target.id == source.id:
                raise InvalidRequest("Choose two different accounts.")
            journal = Journal(
                TransactionKind.TRANSFER,
                (debit(source.id, amount), credit(target.id, amount)),
                description,
            )
            return self.engine.post(
                conn, journal, key=scoped_key(actor, key), created_by=actor.user_id
            )

    def deposit(
        self, actor: Actor, *, account_id: UUID, amount: Decimal, key: str
    ) -> PostedTransaction:
        return self._cash(actor, account_id, amount, key, TransactionKind.CASH_DEPOSIT)

    def withdraw(
        self, actor: Actor, *, account_id: UUID, amount: Decimal, key: str
    ) -> PostedTransaction:
        return self._cash(actor, account_id, amount, key, TransactionKind.CASH_WITHDRAWAL)

    def reverse(
        self, actor: Actor, *, transaction_id: UUID, reason: str, key: str
    ) -> PostedTransaction:
        """Correct a mistake by posting its mirror image. The original stays in the ledger."""
        actor.require(Permission.TRANSACTIONS_REVERSE)
        with self.db.transaction() as conn:
            original = journals.get(conn, transaction_id)
            if not TransactionKind(original.kind).customer_initiated:
                raise Conflict(f"A transaction of kind {original.kind} cannot be reversed here.")
            entries = tuple(e.reversed() for e in journals.entries_of(conn, transaction_id))
            journal = Journal(
                TransactionKind.REVERSAL, entries, reason[:140], reverses_id=transaction_id
            )
            # Locking first makes a second reversal wait, then see the first one.
            accounts.lock_balances(conn, journal.account_ids)
            full_key = scoped_key(actor, key)
            if journals.find_by_key(conn, full_key) is None and _is_reversed(conn, transaction_id):
                raise Conflict("The transaction was already reversed.")
            posted = self.engine.post(conn, journal, key=full_key, created_by=actor.user_id)
            if not posted.replayed:
                audit.record(
                    conn,
                    at=self.clock.now(),
                    actor_id=actor.user_id,
                    action="transaction.reversed",
                    entity="transaction",
                    entity_id=transaction_id,
                    details={"reversal_id": str(posted.id), "reason": reason},
                )
            return posted

    def _cash(
        self, actor: Actor, account_id: UUID, amount: Decimal, key: str, kind: TransactionKind
    ) -> PostedTransaction:
        actor.require(Permission.CASH_HANDLE)
        with self.db.transaction() as conn:
            account = accounts.get(conn, account_id)
            if account.is_internal:
                raise NotFound("There is no such account.")
            inward = kind is TransactionKind.CASH_DEPOSIT
            cash_side = Direction.DEBIT if inward else Direction.CREDIT
            entries = (
                (debit(accounts.CASH, amount), credit(account.id, amount))
                if cash_side is Direction.DEBIT
                else (debit(account.id, amount), credit(accounts.CASH, amount))
            )
            return self.engine.post(
                conn, Journal(kind, entries), key=scoped_key(actor, key), created_by=actor.user_id
            )

    @staticmethod
    def _own_account(conn: Conn, actor: Actor, account_id: UUID) -> Account:
        """Someone else's account looks exactly like a missing one."""
        account = accounts.get(conn, account_id)
        if account.customer_id is None or account.customer_id != actor.customer_id:
            raise NotFound("There is no such account.")
        return account


def scoped_key(actor: Actor, key: str) -> str:
    return f"{actor.user_id}:{key}"


def _is_reversed(conn: Conn, transaction_id: UUID) -> bool:
    row = conn.execute(
        "SELECT 1 FROM transactions WHERE reverses_id = %s", [transaction_id]
    ).fetchone()
    return row is not None
