import base64
import json
import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from pydantic import ValidationError

from bank.config import Settings
from bank.domain.account_number import is_valid_account_number, make_account_number
from bank.domain.errors import AuthenticationFailed, InvalidRequest, PermissionDenied
from bank.observability.logs import JsonFormatter, redact
from bank.security import passwords, tokens
from bank.security.encryption import DecryptionFailed, FieldCipher
from bank.security.permissions import ROLE_PERMISSIONS, Actor, Permission, Role
from bank.security.rate_limit import RateLimiter

SECRET = "s" * 48
KEY = base64.b64encode(b"k" * 32).decode()


def make_token(**changes) -> str:
    values = {
        "user_id": uuid4(),
        "token_version": 1,
        "secret": SECRET,
        "now": datetime.now(UTC),
        "lifetime": timedelta(minutes=15),
    }
    return tokens.issue(**{**values, **changes})


class TestTokens:
    def test_round_trip(self):
        user_id = uuid4()
        claims = tokens.read(make_token(user_id=user_id, token_version=3), secret=SECRET)
        assert (claims.user_id, claims.token_version) == (user_id, 3)

    def test_an_expired_token_is_refused(self):
        old = make_token(now=datetime.now(UTC) - timedelta(hours=1))
        with pytest.raises(AuthenticationFailed):
            tokens.read(old, secret=SECRET)

    def test_a_token_signed_by_someone_else_is_refused(self):
        with pytest.raises(AuthenticationFailed):
            tokens.read(make_token(secret="x" * 48), secret=SECRET)

    def test_a_token_without_a_signature_is_refused(self):
        claims = jwt.decode(make_token(), options={"verify_signature": False})
        unsigned = jwt.encode(claims, None, algorithm="none")
        with pytest.raises(AuthenticationFailed):
            tokens.read(unsigned, secret=SECRET)

    @pytest.mark.parametrize("claim", ["aud", "iss", "exp", "sub", "ver"])
    def test_every_claim_is_needed(self, claim):
        claims = jwt.decode(make_token(), options={"verify_signature": False})
        del claims[claim]
        with pytest.raises(AuthenticationFailed):
            tokens.read(jwt.encode(claims, SECRET, algorithm="HS256"), secret=SECRET)


class TestPasswords:
    def test_only_the_right_password_matches(self):
        stored = passwords.hash_password("a long password 1")
        assert stored.startswith("$argon2id$")
        assert passwords.verify_password("a long password 1", stored)
        assert not passwords.verify_password("a long password 2", stored)

    def test_an_unknown_user_never_matches(self):
        assert not passwords.verify_password("no user has this password", None)

    @pytest.mark.parametrize("password", ["short", "x" * 129])
    def test_length_limits(self, password):
        with pytest.raises(InvalidRequest):
            passwords.hash_password(password)


class TestEncryption:
    cipher = FieldCipher(b"k" * 32)

    def test_round_trip_and_fresh_nonce(self):
        first = self.cipher.encrypt("012345678", context="customer:1")
        second = self.cipher.encrypt("012345678", context="customer:1")
        assert first != second
        assert b"012345678" not in first
        assert self.cipher.decrypt(first, context="customer:1") == "012345678"

    def test_a_value_copied_to_another_customer_is_unreadable(self):
        stored = self.cipher.encrypt("012345678", context="customer:1")
        with pytest.raises(DecryptionFailed):
            self.cipher.decrypt(stored, context="customer:2")

    def test_changed_data_and_wrong_keys_are_noticed(self):
        stored = self.cipher.encrypt("012345678", context="c")
        damaged = stored[:-1] + bytes([stored[-1] ^ 1])
        with pytest.raises(DecryptionFailed):
            self.cipher.decrypt(damaged, context="c")
        with pytest.raises(DecryptionFailed):
            FieldCipher(b"z" * 32).decrypt(stored, context="c")
        with pytest.raises(DecryptionFailed):
            self.cipher.decrypt(b"\x09" + stored[1:], context="c")


class TestPermissions:
    def test_every_role_is_defined(self):
        assert set(ROLE_PERMISSIONS) == set(Role)

    def test_a_missing_permission_is_refused(self):
        teller = Actor(uuid4(), "tina", Role.TELLER)
        teller.require(Permission.CASH_HANDLE)
        with pytest.raises(PermissionDenied):
            teller.require(Permission.TRANSACTIONS_REVERSE)

    def test_nobody_can_both_handle_cash_and_reverse_transactions(self):
        for permissions in ROLE_PERMISSIONS.values():
            assert not {Permission.CASH_HANDLE, Permission.TRANSACTIONS_REVERSE} <= permissions

    def test_the_auditor_can_only_read(self):
        assert all("read" in permission for permission in ROLE_PERMISSIONS[Role.AUDITOR])


class TestRateLimiter:
    def test_refuses_after_the_limit_and_refills(self):
        now = [0.0]
        limiter = RateLimiter(3, timer=lambda: now[0])
        assert [limiter.allow("a") for _ in range(4)] == [True, True, True, False]
        assert limiter.allow("b")
        now[0] = 20.0  # a third of a minute gives one request back
        assert limiter.allow("a")
        assert not limiter.allow("a")

    def test_memory_is_limited(self):
        limiter = RateLimiter(1, max_clients=10)
        for client in range(1000):
            limiter.allow(str(client))
        assert len(limiter._buckets) == 10


class TestLogs:
    @pytest.mark.parametrize(
        "text",
        [
            "password=hunter2hunter2",
            '{"password": "hunter2hunter2"}',
            "Authorization: Bearer hunter2hunter2",
            "tax_number=hunter2hunter2",
        ],
    )
    def test_secrets_are_removed(self, text):
        assert "hunter2" not in redact(text)

    def test_tokens_are_removed_and_lines_are_json(self):
        record = logging.makeLogRecord({"msg": f"got {make_token()}", "account_count": 3})
        line = json.loads(JsonFormatter().format(record))
        assert line["message"] == "got [redacted]"
        assert line["account_count"] == 3


VALUES = {"database_url": "postgresql://x", "jwt_secret": SECRET, "field_encryption_key": KEY}


class TestSettings:
    def test_secrets_are_hidden_when_printed(self):
        settings = Settings(_env_file=None, **VALUES)
        assert SECRET not in repr(settings)
        assert KEY not in repr(settings)

    @pytest.mark.parametrize(
        "bad",
        [
            {"jwt_secret": "short"},
            {"field_encryption_key": "not base64!"},
            {"field_encryption_key": base64.b64encode(b"short").decode()},
            {"access_token_minutes": 6000},
        ],
    )
    def test_weak_settings_stop_the_start(self, bad):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{**VALUES, **bad})


def test_account_numbers_catch_typing_mistakes():
    number = make_account_number(100000001)
    assert is_valid_account_number(number)
    for wrong in (
        number[:-1] + str((int(number[-1]) + 1) % 10),
        number[3:],
        "MCB12345",
        "MCB" + "²" * 10,
    ):
        assert not is_valid_account_number(wrong)
    with pytest.raises(ValueError, match="range"):
        make_account_number(0)
