"""Tests written from the attacker's side."""

from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from bank.api.app import create_app
from tests.conftest import PASSWORD

ANY = str(uuid4())
STAFF = ("teller", "operations", "compliance", "auditor")

# Every protected route and the roles that may use it. A new route must be added here.
ACCESS = {
    ("GET", "/me"): {"customer", *STAFF},
    ("POST", "/auth/logout"): {"customer", *STAFF},
    ("GET", "/products"): {"customer", *STAFF},
    ("GET", "/loans/quote"): {"customer", *STAFF},
    ("GET", "/accounts"): {"customer", *STAFF},
    ("GET", "/accounts/{account_id}"): {"customer", *STAFF},
    ("GET", "/accounts/{account_id}/statement"): {"customer", *STAFF},
    ("POST", "/customers"): {"teller"},
    ("POST", "/accounts"): {"teller"},
    ("POST", "/accounts/{account_id}/close"): {"teller"},
    ("POST", "/accounts/{account_id}/freeze"): {"compliance"},
    ("POST", "/accounts/{account_id}/unfreeze"): {"compliance"},
    ("POST", "/transfers"): {"customer"},
    ("POST", "/cash/deposits"): {"teller"},
    ("POST", "/cash/withdrawals"): {"teller"},
    ("POST", "/loans"): {"teller"},
    ("POST", "/transactions/{transaction_id}/reversal"): {"operations"},
    ("POST", "/products/{product_code}/parameter-changes"): {"operations"},
    ("GET", "/parameter-changes"): {"operations"},
    ("POST", "/parameter-changes/{change_id}/{decision}"): {"operations"},
    ("GET", "/aml/alerts"): {"compliance"},
    ("POST", "/aml/alerts/{alert_id}/decision"): {"compliance"},
    ("GET", "/reports/trial-balance"): {"operations", "auditor"},
    ("GET", "/reports/reconciliation"): {"operations", "auditor"},
    ("GET", "/audit-log"): {"auditor"},
}

BODIES = {
    "/customers": {
        "full_name": "X",
        "email": "x@example.com",
        "username": "xxx",
        "password": PASSWORD,
    },
    "/accounts": {"customer_id": ANY, "product_code": "everyday", "name": "x"},
    "/transfers": {
        "source_account_id": ANY,
        "target_account_number": "MCB1000000016",
        "amount": "1.00",
    },
    "/cash/deposits": {"account_id": ANY, "amount": "1.00"},
    "/cash/withdrawals": {"account_id": ANY, "amount": "1.00"},
    "/loans": {"customer_id": ANY, "pay_to_account_id": ANY, "amount": "1.00"},
    "/transactions/{transaction_id}/reversal": {"reason": "testing"},
    "/products/{product_code}/parameter-changes": {
        "product_version": 2,
        "name": "tier_1_rate",
        "value": "0.01",
        "effective_from": "2099-01-01",
        "reason": "testing",
    },
    "/aml/alerts/{alert_id}/decision": {"status": "dismissed", "note": "testing"},
    "/accounts/{account_id}/freeze": {"reason": "testing"},
    "/accounts/{account_id}/unfreeze": {"reason": "testing"},
}


def fill(path: str) -> str:
    path = path.replace("{decision}", "approve").replace("{product_code}", "savings")
    for name in ("account_id", "transaction_id", "change_id", "alert_id"):
        path = path.replace(f"{{{name}}}", ANY)
    return path + ("?amount=100&months=12" if path.endswith("/quote") else "")


class TestAccessControl:
    def test_the_table_above_lists_every_route(self, http):
        paths = http.get("/openapi.json").json()["paths"]
        found = {
            (method.upper(), path.removeprefix("/v1"))
            for path, methods in paths.items()
            for method in methods
        }
        assert found - {("POST", "/auth/token")} == set(ACCESS)

    def test_every_role_on_every_route(self, api):
        """125 combinations. Allowed calls may fail for other reasons, but never with 403."""
        api.world.customer("alice")
        users = {"customer": "alice", **{role: f"{role}.one" for role in STAFF}}
        wrong = []
        for (method, path), allowed in ACCESS.items():
            if path == "/auth/logout":
                continue
            for role, user in users.items():
                response = api.call(user, method, fill(path), json=BODIES.get(path))
                assert response.status_code < 500, (path, role, response.text)
                if (response.status_code != 403) != (role in allowed):
                    wrong.append((role, method, path, response.status_code))
        assert wrong == []

    def test_nothing_works_without_a_token(self, http):
        for method, path in ACCESS:
            response = http.request(method, "/v1" + fill(path), json=BODIES.get(path))
            assert response.status_code == 401, path
            assert response.headers["www-authenticate"] == "Bearer"

    def test_customers_cannot_see_each_other(self, api):
        """Someone else's account and a missing account give the same answer."""
        api.world.customer("alice")
        victim = api.world.account(api.world.customer("bob"), opening="100.00")
        for path in (f"/accounts/{victim}", f"/accounts/{victim}/statement"):
            other = api.get("alice", path)
            missing = api.get("alice", path.replace(str(victim), ANY))
            assert other.status_code == missing.status_code == 404
            assert other.json()["detail"] == missing.json()["detail"]

    def test_the_banks_own_accounts_are_hidden(self, api):
        cash = "00000000-0000-0000-0000-000000001000"
        assert api.get("auditor.one", f"/accounts/{cash}").status_code == 404
        body = {"account_id": cash, "amount": "5.00"}
        assert api.post("teller.one", "/cash/deposits", body).status_code == 404


class TestLogin:
    def login(self, http, username, password):
        return http.post("/v1/auth/token", data={"username": username, "password": password})

    def test_unknown_user_and_wrong_password_look_the_same(self, api):
        api.world.customer("alice")
        known = self.login(api.http, "alice", "wrong password 1")
        unknown = self.login(api.http, "nobody", "wrong password 1")
        assert known.status_code == unknown.status_code == 401
        assert known.json()["detail"] == unknown.json()["detail"]

    def test_five_failures_lock_the_login(self, api):
        api.world.customer("alice")
        api.token("auditor.one")
        for _ in range(5):
            assert self.login(api.http, "alice", "wrong password 1").status_code == 401
        assert self.login(api.http, "alice", PASSWORD).status_code == 401
        api.world.clock.moment += timedelta(minutes=16)
        assert self.login(api.http, "alice", PASSWORD).status_code == 200
        audit = api.get("auditor.one", "/audit-log").json()
        assert "login.locked" in {entry["action"] for entry in audit}

    def test_logout_stops_every_token(self, api):
        api.world.customer("alice")
        assert api.get("alice", "/me").status_code == 200
        assert api.post("alice", "/auth/logout").status_code == 204
        assert api.get("alice", "/me").status_code == 401

    def test_a_disabled_user_is_stopped_at_once(self, api):
        alice = api.world.customer("alice")
        api.get("alice", "/me")
        with api.world.bank.db.transaction() as conn:
            conn.execute("UPDATE users SET is_active = false WHERE id = %s", [alice.user_id])
        assert api.get("alice", "/me").status_code == 401

    @pytest.mark.parametrize("attack", ["' OR '1'='1", "alice'; DROP TABLE users; --", "\\"])
    def test_sql_in_the_username_is_only_text(self, api, attack):
        api.world.customer("alice")
        assert self.login(api.http, attack, PASSWORD).status_code == 401
        assert self.login(api.http, "alice", PASSWORD).status_code == 200


class TestHttp:
    def test_security_headers_are_on_every_response(self, http):
        for path in ("/health/live", "/console/", "/v1/me", "/missing"):
            headers = http.get(path).headers
            assert "script-src 'self'" in headers["content-security-policy"]
            assert "unsafe" not in headers["content-security-policy"]
            assert headers["x-content-type-options"] == "nosniff"
            assert headers["x-frame-options"] == "DENY"
        assert http.get("/v1/me").headers["cache-control"] == "no-store"

    def test_other_websites_cannot_call_the_api(self, http):
        response = http.get("/health/live", headers={"Origin": "https://evil.example"})
        assert "access-control-allow-origin" not in response.headers

    def test_large_bodies_are_refused(self, http):
        response = http.post("/v1/transfers", content=b"x" * 70_000)
        assert response.status_code == 413

    def test_a_body_without_a_length_is_refused(self, http):
        response = http.post("/v1/transfers", content=iter([b"x" * 10]))
        assert response.status_code == 411

    def test_too_many_logins_are_refused(self, settings):
        limited = settings.model_copy(update={"login_rate_per_minute": 3})
        with TestClient(create_app(limited)) as client:
            form = {"username": "x", "password": "y"}
            codes = [client.post("/v1/auth/token", data=form).status_code for _ in range(5)]
        assert codes == [401, 401, 401, 429, 429]

    def test_production_does_not_publish_the_api_explorer(self, settings):
        production = settings.model_copy(update={"environment": "production"})
        with TestClient(create_app(production)) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/openapi.json").status_code == 404
