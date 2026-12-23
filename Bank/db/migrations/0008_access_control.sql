-- Least privilege and row-level security.

-- The application may add to history but not change it, even if its code is compromised.
GRANT SELECT, INSERT ON
    bank.transactions, bank.postings, bank.product_parameters, bank.handled_events,
    bank.business_days
    TO bank_app;
GRANT SELECT, INSERT ON bank.audit_log TO bank_app;
GRANT SELECT, INSERT ON bank.customers TO bank_app;
GRANT SELECT, INSERT ON bank.accounts TO bank_app;
GRANT UPDATE (status, closed_on) ON bank.accounts TO bank_app;
GRANT SELECT, INSERT ON bank.balances TO bank_app;
GRANT UPDATE (balance, updated_at) ON bank.balances TO bank_app;
GRANT SELECT, INSERT ON bank.users TO bank_app;
GRANT UPDATE (password_hash, is_active, failed_attempts, locked_until, token_version)
    ON bank.users TO bank_app;
GRANT SELECT, INSERT ON bank.parameter_changes TO bank_app;
GRANT UPDATE (status, decided_by, decided_at) ON bank.parameter_changes TO bank_app;
GRANT SELECT, INSERT ON bank.interest_accruals TO bank_app;
GRANT UPDATE (paid_by) ON bank.interest_accruals TO bank_app;
GRANT SELECT, INSERT ON bank.outbox TO bank_app;
GRANT UPDATE (published_at, attempts, last_error) ON bank.outbox TO bank_app;
GRANT SELECT, INSERT ON bank.aml_alerts TO bank_app;
GRANT UPDATE (status, decided_by, decided_at, decision_note) ON bank.aml_alerts TO bank_app;
GRANT SELECT ON bank.trial_balance, bank.balance_mismatches TO bank_app;
GRANT USAGE ON SEQUENCE bank.account_number_seq TO bank_app;

-- Analysts see the books, never passwords or encrypted tax numbers.
GRANT SELECT ON
    bank.accounts, bank.balances, bank.transactions, bank.postings, bank.interest_accruals,
    bank.product_parameters, bank.business_days, bank.trial_balance, bank.balance_mismatches
    TO bank_readonly;

-- Row-level security. When the API serves a customer it sets app.customer_id for the
-- database transaction, and other customers' rows disappear. Staff requests and jobs
-- leave it empty. The posting engine also leaves it empty, because a transfer must reach
-- the receiving account; it checks ownership in code first.
CREATE FUNCTION bank.current_customer() RETURNS uuid
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.customer_id', true), '')::uuid
$$;

ALTER TABLE bank.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE bank.accounts  ENABLE ROW LEVEL SECURITY;
ALTER TABLE bank.balances  ENABLE ROW LEVEL SECURITY;
ALTER TABLE bank.postings  ENABLE ROW LEVEL SECURITY;

CREATE POLICY own_customer ON bank.customers
    USING (bank.current_customer() IS NULL OR id = bank.current_customer());
CREATE POLICY own_accounts ON bank.accounts
    USING (bank.current_customer() IS NULL OR customer_id = bank.current_customer());
CREATE POLICY own_balances ON bank.balances
    USING (bank.current_customer() IS NULL
           OR EXISTS (SELECT FROM bank.accounts a WHERE a.id = account_id));
CREATE POLICY own_postings ON bank.postings
    USING (bank.current_customer() IS NULL
           OR EXISTS (SELECT FROM bank.accounts a WHERE a.id = account_id));
