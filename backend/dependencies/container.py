"""Dependency container. Wires storage, the agent gateway, services, and token verification.

Mock adapters are the default. The self-hosted adapters (MinIO, PostgreSQL) and Keycloak
verification are imported only when the settings require them, so mock mode needs no
external service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from backend.core.config import AgentBackend, AuthMode, Settings, StorageBackend
from backend.services.agent_gateway import AgentGateway, CoordinatorAdapter
from backend.services.assessment_service import AssessmentService
from backend.services.knowledge_service import KnowledgeService
from backend.services.mock_agents import MockAgentGateway
from backend.storage.interfaces import AssessmentRepository, DocumentStore
from backend.storage.mock import InMemoryAssessmentRepository, InMemoryDocumentStore


@dataclass(frozen=True)
class Container:
    settings: Settings
    documents: DocumentStore
    repository: AssessmentRepository
    gateway: AgentGateway
    assessments: AssessmentService
    knowledge: KnowledgeService
    token_verifier: Any | None


def build_container(
    settings: Settings,
    *,
    documents: DocumentStore | None = None,
    repository: AssessmentRepository | None = None,
    gateway: AgentGateway | None = None,
    token_verifier: Any | None = None,
) -> Container:
    if documents is None:
        documents = _default_documents(settings)
    if repository is None:
        repository = _default_repository(settings)
    if gateway is None:
        gateway = _default_gateway(settings)
    if token_verifier is None and settings.auth_mode is AuthMode.KEYCLOAK:
        token_verifier = _default_verifier(settings)
    return Container(
        settings=settings,
        documents=documents,
        repository=repository,
        gateway=gateway,
        assessments=AssessmentService(settings=settings, documents=documents, repository=repository, gateway=gateway),
        knowledge=KnowledgeService(documents=documents, repository=repository),
        token_verifier=token_verifier,
    )


def _default_documents(settings: Settings) -> DocumentStore:
    if settings.storage_backend is StorageBackend.SELF_HOSTED:
        from backend.storage.minio_store import MinioDocumentStore

        return MinioDocumentStore(
            endpoint=settings.minio_endpoint or "",
            access_key=settings.minio_access_key or "",
            secret_key=settings.minio_secret_key or "",
            bucket=settings.minio_bucket or "",
            secure=settings.minio_secure,
        )
    return InMemoryDocumentStore()


def _default_repository(settings: Settings) -> AssessmentRepository:
    if settings.storage_backend is StorageBackend.SELF_HOSTED:
        from backend.storage.postgres_repository import PostgresAssessmentRepository

        return PostgresAssessmentRepository(dsn=settings.database_url)
    return InMemoryAssessmentRepository()


def _default_gateway(settings: Settings) -> AgentGateway:
    if settings.agent_backend is AgentBackend.COORDINATOR:
        return CoordinatorAdapter()
    return MockAgentGateway(settings.mock_agent_scenario)


def _default_verifier(settings: Settings) -> Any:
    from backend.dependencies.keycloak import KeycloakTokenVerifier

    return KeycloakTokenVerifier(
        base_url=settings.keycloak_url or "",
        realm=settings.keycloak_realm or "",
        client_id=settings.keycloak_client_id or "",
    )


def get_container(request: Request) -> Container:
    return request.app.state.container