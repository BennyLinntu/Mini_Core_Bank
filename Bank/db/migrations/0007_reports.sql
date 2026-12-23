-- Views for finance and audit. security_invoker makes them obey the caller's own rights.

CREATE VIEW bank.trial_balance WITH (security_invoker = true) AS
SELECT a.number,
       a.name,
       a.category,
       coalesce(sum(p.amount) FILTER (WHERE p.direction = 'D'), 0) AS debits,
       coalesce(sum(p.amount) FILTER (WHERE p.direction = 'C'), 0) AS credits
  FROM bank.accounts a
  LEFT JOIN bank.postings p ON p.account_id = a.id
 WHERE a.is_internal
 GROUP BY a.number, a.name, a.category
UNION ALL
SELECT 'CUST-' || upper(left(a.product_code, 4)),
       'Customer accounts: ' || a.product_code,
       a.category,
       coalesce(sum(p.amount) FILTER (WHERE p.direction = 'D'), 0),
       coalesce(sum(p.amount) FILTER (WHERE p.direction = 'C'), 0)
  FROM bank.accounts a
  LEFT JOIN bank.postings p ON p.account_id = a.id
 WHERE NOT a.is_internal
 GROUP BY a.product_code, a.category;

-- Customer accounts whose stored balance differs from their postings. Must be empty.
CREATE VIEW bank.balance_mismatches WITH (security_invoker = true) AS
SELECT a.id AS account_id,
       a.number,
       b.balance AS stored,
       coalesce(sum(CASE WHEN (p.direction = 'D') = (a.category = 'asset')
                         THEN p.amount ELSE -p.amount END), 0) AS calculated
  FROM bank.accounts a
  JOIN bank.balances b ON b.account_id = a.id
  LEFT JOIN bank.postings p ON p.account_id = a.id
 GROUP BY a.id, a.number, b.balance
HAVING b.balance <> coalesce(sum(CASE WHEN (p.direction = 'D') = (a.category = 'asset')
                                      THEN p.amount ELSE -p.amount END), 0);
