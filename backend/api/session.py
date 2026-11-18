"""Public session configuration for the frontend, and the current reviewer identity."""

from fastapi import APIRouter, Depends, Request

from backend.core.config import AuthMode
from backend.core.errors import NotConfiguredError
from backend.core.identity import Reviewer
from backend.dependencies.auth import get_reviewer
from backend.dependencies.container import get_container
from backend.schemas.common import StrictModel

router = APIRouter(tags=["session"])


class KeycloakClientConfig(StrictModel):
    base_url: str
    realm: str
    client_id: str
    redirect_uri: str
    logout_uri: str


class SessionConfig(StrictModel):
    auth_mode: str
    keycloak: KeycloakClientConfig | None = None


@router.get("/config", response_model=SessionConfig, summary="Public settings the frontend needs to sign in")
def session_config(request: Request) -> SessionConfig:
    settings = get_container(request).settings
    if settings.auth_mode is not AuthMode.KEYCLOAK:
        return SessionConfig(auth_mode=settings.auth_mode.value)
    if not (settings.keycloak_url and settings.keycloak_realm and settings.keycloak_client_id and settings.keycloak_redirect_uri):
        raise NotConfiguredError("Keycloak is not configured.", code="AUTH_NOT_CONFIGURED")
    return SessionConfig(
        auth_mode="keycloak",
        keycloak=KeycloakClientConfig(
            base_url=settings.keycloak_url,
            realm=settings.keycloak_realm,
            client_id=settings.keycloak_client_id,
            redirect_uri=settings.keycloak_redirect_uri,
            logout_uri=settings.keycloak_logout_uri or settings.keycloak_redirect_uri,
        ),
    )


@router.get("/me", response_model=Reviewer, summary="The reviewer identity behind the current request")
def current_reviewer(reviewer: Reviewer = Depends(get_reviewer)) -> Reviewer:
    return reviewer