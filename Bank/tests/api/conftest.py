from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from bank.api.app import create_app
from bank.config import Settings
from bank.domain.clock import FixedClock
from tests.conftest import PASSWORD, World


class ApiClient:
    """A test client that signs in users and adds idempotency keys."""

    def __init__(self, http: TestClient, world: World) -> None:
        self.http, self.world = http, world
        self._tokens: dict[str, str] = {}

    def token(self, username: str, password: str = PASSWORD) -> str:
        if username not in self._tokens:
            response = self.http.post(
                "/v1/auth/token", data={"username": username, "password": password}
            )
            assert response.status_code == 200, response.text
            self._tokens[username] = response.json()["access_token"]
        return self._tokens[username]

    def call(self, user: str, method: str, path: str, *, key: str | None = None, **options):
        headers = {"Authorization": f"Bearer {self.token(user)}"}
        if method == "POST":
            headers["Idempotency-Key"] = key or self.world.key()
        return self.http.request(method, f"/v1{path}", headers=headers, **options)

    def get(self, user: str, path: str):
        return self.call(user, "GET", path)

    def post(self, user: str, path: str, body: dict | None = None, *, key: str | None = None):
        return self.call(user, "POST", path, key=key, json=body)


@pytest.fixture
def real_time(clock: FixedClock) -> None:
    """Tokens are checked against the real time, so API tests use today's date."""
    from datetime import UTC, datetime

    clock.moment = datetime.now(UTC)


@pytest.fixture
def http(settings: Settings, clock: FixedClock, real_time: None) -> Iterator[TestClient]:
    app = create_app(settings, clock=clock)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def api(http: TestClient, clock: FixedClock) -> ApiClient:
    return ApiClient(http, World(http.app.state.container, clock))
