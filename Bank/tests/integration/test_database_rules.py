"""The database protects the ledger even when the application is wrong or compromised."""

from uuid import uuid4

import psycopg
import pytest
from psycopg import errors

from bank.storage.accounts import CASH, FEE_INCOME, INTEREST_EXPENSE
from bank.storage.migrations import Migration, load_migrations, migrate


@pytest.fixture
def api(db_url):
    with psycopg.connect(db_url, autocommit=True, options="-c search_path=bank") as conn:
        yield conn


def insert_transaction(conn, postings, *, count=None):
    transaction_id = uuid4()
    with conn.transaction():
        conn.execute(
            "INSERT INTO transactions (id, idempotency_key, request_hash, kind, value_date, "
            "booked_at, posting_count) VALUES (%s, %s, %s, 'transfer', '2026-01-01', now(), %s)",
            [transaction_id, str(transaction_id), "0" * 64, count or max(len(postings), 2)],
        )
        for account, direction, amount in postings:
            insert_posting(conn, transaction_id, account, direction, amount)
    return transaction_id


def insert_posting(conn, transaction_id, account, direction, amount):
    conn.execute(
        "INSERT INTO postings (transaction_id, account_id, direction, amount) "
        "VALUES (%s, %s, %s, %s)",
        [transaction_id, account, direction, amount],
    )


GOOD = [(CASH, "D", "10.00"), (FEE_INCOME, "C", "10.00")]


def test_a_balanced_transaction_is_accepted(api):
    insert_transaction(api, GOOD)
    assert api.execute("SELECT count(*) FROM postings").fetchone() == (2,)


@pytest.mark.parametrize(
    "postings",
    [
        [(CASH, "D", "10.00"), (FEE_INCOME, "C", "9.99")],
        [(CASH, "D", "10.00")],
        [],
        [(CASH, "D", "10.00"), (FEE_INCOME, "D", "10.00")],
    ],
    ids=["different totals", "one side missing", "no postings", "two debits"],
)
def test_an_unbalanced_transaction_cannot_be_committed(api, postings):
    with pytest.raises(errors.CheckViolation, match="not balanced"):
        insert_transaction(api, postings)
    assert api.execute("SELECT count(*) FROM transactions").fetchone() == (0,)


def test_nothing_can_be_added_to_an_old_transaction(api):
    old = insert_transaction(api, GOOD)

    def add_a_balanced_pair():
        with api.transaction():
            for account, direction, amount in GOOD:
                insert_posting(api, old, account, direction, amount)

    with pytest.raises(errors.CheckViolation, match="4 of 2 postings"):
        add_a_balanced_pair()


@pytest.mark.parametrize("amount", ["0", "-1.00"])
def test_amounts_are_positive(api, amount):
    with pytest.raises(errors.CheckViolation):
        insert_transaction(api, [(CASH, "D", amount), (FEE_INCOME, "C", amount)])


def test_fractions_of_a_cent_stay_on_accrual_accounts(api):
    with pytest.raises(errors.CheckViolation, match="too many decimals"):
        insert_transaction(api, [(INTEREST_EXPENSE, "D", "0.001"), (CASH, "C", "0.001")])


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE postings SET amount = 1",
        "DELETE FROM postings",
        "UPDATE transactions SET description = 'x'",
        "DELETE FROM transactions",
        "DELETE FROM audit_log",
        "TRUNCATE postings CASCADE",
        "UPDATE accounts SET overdraft_limit = 1000000",
        "UPDATE balances SET floor = -1000000",
        "UPDATE users SET role = 'auditor'",
        "ALTER TABLE postings DISABLE TRIGGER ALL",
        "DROP TABLE postings",
        "SELECT * FROM public.schema_migrations",
    ],
)
def test_the_api_login_has_no_right_to(api, statement):
    with pytest.raises(errors.InsufficientPrivilege):
        api.execute(statement)


@pytest.mark.parametrize("table", ["transactions", "postings"])
@pytest.mark.parametrize("statement", ["DELETE FROM {}", "TRUNCATE {} CASCADE"])
def test_even_an_administrator_cannot_change_history_by_accident(api, owner, table, statement):
    insert_transaction(api, GOOD)
    with pytest.raises(errors.RestrictViolation, match="history cannot be changed"):
        owner.execute(statement.format(table))


def test_a_balance_cannot_go_below_its_floor(world):
    account = world.account(world.customer("alice"), opening="50.00")
    with pytest.raises(errors.CheckViolation), world.bank.db.transaction() as conn:
        conn.execute("UPDATE balances SET balance = -0.01 WHERE account_id = %s", [account])


def test_row_level_security_hides_other_customers(world):
    alice, bob = world.customer("alice"), world.customer("bob")
    mine = world.account(alice, opening="10.00")
    world.account(bob, opening="20.00")
    with world.bank.db.transaction(customer_id=alice.customer_id) as conn:
        # These queries have no WHERE clause, as if a developer forgot it.
        assert [r["id"] for r in conn.execute("SELECT id FROM accounts")] == [mine]
        assert [r["account_id"] for r in conn.execute("SELECT account_id FROM balances")] == [mine]
        assert {r["account_id"] for r in conn.execute("SELECT account_id FROM postings")} == {mine}
        assert len(conn.execute("SELECT id FROM customers").fetchall()) == 1
    with world.bank.db.transaction() as conn:  # The setting ends with its transaction.
        assert len(conn.execute("SELECT id FROM accounts WHERE NOT is_internal").fetchall()) == 2


def test_tax_numbers_are_encrypted(world, owner):
    customer = world.customer("alice")
    row = owner.execute(
        "SELECT tax_number_encrypted, tax_number_last3, customers::text FROM customers"
    ).fetchone()
    assert b"012345678" not in row[0]
    assert "012345678" not in row[2]
    assert row[1] == "678"
    cipher = world.bank.customers.cipher
    context = f"customer:{customer.customer_id}:tax_number"
    assert cipher.decrypt(row[0], context=context) == "012345678"


def test_migrations_run_once_and_notice_edits(server, database, tmp_path):
    from psycopg.conninfo import make_conninfo

    from tests.conftest import SERVER

    url = make_conninfo(SERVER, dbname=database)
    assert migrate(url) == []
    for migration in load_migrations():
        (tmp_path / f"{migration.version}.sql").write_text(migration.sql + "\n-- edited")
    with pytest.raises(RuntimeError, match="was edited"):
        migrate(url, tmp_path)
    assert Migration("1", "a").checksum != Migration("1", "b").checksum
