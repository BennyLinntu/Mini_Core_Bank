-- People. A customer is a client of the bank; a user is a login.

CREATE TABLE bank.customers (
    id                    uuid PRIMARY KEY,
    full_name             text        NOT NULL CHECK (length(full_name) BETWEEN 1 AND 200),
    email                 text        NOT NULL CHECK (email = lower(email) AND email LIKE '%_@_%'),
    -- Encrypted by the application with AES-256-GCM. The database never sees the value.
    tax_number_encrypted  bytea,
    tax_number_last3      char(3),
    -- New Zealand resident withholding tax rate chosen by the customer.
    withholding_rate      numeric(5, 4) NOT NULL
                          CHECK (withholding_rate IN (0.105, 0.175, 0.30, 0.33, 0.39, 0.45)),
    created_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT customers_email_key UNIQUE (email),
    -- Without a tax number the non-declaration rate applies.
    CONSTRAINT customers_rate_needs_tax_number
        CHECK (tax_number_encrypted IS NOT NULL OR withholding_rate = 0.45)
);

CREATE TABLE bank.users (
    id               uuid PRIMARY KEY,
    username         text        NOT NULL CHECK (username = lower(username)),
    password_hash    text        NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    role             text        NOT NULL
                     CHECK (role IN ('customer', 'teller', 'operations', 'compliance', 'auditor')),
    customer_id      uuid        REFERENCES bank.customers (id),
    is_active        boolean     NOT NULL DEFAULT true,
    failed_attempts  smallint    NOT NULL DEFAULT 0,
    locked_until     timestamptz,
    -- Raising this number makes every issued token invalid.
    token_version    integer     NOT NULL DEFAULT 1,
    created_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT users_username_key UNIQUE (username),
    CONSTRAINT users_customer_link CHECK ((role = 'customer') = (customer_id IS NOT NULL))
);

CREATE INDEX users_customer_idx ON bank.users (customer_id) WHERE customer_id IS NOT NULL;
