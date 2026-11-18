"""Health endpoint. Reports the data origin and whether external services are in use."""

from fastapi import APIRouter, Request

from backend.core.config import AgentBackend, AuthMode, StorageBackend
from backend.dependencies.container import get_container
from backend.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    settings = get_container(request).settings
    external = (
        settings.storage_backend is StorageBackend.SELF_HOSTED
        or settings.auth_mode is AuthMode.KEYCLOAK
        or settings.agent_backend is AgentBackend.COORDINATOR
    )
    return HealthResponse(
        status="ok",
        version=settings.app_version,
        data_origin=settings.data_origin,
        storage_backend=settings.storage_backend.value,
        agent_backend=settings.agent_backend.value,
        external_services_enabled=external,
    )