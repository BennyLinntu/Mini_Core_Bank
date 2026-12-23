-- Schema, group roles and shared trigger functions.
--
-- The roles cannot log in. Login users are created outside migrations and are added to
-- one of these groups, so passwords never appear in version control.

CREATE SCHEMA IF NOT EXISTS bank;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bank_app') THEN
        CREATE ROLE bank_app NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bank_readonly') THEN
        CREATE ROLE bank_readonly NOLOGIN;
    END IF;
END
$$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA bank TO bank_app, bank_readonly;

-- Used on every table that must never change after insert.
CREATE FUNCTION bank.reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% on bank.% is not allowed: history cannot be changed', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END
$$;
