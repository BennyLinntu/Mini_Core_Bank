"""Independent checks that the books are right. Run daily and after every incident."""

from dataclasses import dataclass, field
from decimal import Decimal

from bank.observability import metrics
from bank.storage import audit
from bank.storage.accounts import INTEREST_PAYABLE, INTEREST_RECEIVABLE
from bank.storage.database import Conn, Database, Row


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)


@dataclass(frozen=True, slots=True)
class ReconciliationService:
    db: Database

    def run(self) -> ReconciliationReport:
        with self.db.transaction() as conn:
            # One snapshot for every query, so that payments in progress cannot confuse it.
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            report = ReconciliationReport(
                [
                    self._debits_equal_credits(conn),
                    self._balances_match_postings(conn),
                    self._accruals_match_ledger(conn),
                    self._audit_chain(conn),
                ]
            )
        metrics.RECONCILIATION_PROBLEMS.set(sum(not check.passed for check in report.checks))
        return report

    def trial_balance(self) -> list[Row]:
        with self.db.transaction() as conn:
            return conn.execute("SELECT * FROM trial_balance ORDER BY number").fetchall()

    @staticmethod
    def _debits_equal_credits(conn: Conn) -> Check:
        row = conn.execute(
            "SELECT coalesce(sum(debits), 0) AS debits, coalesce(sum(credits), 0) AS credits "
            "FROM trial_balance"
        ).fetchone()
        assert row is not None  # noqa: S101 - an aggregate always returns a row
        return Check(
            "debits_equal_credits",
            row["debits"] == row["credits"],
            f"debits {row['debits']}, credits {row['credits']}",
        )

    @staticmethod
    def _balances_match_postings(conn: Conn) -> Check:
        rows = conn.execute("SELECT number FROM balance_mismatches LIMIT 20").fetchall()
        numbers = ", ".join(row["number"] for row in rows)
        return Check("balances_match_postings", not rows, numbers or "all accounts match")

    @staticmethod
    def _accruals_match_ledger(conn: Conn) -> Check:
        """Unpaid accruals must equal the balance of the two accrued interest accounts."""
        unpaid = {
            row["category"]: row["total"]
            for row in conn.execute(
                "SELECT a.category, sum(i.amount) AS total FROM interest_accruals i "
                "JOIN accounts a ON a.id = i.account_id WHERE i.paid_by IS NULL GROUP BY 1"
            )
        }
        ledger = {
            row["account_id"]: abs(row["total"])
            for row in conn.execute(
                "SELECT account_id, sum(CASE direction WHEN 'D' THEN amount ELSE -amount END) "
                "AS total FROM postings WHERE account_id = ANY(%s) GROUP BY 1",
                [[INTEREST_PAYABLE, INTEREST_RECEIVABLE]],
            )
        }
        zero = Decimal(0)
        deposits = unpaid.get("liability", zero) - ledger.get(INTEREST_PAYABLE, zero)
        loans = unpaid.get("asset", zero) - ledger.get(INTEREST_RECEIVABLE, zero)
        return Check(
            "accruals_match_ledger",
            deposits == zero and loans == zero,
            f"deposit difference {deposits}, loan difference {loans}",
        )

    @staticmethod
    def _audit_chain(conn: Conn) -> Check:
        broken = audit.first_broken_entry(conn)
        detail = "chain is intact" if broken is None else f"first broken entry is {broken}"
        return Check("audit_chain", broken is None, detail)
