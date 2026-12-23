"""Short-lived access tokens (JWT, HS256)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import jwt

from bank.domain.errors import AuthenticationFailed

ALGORITHM = "HS256"
ISSUER = "mini-core-bank"
AUDIENCE = "mini-core-bank-api"


@dataclass(frozen=True, slots=True)
class TokenClaims:
    user_id: UUID
    token_version: int


def issue(
    *, user_id: UUID, token_version: int, secret: str, now: datetime, lifetime: timedelta
) -> str:
    claims = {
        "sub": str(user_id),
        "ver": token_version,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + lifetime,
        "jti": str(uuid4()),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def read(token: str, *, secret: str) -> TokenClaims:
    """Check signature, issuer, audience and expiry. The algorithm is fixed, never read."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "ver", "exp", "iat", "iss", "aud"]},
        )
        return TokenClaims(UUID(claims["sub"]), int(claims["ver"]))
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise AuthenticationFailed("The access token is missing, expired or not valid.") from None
