"""Runtime configuration loaded from environment variables and an optional local .env file.

Mock mode (the default) needs no external services. Self-hosted mode uses MinIO for documents,
PostgreSQL for records and audit, and Keycloak for sign-in. No cloud account is required.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class StorageBackend(str, Enum):
    MOCK = "mock"
    SELF_HOSTED = "self_hosted"


class AgentBackend(str, Enum):
    MOCK = "mock"
    COORDINATOR = "coordinator"


class AuthMode(str, Enum):
    DEV_HEADERS = "dev_headers"
    KEYCLOAK = "keycloak"


class MockScenario(str, Enum):
    SUCCESS = "success"
    HIGH_RISK = "high_risk"
    MISSING_DOCUMENTS = "missing_documents"
    PARTIAL_FAILURE = "partial_failure"
    TIMEOUT = "timeout"
    MALFORMED = "malformed"


def _require(context: str, values: dict[str, str | None]) -> None:
    """Raise a clear error naming every setting that is missing."""
    missing = sorted(name for name, value in values.items() if not value)
    if missing:
        raise ValueError(f"{context} requires: {', '.join(missing)}.")


class Settings(BaseSettings):
    """Application settings. Field names map to upper-case environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["local", "test", "production"] = "local"
    app_version: str = "0.3.0"
    storage_backend: StorageBackend = StorageBackend.MOCK
    agent_backend: AgentBackend = AgentBackend.MOCK
    mock_agent_scenario: MockScenario = MockScenario.SUCCESS
    agent_timeout_seconds: float = Field(default=60.0, gt=0, le=900)
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    max_supporting_documents: int = Field(default=5, ge=0, le=20)

    auth_mode: AuthMode = AuthMode.DEV_HEADERS
    keycloak_url: str | None = None  # for example http://localhost:8080
    keycloak_realm: str | None = None  # for example underwriting
    keycloak_client_id: str | None = None
    keycloak_redirect_uri: str | None = None  # for example http://localhost:8000/
    keycloak_logout_uri: str | None = None

    minio_endpoint: str | None = None  # host:port, for example localhost:9000
    minio_access_key: str | None = None
    minio_secret_key: str | None = None
    minio_bucket: str | None = None
    minio_secure: bool = False  # True when MinIO is served over HTTPS
    database_url: str | None = None  # postgresql://user:password@localhost:5432/underwriting

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"
    metrics_namespace: str = Field(default="UnderwritingPlatform", min_length=1, max_length=255)

    @property
    def data_origin(self) -> Literal["mock", "live"]:
        """'mock' whenever the analysis comes from mock agents, so reports are labelled honestly."""
        return "mock" if self.agent_backend is AgentBackend.MOCK else "live"

    @model_validator(mode="after")
    def _check_consistency(self) -> "Settings":
        if self.app_env == "production" and self.auth_mode is AuthMode.DEV_HEADERS:
            raise ValueError("AUTH_MODE=dev_headers is not permitted when APP_ENV=production.")
        if self.auth_mode is AuthMode.KEYCLOAK:
            _require(
                "AUTH_MODE=keycloak",
                {
                    "KEYCLOAK_URL": self.keycloak_url,
                    "KEYCLOAK_REALM": self.keycloak_realm,
                    "KEYCLOAK_CLIENT_ID": self.keycloak_client_id,
                    "KEYCLOAK_REDIRECT_URI": self.keycloak_redirect_uri,
                    "KEYCLOAK_LOGOUT_URI": self.keycloak_logout_uri,
                },
            )
        if self.storage_backend is StorageBackend.SELF_HOSTED:
            _require(
                "STORAGE_BACKEND=self_hosted",
                {
                    "MINIO_ENDPOINT": self.minio_endpoint,
                    "MINIO_ACCESS_KEY": self.minio_access_key,
                    "MINIO_SECRET_KEY": self.minio_secret_key,
                    "MINIO_BUCKET": self.minio_bucket,
                    "DATABASE_URL": self.database_url,
                },
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()