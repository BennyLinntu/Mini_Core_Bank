-- A tamper-evident record of security and staff actions. Each row stores the hash of the
-- row before it, so changing or removing a row breaks every hash that follows.

CREATE TABLE bank.audit_log (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at  timestamptz NOT NULL,
    actor_id     uuid,
    action       text        NOT NULL,
    entity       text        NOT NULL,
    entity_id    text        NOT NULL,
    details      jsonb       NOT NULL DEFAULT '{}',
    prev_hash    char(64)    NOT NULL,
    hash         char(64)    NOT NULL
);

CREATE FUNCTION bank.audit_hash(entry bank.audit_log) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT encode(sha256(convert_to(jsonb_build_array(
        entry.prev_hash,
        extract(epoch FROM entry.occurred_at)::text,
        entry.actor_id,
        entry.action,
        entry.entity,
        entry.entity_id,
        entry.details
    )::text, 'UTF8')), 'hex')
$$;

CREATE FUNCTION bank.link_audit_entry() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    -- One writer at a time. The lock is released at commit.
    PERFORM pg_advisory_xact_lock(hashtext('bank.audit_log'));
    SELECT hash INTO NEW.prev_hash FROM bank.audit_log ORDER BY id DESC LIMIT 1;
    NEW.prev_hash := coalesce(NEW.prev_hash, repeat('0', 64));
    NEW.hash := bank.audit_hash(NEW);
    RETURN NEW;
END
$$;

CREATE TRIGGER audit_log_link BEFORE INSERT ON bank.audit_log
    FOR EACH ROW EXECUTE FUNCTION bank.link_audit_entry();
CREATE TRIGGER audit_log_immutable BEFORE UPDATE OR DELETE ON bank.audit_log
    FOR EACH ROW EXECUTE FUNCTION bank.reject_change();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON bank.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION bank.reject_change();

-- Returns the first broken row, or NULL when the chain is intact.
CREATE FUNCTION bank.first_broken_audit_entry() RETURNS bigint
LANGUAGE sql STABLE AS $$
    SELECT id
      FROM (
          SELECT entry.id,
                 entry.prev_hash,
                 entry.hash,
                 bank.audit_hash(entry) AS expected_hash,
                 lag(entry.hash, 1, repeat('0', 64)::char(64)) OVER (ORDER BY entry.id) AS expected_prev
            FROM bank.audit_log AS entry
      ) AS chain
     WHERE hash <> expected_hash OR prev_hash <> expected_prev
     ORDER BY id
     LIMIT 1
$$;
