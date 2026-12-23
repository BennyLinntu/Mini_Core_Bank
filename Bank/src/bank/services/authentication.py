"""Login, tokens and account lockout."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from bank.domain.clock import Clock
from bank.domain.errors import AuthenticationFailed, Conflict
from bank.observability import metrics
from bank.security import passwords, tokens
from bank.security.permissions import Actor, Role
from bank.storage import audit
from bank.storage.database import Database, Row

_FAILED = "The username or password is wrong, or the login is locked."


@dataclass(frozen=True, slots=True)
class AuthenticationService:
    db: Database
    clock: Clock
    jwt_secret: str
    token_lifetime: timedelta
    max_failed: int
    lockout: timedelta

    def login(self, username: str, password: str) -> str:
        """Return an access token. Every failure gives the same answer."""
        with self.db.transaction() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE username = %s FOR UPDATE", [username.lower()]
            ).fetchone()
            now = self.clock.now()
            correct = passwords.verify_password(password, user["password_hash"] if user else None)
            allowed = user is not None and user["is_active"] and not _is_locked(user, now)
            if user is not None and correct and allowed:
                new_hash = (
                    passwords.hash_password(password)
                    if passwords.needs_rehash(user["password_hash"])
                    else user["password_hash"]
                )
                conn.execute(
                    "UPDATE users SET failed_attempts = 0, locked_until = NULL, "
                    "password_hash = %s WHERE id = %s",
                    [new_hash, user["id"]],
                )
                metrics.LOGINS.labels(result="success").inc()
                return tokens.issue(
                    user_id=user["id"],
                    token_version=user["token_version"],
                    secret=self.jwt_secret,
                    now=now,
                    lifetime=self.token_lifetime,
                )
            if user is not None and allowed:
                failed = user["failed_attempts"] + 1
                locked_until = now + self.lockout if failed >= self.max_failed else None
                conn.execute(
                    "UPDATE users SET failed_attempts = %s, locked_until = %s WHERE id = %s",
                    [0 if locked_until else failed, locked_until, user["id"]],
                )
                if locked_until:
                    audit.record(
                        conn,
                        at=now,
                        actor_id=user["id"],
                        action="login.locked",
                        entity="user",
                        entity_id=user["id"],
                    )
        metrics.LOGINS.labels(result="failure").inc()
        raise AuthenticationFailed(_FAILED)

    def authenticate(self, token: str) -> Actor:
        """Check the token and the user, so a disabled user is stopped at once."""
        claims = tokens.read(token, secret=self.jwt_secret)
        with self.db.transaction() as conn:
            user = conn.execute(
                "SELECT id, username, role, customer_id, is_active, token_version FROM users "
                "WHERE id = %s",
                [claims.user_id],
            ).fetchone()
        if user is None or not user["is_active"] or user["token_version"] != claims.token_version:
            raise AuthenticationFailed("The access token is missing, expired or not valid.")
        return Actor(user["id"], user["username"], Role(user["role"]), user["customer_id"])

    def logout_everywhere(self, actor: Actor) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET token_version = token_version + 1 WHERE id = %s", [actor.user_id]
            )
            audit.record(
                conn,
                at=self.clock.now(),
                actor_id=actor.user_id,
                action="login.tokens_revoked",
                entity="user",
                entity_id=actor.user_id,
            )

    def create_staff(self, username: str, password: str, role: Role) -> UUID:
        """Used by the command line only. There is no API for creating staff."""
        user_id = uuid4()
        password_hash = passwords.hash_password(password)
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO users (id, username, password_hash, role) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (username) DO NOTHING",
                [user_id, username.lower(), password_hash, role],
            )
            if cursor.rowcount == 0:
                raise Conflict("The username is already in use.")
            audit.record(
                conn,
                at=self.clock.now(),
                actor_id=None,
                action="staff.created",
                entity="user",
                entity_id=user_id,
                details={"role": role},
            )
        return user_id


def _is_locked(user: Row, now: datetime) -> bool:
    return user["locked_until"] is not None and user["locked_until"] > now
