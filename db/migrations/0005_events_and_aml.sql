-- Events leave the ledger through an outbox, written in the same database transaction.

CREATE TABLE bank.outbox (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    topic         text        NOT NULL,
    payload       jsonb       NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    published_at  timestamptz,
    attempts      smallint    NOT NULL DEFAULT 0,
    last_error    text
);

CREATE INDEX outbox_pending_idx ON bank.outbox (id) WHERE published_at IS NULL;

-- Delivery is at least once, so every consumer remembers what it has handled.
CREATE TABLE bank.handled_events (
    consumer    text        NOT NULL,
    event_id    bigint      NOT NULL REFERENCES bank.outbox (id),
    handled_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (consumer, event_id)
);

CREATE TABLE bank.aml_alerts (
    id              uuid PRIMARY KEY,
    rule            text        NOT NULL,
    severity        text        NOT NULL CHECK (severity IN ('medium', 'high')),
    account_id      uuid        NOT NULL REFERENCES bank.accounts (id),
    transaction_id  uuid        NOT NULL REFERENCES bank.transactions (id),
    details         jsonb       NOT NULL,
    status          text        NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'dismissed', 'reported')),
    -- One alert for each rule, account and day keeps the queue readable.
    dedupe_key      text        NOT NULL,
    created_at      timestamptz NOT NULL,
    decided_by      uuid        REFERENCES bank.users (id),
    decided_at      timestamptz,
    decision_note   text,
    CONSTRAINT aml_alerts_dedupe_key UNIQUE (dedupe_key),
    CONSTRAINT aml_alerts_decision CHECK (
        (status = 'open') = (decided_by IS NULL)
        AND (decided_by IS NULL) = (decided_at IS NULL)
        AND (decided_by IS NULL) = (decision_note IS NULL))
);

CREATE INDEX aml_alerts_open_idx ON bank.aml_alerts (created_at) WHERE status = 'open';
