from datetime import timedelta
from decimal import Decimal

import pytest

from bank.security.permissions import Role
from tests.conftest import PASSWORD


@pytest.fixture
def alice(api):
    return api.world.customer("alice")


@pytest.fixture
def bob(api):
    return api.world.customer("bob")


class TestCustomerJourney:
    def test_from_registration_to_statement(self, api):
        customer = api.post(
            "teller.one",
            "/customers",
            {
                "full_name": "Alice Example",
                "email": "Alice@Example.com",
                "username": "alice",
                "password": PASSWORD,
                "tax_number": "012345678",
                "withholding_rate": "0.33",
            },
        )
        assert customer.status_code == 201, customer.text
        account = api.post(
            "teller.one",
            "/accounts",
            {"customer_id": customer.json()["id"], "product_code": "everyday", "name": "Daily"},
        ).json()
        savings = api.post(
            "teller.one",
            "/accounts",
            {"customer_id": customer.json()["id"], "product_code": "savings", "name": "Rainy day"},
        ).json()
        assert savings["product"] == "savings/v2"
        deposit = {"account_id": account["id"], "amount": "250.00"}
        assert api.post("teller.one", "/cash/deposits", deposit).status_code == 201
        sent = api.post(
            "alice",
            "/transfers",
            {
                "source_account_id": account["id"],
                "target_account_number": savings["number"],
                "amount": "100.50",
                "description": "First saving",
            },
        )
        assert sent.status_code == 201
        assert sent.json()["replayed"] is False
        balances = {a["name"]: a["balance"] for a in api.get("alice", "/accounts").json()}
        assert balances == {"Daily": "149.50", "Rainy day": "100.50"}
        (latest, first) = api.get("alice", f"/accounts/{account['id']}/statement").json()["lines"]
        assert (latest["change"], latest["balance_after"]) == ("-100.50", "149.50")
        assert (first["change"], first["kind"]) == ("250.00", "cash_deposit")

    def test_statement_pages_have_no_gaps_or_repeats(self, api, alice):
        account = api.world.account(alice)
        for cents in range(1, 8):
            api.world.deposit(account, f"0.0{cents}")
        seen, before = [], None
        while True:
            suffix = f"&before={before}" if before else ""
            page = api.get("alice", f"/accounts/{account}/statement?limit=3{suffix}").json()
            seen += [line["change"] for line in page["lines"]]
            before = page["next_before"]
            if before is None:
                break
        assert seen == [f"0.0{cents}" for cents in range(7, 0, -1)]

    def test_a_retry_with_the_same_key_is_marked(self, api, alice):
        body = {"account_id": str(api.world.account(alice)), "amount": "5.00"}
        first = api.post("teller.one", "/cash/deposits", body, key="retry-key-1").json()
        second = api.post("teller.one", "/cash/deposits", body, key="retry-key-1").json()
        assert second == {**first, "replayed": True}
        other = api.post(
            "teller.one", "/cash/deposits", {**body, "amount": "6.00"}, key="retry-key-1"
        )
        assert (other.status_code, other.json()["code"]) == (409, "idempotency_conflict")

    def test_loan_quote_and_loan(self, api, alice):
        quote = api.get("alice", "/loans/quote?amount=5000.00&months=24").json()
        assert len(quote) == 24
        assert quote[-1]["remaining"] == "0.00"
        daily = api.world.account(alice)
        loan = api.post(
            "teller.one",
            "/loans",
            {
                "customer_id": str(alice.customer_id),
                "pay_to_account_id": str(daily),
                "amount": "5000.00",
            },
        )
        assert loan.status_code == 201, loan.text
        assert api.get("alice", f"/accounts/{daily}").json()["balance"] == "5000.00"


class TestErrors:
    def test_a_rejection_is_a_problem_document(self, api, alice, bob):
        source, target = api.world.account(alice), api.world.account(bob)
        body = {
            "source_account_id": str(source),
            "target_account_number": api.world.number(target),
            "amount": "1.00",
        }
        response = api.post("alice", "/transfers", body)
        assert response.status_code == 422
        assert response.headers["content-type"] == "application/problem+json"
        problem = response.json()
        assert problem["code"] == "insufficient_funds"
        assert problem["request_id"] == response.headers["x-request-id"]

    @pytest.mark.parametrize(
        "change",
        [
            {"amount": 1.5},
            {"amount": "1.005"},
            {"amount": "-1.00"},
            {"amount": "0"},
            {"amount": "NaN"},
            {"amount": "1e2000"},
            {"amount": None},
            {"account_id": "not-an-id"},
            {"surprise": "field"},
        ],
    )
    def test_bad_input_is_refused(self, api, alice, change):
        body = {"account_id": str(api.world.account(alice)), "amount": "1.00", **change}
        assert api.post("teller.one", "/cash/deposits", body).status_code == 422

    def test_a_rejected_password_is_not_repeated_back(self, api):
        body = {
            "full_name": "A",
            "email": "a@example.com",
            "username": "abc",
            "password": "tooshort",
        }
        response = api.post("teller.one", "/customers", body)
        assert response.status_code == 422
        assert "tooshort" not in response.text

    def test_the_idempotency_key_is_required(self, api, alice):
        headers = {"Authorization": f"Bearer {api.token('teller.one')}"}
        body = {"account_id": str(api.world.account(alice)), "amount": "1.00"}
        response = api.http.post("/v1/cash/deposits", headers=headers, json=body)
        assert response.status_code == 422
        assert response.json()["errors"][0]["field"] == "Idempotency-Key"

    def test_unexpected_errors_reveal_nothing(self, api, monkeypatch):
        def explode(*_):
            raise RuntimeError("secret detail at 10.0.0.5")

        monkeypatch.setattr("bank.storage.accounts.list_customer_accounts", explode)
        response = api.get("teller.one", "/accounts")
        assert response.status_code == 500
        assert "secret" not in response.text
        assert response.json()["request_id"] == response.headers["x-request-id"]
        assert response.headers["x-content-type-options"] == "nosniff"

    def test_a_locked_account_answers_busy_and_a_retry_works(self, api, alice, owner):
        account = api.world.account(alice)
        body = {"account_id": str(account), "amount": "5.00"}
        with owner.transaction():
            owner.execute("SELECT 1 FROM balances WHERE account_id = %s FOR UPDATE", [account])
            busy = api.post("teller.one", "/cash/deposits", body, key="busy-key-1")
        assert (busy.status_code, busy.json()["code"]) == (503, "busy")
        assert busy.headers["retry-after"] == "5"
        retry = api.post("teller.one", "/cash/deposits", body, key="busy-key-1")
        assert (retry.status_code, retry.json()["replayed"]) == (201, False)


class TestBackOffice:
    def test_two_people_change_a_rate(self, api):
        colleague = api.world.another(Role.OPERATIONS)
        body = {
            "product_version": 2,
            "name": "tier_1_rate",
            "value": "0.04",
            "effective_from": str(api.world.clock.today() + timedelta(days=1)),
            "reason": "Follow the market",
        }
        change = api.post("operations.one", "/products/savings/parameter-changes", body).json()
        path = f"/parameter-changes/{change['id']}/approve"
        assert api.post("operations.one", path).status_code == 403
        assert api.post(colleague.username, path).status_code == 204
        (listed,) = api.get("operations.one", "/parameter-changes").json()
        assert listed["status"] == "approved"

    def test_reports_and_audit_log(self, api, alice):
        api.world.account(alice, opening="75.00")
        report = api.get("auditor.one", "/reports/reconciliation").json()
        assert report["passed"] is True
        lines = api.get("auditor.one", "/reports/trial-balance").json()
        assert sum(Decimal(line["debits"]) for line in lines) == 75
        actions = {entry["action"] for entry in api.get("auditor.one", "/audit-log").json()}
        assert {"customer.registered", "account.opened", "staff.created"} <= actions

    def test_alert_and_freeze(self, api, alice):
        account = api.world.account(alice, opening="12000.00")
        api.world.bank.relay.deliver_pending()
        (alert,) = api.get("compliance.one", "/aml/alerts").json()
        reason = {"reason": "Waiting for documents"}
        assert api.post("compliance.one", f"/accounts/{account}/freeze", reason).status_code == 204
        decision = {"status": "reported", "note": "Report filed today"}
        path = f"/aml/alerts/{alert['id']}/decision"
        assert api.post("compliance.one", path, decision).status_code == 204
        assert api.get("compliance.one", "/aml/alerts").json() == []
        assert api.get("alice", f"/accounts/{account}").json()["status"] == "frozen"

    def test_close_and_unfreeze(self, api, alice):
        account = api.world.account(alice)
        reason = {"reason": "Checked by phone"}
        for step in ("freeze", "unfreeze"):
            path = f"/accounts/{account}/{step}"
            assert api.post("compliance.one", path, reason).status_code == 204
        assert api.post("teller.one", f"/accounts/{account}/close").status_code == 204
        assert api.get("teller.one", f"/accounts/{account}").json()["status"] == "closed"

    def test_reversal(self, api, alice):
        account = api.world.account(alice)
        deposit = api.world.deposit(account, "9.00")
        path = f"/transactions/{deposit.id}/reversal"
        body = {"reason": "Wrong account"}
        assert api.post("operations.one", path, body).status_code == 201
        assert api.get("alice", f"/accounts/{account}").json()["balance"] == "0.00"

    @pytest.mark.parametrize(
        "change",
        [
            {"product_code": "personal_loan"},
            {"product_code": "savings", "overdraft_limit": "10.00"},
            {"overdraft_limit": "99999.00"},
        ],
    )
    def test_unsuitable_accounts_are_refused(self, api, alice, change):
        body = {"customer_id": str(alice.customer_id), "product_code": "everyday", "name": "x"}
        assert api.post("teller.one", "/accounts", {**body, **change}).status_code == 422

    def test_products_show_current_values(self, api, alice):
        products = {(p["code"], p["version"]): p for p in api.get("alice", "/products").json()}
        rates = {p["name"]: p["value"] for p in products["savings", 2]["parameters"]}
        assert rates["tier_1_rate"] == "0.0300"


class TestOperations:
    def test_health(self, http):
        assert http.get("/health/live").json() == {"status": "ok"}
        assert http.get("/health/ready").status_code == 200

    def test_not_ready_without_a_database(self, http):
        http.app.state.container.db.close()
        assert http.get("/health/live").status_code == 200
        assert http.get("/health/ready").status_code == 503

    def test_metrics_use_route_templates(self, api, alice):
        from prometheus_client import generate_latest

        account = api.world.account(alice)
        api.get("alice", f"/accounts/{account}")
        text = generate_latest().decode()
        assert 'route="/v1/accounts/{account_id}"' in text
        assert str(account) not in text
        assert api.http.get("/metrics").status_code == 404

    def test_the_console_is_served(self, http):
        page = http.get("/")
        assert page.status_code == 200
        assert "Mini Core Bank" in page.text
        for path in ("/console/app.js", "/console/style.css", "/console/icons/landmark.svg"):
            assert http.get(path).status_code == 200
