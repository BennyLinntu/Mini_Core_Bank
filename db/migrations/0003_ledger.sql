-- The ledger. The database enforces the accounting rules, so a bug in the application
-- cannot store an unbalanced transaction, change history or overdraw an account.

CREATE SEQUENCE bank.account_number_seq START 100000001;

CREATE TABLE bank.accounts (
    id               uuid PRIMARY KEY,
    number           text        NOT NULL,
    name             text        NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
    category         text        NOT NULL
                     CHECK (category IN ('asset', 'liability', 'equity', 'income', 'expense')),
    is_internal      boolean     NOT NULL,
    customer_id      uuid        REFERENCES bank.customers (id),
    product_code     text,
    product_version  smallint,
    currency         char(3)     NOT NULL DEFAULT 'NZD' CHECK (currency = 'NZD'),
    -- Decimal places allowed on this account. Accrual accounts keep five.
    scale            smallint    NOT NULL DEFAULT 2 CHECK (scale IN (2, 5)),
    overdraft_limit  numeric(14, 2) NOT NULL DEFAULT 0 CHECK (overdraft_limit >= 0),
    status           text        NOT NULL DEFAULT 'active'
                     CHECK (status IN ('active', 'frozen', 'closed')),
    opened_on        date        NOT NULL,
    closed_on        date,
    CONSTRAINT accounts_number_key UNIQUE (number),
    CONSTRAINT accounts_owner CHECK (is_internal = (customer_id IS NULL)),
    CONSTRAINT accounts_product CHECK (is_internal = (product_code IS NULL)),
    CONSTRAINT accounts_version CHECK ((product_code IS NULL) = (product_version IS NULL)),
    CONSTRAINT accounts_closed CHECK ((status = 'closed') = (closed_on IS NOT NULL))
);

CREATE INDEX accounts_customer_idx ON bank.accounts (customer_id) WHERE customer_id IS NOT NULL;

-- One row for each customer account. This row is also the lock for the account.
-- Internal accounts have no row: every transaction would wait for the same lock.
CREATE TABLE bank.balances (
    account_id  uuid PRIMARY KEY REFERENCES bank.accounts (id),
    balance     numeric(20, 2) NOT NULL DEFAULT 0,
    -- The lowest balance allowed. It is the last line of defence against overdrawing.
    floor       numeric(20, 2) NOT NULL DEFAULT 0 CHECK (floor <= 0),
    updated_at  timestamptz    NOT NULL DEFAULT now(),
    CONSTRAINT balances_not_below_floor CHECK (balance >= floor)
);

CREATE TABLE bank.transactions (
    id               uuid PRIMARY KEY,
    -- Prefixed with the caller's id, so callers cannot see or block each other's keys.
    idempotency_key  text        NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 200),
    request_hash     char(64)    NOT NULL,
    kind             text        NOT NULL CHECK (kind IN (
                         'cash_deposit', 'cash_withdrawal', 'transfer', 'loan_disbursement',
                         'interest_accrual', 'interest_payment', 'reversal')),
    description      text        NOT NULL DEFAULT '' CHECK (length(description) <= 140),
    value_date       date        NOT NULL,
    booked_at        timestamptz NOT NULL,
    created_by       uuid        REFERENCES bank.users (id),
    reverses_id      uuid        REFERENCES bank.transactions (id),
    -- Fixed at creation, so that no posting can be added to a transaction later.
    posting_count    smallint    NOT NULL CHECK (posting_count >= 2),
    CONSTRAINT transactions_idempotency_key UNIQUE (idempotency_key),
    -- A transaction can be reversed once.
    CONSTRAINT transactions_reversed_once UNIQUE (reverses_id),
    CONSTRAINT transactions_reversal CHECK ((kind = 'reversal') = (reverses_id IS NOT NULL))
);

CREATE INDEX transactions_value_date_idx ON bank.transactions (value_date);

CREATE TABLE bank.postings (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_id  uuid           NOT NULL REFERENCES bank.transactions (id),
    account_id      uuid           NOT NULL REFERENCES bank.accounts (id),
    direction       char(1)        NOT NULL CHECK (direction IN ('D', 'C')),
    amount          numeric(20, 5) NOT NULL CHECK (amount > 0),
    -- Filled for customer accounts, so that a statement needs no recalculation.
    balance_after   numeric(20, 2)
);

CREATE INDEX postings_account_idx ON bank.postings (account_id, id DESC);
CREATE INDEX postings_transaction_idx ON bank.postings (transaction_id);

-- Rule 1: debits equal credits and no posting is missing or extra. Checked at commit,
-- when all postings are present.
CREATE FUNCTION bank.check_transaction_balanced() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    -- The trigger says which column holds the transaction id.
    target   uuid := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
    lines    integer;
    mismatch numeric;
    expected smallint;
BEGIN
    SELECT posting_count INTO expected FROM bank.transactions WHERE id = target;
    SELECT count(*), coalesce(sum(CASE direction WHEN 'D' THEN amount ELSE -amount END), 0)
      INTO lines, mismatch
      FROM bank.postings
     WHERE transaction_id = target;
    IF lines IS DISTINCT FROM expected OR mismatch <> 0 THEN
        RAISE EXCEPTION 'transaction % is not balanced: % of % postings, difference %',
            target, lines, expected, mismatch
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER transactions_balanced
    AFTER INSERT ON bank.transactions
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION bank.check_transaction_balanced('id');

CREATE CONSTRAINT TRIGGER postings_balanced
    AFTER INSERT ON bank.postings
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION bank.check_transaction_balanced('transaction_id');

-- Rule 2: customers see whole cents. Only accrual accounts may hold smaller amounts.
CREATE FUNCTION bank.check_posting_scale() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    allowed smallint;
BEGIN
    SELECT scale INTO allowed FROM bank.accounts WHERE id = NEW.account_id;
    IF NEW.amount <> round(NEW.amount, allowed) THEN
        RAISE EXCEPTION 'amount % has too many decimals for account %', NEW.amount, NEW.account_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER postings_scale
    BEFORE INSERT ON bank.postings
    FOR EACH ROW EXECUTE FUNCTION bank.check_posting_scale();

-- Rule 3: history cannot be changed. Mistakes are fixed with a reversal.
CREATE TRIGGER transactions_immutable BEFORE UPDATE OR DELETE ON bank.transactions
    FOR EACH ROW EXECUTE FUNCTION bank.reject_change();
CREATE TRIGGER transactions_no_truncate BEFORE TRUNCATE ON bank.transactions
    FOR EACH STATEMENT EXECUTE FUNCTION bank.reject_change();
CREATE TRIGGER postings_immutable BEFORE UPDATE OR DELETE ON bank.postings
    FOR EACH ROW EXECUTE FUNCTION bank.reject_change();
CREATE TRIGGER postings_no_truncate BEFORE TRUNCATE ON bank.postings
    FOR EACH STATEMENT EXECUTE FUNCTION bank.reject_change();

-- The bank's own accounts. The numbers follow a common chart of accounts:
-- 1 assets, 2 liabilities, 4 income, 5 expenses.
INSERT INTO bank.accounts (id, number, name, category, is_internal, scale, opened_on) VALUES
    ('00000000-0000-0000-0000-000000001000', '1000', 'Cash',                          'asset',     true, 2, '2000-01-01'),
    ('00000000-0000-0000-0000-000000001200', '1200', 'Accrued interest receivable',   'asset',     true, 5, '2000-01-01'),
    ('00000000-0000-0000-0000-000000002100', '2100', 'Accrued interest payable',      'liability', true, 5, '2000-01-01'),
    ('00000000-0000-0000-0000-000000002200', '2200', 'Withholding tax payable',       'liability', true, 2, '2000-01-01'),
    ('00000000-0000-0000-0000-000000004000', '4000', 'Loan interest income',          'income',    true, 5, '2000-01-01'),
    ('00000000-0000-0000-0000-000000004100', '4100', 'Fee income',                    'income',    true, 2, '2000-01-01'),
    ('00000000-0000-0000-0000-000000005000', '5000', 'Deposit interest expense',      'expense',   true, 5, '2000-01-01');
