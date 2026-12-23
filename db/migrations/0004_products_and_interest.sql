-- Product parameters, the two-person approval flow and daily interest.

-- Values are never overwritten. A new row takes effect from its date.
CREATE TABLE bank.product_parameters (
    product_code     text           NOT NULL,
    product_version  smallint       NOT NULL,
    name             text           NOT NULL,
    value            numeric(20, 6) NOT NULL,
    effective_from   date           NOT NULL,
    change_id        uuid           NOT NULL,
    PRIMARY KEY (product_code, product_version, name, effective_from)
);

CREATE TABLE bank.parameter_changes (
    id               uuid PRIMARY KEY,
    product_code     text           NOT NULL,
    product_version  smallint       NOT NULL,
    name             text           NOT NULL,
    value            numeric(20, 6) NOT NULL,
    effective_from   date           NOT NULL,
    reason           text           NOT NULL CHECK (length(reason) BETWEEN 5 AND 500),
    status           text           NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'approved', 'rejected')),
    requested_by     uuid           NOT NULL REFERENCES bank.users (id),
    requested_at     timestamptz    NOT NULL,
    decided_by       uuid           REFERENCES bank.users (id),
    decided_at       timestamptz,
    CONSTRAINT parameter_changes_decision
        CHECK ((status = 'pending') = (decided_by IS NULL) AND (decided_by IS NULL) = (decided_at IS NULL)),
    -- Separation of duties: nobody approves their own request.
    CONSTRAINT parameter_changes_two_people CHECK (decided_by <> requested_by)
);

ALTER TABLE bank.product_parameters
    ADD CONSTRAINT product_parameters_change_fkey
    FOREIGN KEY (change_id) REFERENCES bank.parameter_changes (id);

CREATE TRIGGER product_parameters_immutable BEFORE UPDATE OR DELETE ON bank.product_parameters
    FOR EACH ROW EXECUTE FUNCTION bank.reject_change();

-- One row for each account and day. The primary key makes a rerun safe.
CREATE TABLE bank.interest_accruals (
    account_id       uuid           NOT NULL REFERENCES bank.accounts (id),
    accrual_date     date           NOT NULL,
    balance          numeric(20, 2) NOT NULL,
    amount           numeric(20, 5) NOT NULL CHECK (amount >= 0),
    transaction_id   uuid           REFERENCES bank.transactions (id),
    -- Set once, when the interest is paid or charged.
    paid_by          uuid           REFERENCES bank.transactions (id),
    PRIMARY KEY (account_id, accrual_date),
    CONSTRAINT interest_accruals_posted CHECK ((amount > 0) = (transaction_id IS NOT NULL))
);

CREATE INDEX interest_accruals_unpaid_idx ON bank.interest_accruals (account_id)
    WHERE paid_by IS NULL;

CREATE FUNCTION bank.allow_only_payment_link() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.paid_by IS NOT NULL OR NEW.paid_by IS NULL
       OR (NEW.account_id, NEW.accrual_date, NEW.balance, NEW.amount, NEW.transaction_id)
          IS DISTINCT FROM
          (OLD.account_id, OLD.accrual_date, OLD.balance, OLD.amount, OLD.transaction_id) THEN
        RAISE EXCEPTION 'an accrual can only be marked as paid, once'
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER interest_accruals_update BEFORE UPDATE ON bank.interest_accruals
    FOR EACH ROW EXECUTE FUNCTION bank.allow_only_payment_link();
CREATE TRIGGER interest_accruals_no_delete BEFORE DELETE ON bank.interest_accruals
    FOR EACH ROW EXECUTE FUNCTION bank.reject_change();

-- Which business days the end-of-day job has finished.
CREATE TABLE bank.business_days (
    business_date     date PRIMARY KEY,
    accounts_accrued  integer     NOT NULL,
    interest_paid     boolean     NOT NULL,
    completed_at      timestamptz NOT NULL
);
