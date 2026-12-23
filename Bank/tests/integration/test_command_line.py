import stat

import pytest
from typer.testing import CliRunner

from bank.cli import app
from bank.config import Settings, get_settings
from tests.conftest import PASSWORD

run = CliRunner()


@pytest.fixture
def environment(settings, monkeypatch):
    """The commands read real environment variables, so set them for this test."""
    monkeypatch.setenv("BANK_DATABASE_URL", settings.database_url.get_secret_value())
    monkeypatch.setenv("BANK_JWT_SECRET", settings.jwt_secret.get_secret_value())
    key = settings.field_encryption_key.get_secret_value()
    monkeypatch.setenv("BANK_FIELD_ENCRYPTION_KEY", key)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_simulate_needs_no_database():
    result = run.invoke(app, ["simulate", "savings", "--balance", "36500.00", "--days", "32"])
    assert result.exit_code == 0
    assert "interest 93.00" in result.output  # 31 days at 3.00


def test_init_env_writes_strong_secrets_once(tmp_path, monkeypatch):
    for name in ("BANK_DATABASE_URL", "BANK_JWT_SECRET", "BANK_FIELD_ENCRYPTION_KEY"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    assert run.invoke(app, ["init-env", "--path", str(path)]).exit_code == 0
    first = path.read_text()
    assert "<" not in first.split("# Password")[1]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    Settings(_env_file=path)  # The generated file is valid.
    run.invoke(app, ["init-env", "--path", str(path)])
    assert path.read_text() == first


def test_demo_then_daily_operations(environment, owner):
    demo = run.invoke(app, ["seed-demo", "--password", PASSWORD])
    assert demo.exit_code == 0, demo.output
    assert '"reconciliation_passed": true' in demo.output
    assert "Completed 0 business days" in run.invoke(app, ["run-days"]).output
    healthy = run.invoke(app, ["reconcile"])
    assert healthy.exit_code == 0
    assert healthy.output.count("PASS") == 4
    again = run.invoke(app, ["seed-demo", "--password", PASSWORD])
    assert again.exit_code != 0

    owner.execute("UPDATE balances SET balance = balance + 1")
    broken = run.invoke(app, ["reconcile"])
    assert broken.exit_code == 1
    assert "FAIL  balances_match_postings" in broken.output


def test_create_staff(environment):
    arguments = ["create-staff", "tina", "teller", "--password", PASSWORD]
    assert run.invoke(app, arguments).exit_code == 0
    assert run.invoke(app, arguments).exit_code != 0
    assert run.invoke(app, ["create-staff", "x", "customer", "--password", PASSWORD]).exit_code != 0


def test_demo_data_is_refused_in_production(environment, monkeypatch):
    monkeypatch.setenv("BANK_ENVIRONMENT", "production")
    get_settings.cache_clear()
    assert run.invoke(app, ["seed-demo", "--password", PASSWORD]).exit_code != 0
