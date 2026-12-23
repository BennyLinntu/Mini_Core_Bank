"""What route functions can ask for: services, the signed-in actor and the request key."""

from collections.abc import Callable
from typing import Annotated, cast

from fastapi import Depends, Header, Request
from fastapi.security import OAuth2PasswordBearer

from bank.container import Container
from bank.domain.errors import AuthenticationFailed
from bank.security.permissions import Actor, Permission

_bearer = OAuth2PasswordBearer(tokenUrl="/v1/auth/token", auto_error=False)


def get_container(request: Request) -> Container:
    return cast(Container, request.app.state.container)


Services = Annotated[Container, Depends(get_container)]


def get_actor(services: Services, token: Annotated[str | None, Depends(_bearer)]) -> Actor:
    if token is None:
        raise AuthenticationFailed("Send an access token in the Authorization header.")
    return services.authentication.authenticate(token)


CurrentActor = Annotated[Actor, Depends(get_actor)]


def requires(permission: Permission) -> Callable[[Actor], Actor]:
    """A dependency that stops the request before the body is even used."""

    def check(actor: CurrentActor) -> Actor:
        actor.require(permission)
        return actor

    return check


IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9._:-]+$",
        description="A unique value for this request. Send the same value when you retry.",
    ),
]
