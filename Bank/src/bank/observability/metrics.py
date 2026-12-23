"""Prometheus metrics. Labels never contain account numbers, names or ids."""

from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("bank_http_requests_total", "HTTP requests", ["method", "route", "status"])
REQUEST_SECONDS = Histogram(
    "bank_http_request_seconds",
    "HTTP request time",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
TRANSACTIONS = Counter("bank_transactions_total", "Ledger transactions", ["kind", "result"])
LOGINS = Counter("bank_logins_total", "Login attempts", ["result"])
ALERTS = Counter("bank_aml_alerts_total", "AML alerts raised", ["rule"])
OUTBOX_BACKLOG = Gauge("bank_outbox_backlog", "Events waiting to be delivered")
RECONCILIATION_PROBLEMS = Gauge(
    "bank_reconciliation_problems", "Failed checks in the last reconciliation"
)
