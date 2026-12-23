"""Password hashing with Argon2id."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type

from bank.domain.errors import InvalidRequest

MIN_LENGTH = 12
MAX_LENGTH = 128

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, type=Type.ID)

# Checked when a username is unknown, so that both cases take the same time.
_DUMMY_HASH = _hasher.hash("no user has this password")


def hash_password(password: str) -> str:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise InvalidRequest(f"A password needs {MIN_LENGTH} to {MAX_LENGTH} characters.")
    return _hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    try:
        matches = _hasher.verify(stored_hash or _DUMMY_HASH, password[:MAX_LENGTH])
    except (VerificationError, InvalidHashError):
        return False
    return matches and stored_hash is not None


def needs_rehash(stored_hash: str) -> bool:
    """True when the hash was made with older, weaker settings."""
    return _hasher.check_needs_rehash(stored_hash)
