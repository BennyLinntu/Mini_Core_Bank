"""Customers, accounts, loans and account status."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation

from bank.domain.clock import Clock
from bank.domain.errors import Conflict, InvalidRequest, NotFound
from bank.domain.ledger import Category, Journal, TransactionKind, credit, debit
from bank.domain.money import ZERO, to_cents
from bank.products.registry import get_product, latest_product
from bank.security.encryption import FieldCipher
from bank.security.passwords import hash_password
from bank.security.permissions import Actor, Permission
from bank.services.payments import scoped_key
from bank.services.posting import PostedTransaction, PostingEngine
from bank.storage import accounts, audit, journals
from bank.storage.accounts import Account
from bank.storage.database import Conn, Database, Row

NON_DECLARATION_RATE = Decimal("0.45")
WITHHOLDING_RATES = frozenset(Decimal(r) for r in ("0.105", "0.175", "0.30", "0.33", "0.39"))
MAX_OVERDRAFT = Decimal("10000.00")


@dataclass(frozen=True, slots=True)
class CustomerService:
    db: Database
    engine: PostingEngine
    clock: Clock
    cipher: FieldCipher

    def register(
        self,
        actor: Actor,
        *,
        full_name: str,
        email: str,
        username: str,
        password: str,
        tax_number: str | None,
        withholding_rate: Decimal | None,
    ) -> UUID:
        actor.require(Permission.CUSTOMERS_WRITE)
        rate = withholding_rate or NON_DECLARATION_RATE
        if tax_number is None and rate != NON_DECLARATION_RATE:
            raise InvalidRequest("A tax number is needed to choose a withholding tax rate.")
        if tax_number is not None and rate not in WITHHOLDING_RATES:
            raise InvalidRequest("That is not a withholding tax rate.")
        customer_id = uuid4()
        encrypted = (
            self.cipher.encrypt(tax_number, context=f"customer:{customer_id}:tax_number")
            if tax_number
            else None
        )
        password_hash = hash_password(password)
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO customers (id, full_name, email, tax_number_encrypted, "
                    "tax_number_last3, withholding_rate) VALUES (%s, %s, %s, %s, %s, %s)",
                    [
                        customer_id,
                        full_name,
                        email.lower(),
                        encrypted,
                        tax_number[-3:] if tax_number else None,
                        rate,
                    ],
                )
                conn.execute(
                    "INSERT INTO users (id, username, password_hash, role, customer_id) "
                    "VALUES (%s, %s, %s, 'customer', %s)",
                    [uuid4(), username.lower(), password_hash, customer_id],
                )
                self._audit(conn, actor, "customer.registered", "customer", customer_id)
        except UniqueViolation:
            raise Conflict("The email or username is already in use.") from None
        return customer_id

    def open_account(
        self,
        actor: Actor,
        *,
        customer_id: UUID,
        product_code: str,
        product_version: int | None,
        name: str,
        overdraft_limit: Decimal = ZERO,
    ) -> Account:
        actor.require(Permission.ACCOUNTS_OPEN)
        product = (
            get_product(product_code, product_version)
            if product_version
            else latest_product(product_code)
        )
        if product.category is not Category.LIABILITY:
            raise InvalidRequest("Use the loans endpoint to open a loan.")
        if overdraft_limit and product.code != "everyday":
            raise InvalidRequest("Only everyday accounts can have an overdraft.")
        if not ZERO <= overdraft_limit <= MAX_OVERDRAFT:
            raise InvalidRequest(f"The overdraft limit must be between 0 and {MAX_OVERDRAFT}.")
        with self.db.transaction() as conn:
            self._require_customer(conn, customer_id)
            account = accounts.create(
                conn,
                customer_id=customer_id,
                product=product,
                name=name,
                overdraft_limit=overdraft_limit,
                opened_on=self.clock.today(),
            )
            self._audit(
                conn,
                actor,
                "account.opened",
                "account",
                account.id,
                {
                    "product": f"{product.code}/v{product.version}",
                    "overdraft_limit": str(overdraft_limit),
                },
            )
            return account

    def open_loan(
        self,
        actor: Actor,
        *,
        customer_id: UUID,
        pay_to_account_id: UUID,
        amount: Decimal,
        name: str,
        key: str,
    ) -> tuple[Account, PostedTransaction]:
        """Create the loan account and pay the money out in one database transaction."""
        actor.require(Permission.LOANS_WRITE)
        product = latest_product("personal_loan")
        full_key = scoped_key(actor, key)
        with self.db.transaction() as conn:
            self._require_customer(conn, customer_id)
            pay_to = accounts.get(conn, pay_to_account_id)
            if pay_to.customer_id != customer_id or pay_to.ledger_category is Category.ASSET:
                raise InvalidRequest("Pay the loan into one of the customer's deposit accounts.")
            accounts.lock_balances(conn, [pay_to.id])
            if previous := journals.find_by_key(conn, full_key):
                return self._replayed_loan(conn, previous.id, pay_to, amount, full_key, actor)
            loan = accounts.create(
                conn,
                customer_id=customer_id,
                product=product,
                name=name,
                overdraft_limit=ZERO,
                opened_on=self.clock.today(),
            )
            journal = _disbursement(loan.id, pay_to.id, amount)
            posted = self.engine.post(conn, journal, key=full_key, created_by=actor.user_id)
            self._audit(conn, actor, "loan.opened", "account", loan.id, {"amount": str(amount)})
            return loan, posted

    def freeze(self, actor: Actor, account_id: UUID, reason: str) -> None:
        self._change_status(actor, account_id, "active", "frozen", reason)

    def unfreeze(self, actor: Actor, account_id: UUID, reason: str) -> None:
        self._change_status(actor, account_id, "frozen", "active", reason)

    def close(self, actor: Actor, account_id: UUID) -> None:
        """An account can close when it is empty and has no interest waiting to be paid."""
        actor.require(Permission.ACCOUNTS_OPEN)
        with self.db.transaction() as conn:
            account = self._customer_account(conn, account_id)
            balance = accounts.lock_balances(conn, [account.id])[account.id]
            if accounts.get(conn, account_id).status != "active":
                raise Conflict("Only an active account can be closed.")
            row = conn.execute(
                "SELECT coalesce(sum(amount), 0) AS unpaid FROM interest_accruals "
                "WHERE account_id = %s AND paid_by IS NULL",
                [account.id],
            ).fetchone()
            if balance != ZERO or (row and to_cents(row["unpaid"]) != ZERO):
                raise Conflict("Move the balance and wait for the interest payment first.")
            accounts.set_status(conn, account.id, "closed", self.clock.today())
            self._audit(conn, actor, "account.closed", "account", account.id)

    def _change_status(
        self, actor: Actor, account_id: UUID, old: str, new: str, reason: str
    ) -> None:
        actor.require(Permission.ACCOUNTS_FREEZE)
        with self.db.transaction() as conn:
            account = self._customer_account(conn, account_id)
            # The balance row is the account's lock, so no payment can run in between.
            accounts.lock_balances(conn, [account.id])
            if accounts.get(conn, account_id).status != old:
                raise Conflict(f"The account is not {old}.")
            accounts.set_status(conn, account.id, new)
            self._audit(conn, actor, f"account.{new}", "account", account.id, {"reason": reason})

    def _replayed_loan(
        self,
        conn: Conn,
        transaction_id: UUID,
        pay_to: Account,
        amount: Decimal,
        full_key: str,
        actor: Actor,
    ) -> tuple[Account, PostedTransaction]:
        loan_id = journals.entries_of(conn, transaction_id)[0].account_id
        journal = _disbursement(loan_id, pay_to.id, amount)
        posted = self.engine.post(conn, journal, key=full_key, created_by=actor.user_id)
        return accounts.get(conn, loan_id), posted

    @staticmethod
    def _customer_account(conn: Conn, account_id: UUID) -> Account:
        account = accounts.get(conn, account_id)
        if account.is_internal:
            raise NotFound("There is no such account.")
        return account

    @staticmethod
    def _require_customer(conn: Conn, customer_id: UUID) -> Row:
        row = conn.execute("SELECT id FROM customers WHERE id = %s", [customer_id]).fetchone()
        if row is None:
            raise NotFound("There is no such customer.")
        return row

    def _audit(
        self,
        conn: Conn,
        actor: Actor,
        action: str,
        entity: str,
        entity_id: UUID,
        details: dict[str, object] | None = None,
    ) -> None:
        audit.record(
            conn,
            at=self.clock.now(),
            actor_id=actor.user_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            details=details,
        )


def _disbursement(loan_id: UUID, pay_to_id: UUID, amount: Decimal) -> Journal:
    return Journal(
        TransactionKind.LOAN_DISBURSEMENT,
        (debit(loan_id, amount), credit(pay_to_id, amount)),
        "Loan paid out",
    )
