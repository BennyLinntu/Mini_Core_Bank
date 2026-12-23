"""Login and the signed-in user."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.security import OAuth2PasswordRequestForm

from bank.api.dependencies import CurrentActor, Services
from bank.api.schemas import Me, Token
from bank.security.permissions import ROLE_PERMISSIONS

router = APIRouter(prefix="/v1", tags=["session"])


@router.post("/auth/token")
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], services: Services) -> Token:
    token = services.authentication.login(form.username, form.password)
    return Token(access_token=token, expires_in=services.settings.access_token_minutes * 60)


@router.post("/auth/logout", status_code=204)
def logout(actor: CurrentActor, services: Services) -> Response:
    """Makes every token of this user invalid, on every device."""
    services.authentication.logout_everywhere(actor)
    return Response(status_code=204)


@router.get("/me")
def me(actor: CurrentActor) -> Me:
    return Me(
        username=actor.username,
        role=actor.role,
        customer_id=actor.customer_id,
        permissions=sorted(ROLE_PERMISSIONS[actor.role]),
    )
