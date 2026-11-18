"""Shared test helpers. Every payload is synthetic."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.core.config import MockScenario, Settings
from backend.dependencies.container import Container, build_container
from backend.main import create_app
from backend.schemas.agent_contracts import WorkflowContext
from backend.schemas.common import DocumentRole
from backend.schemas.documents import DocumentRef

REVIEWER_HEADERS = {"X-Reviewer-Id": "uw-001", "X-Reviewer-Role": "underwriter"}
VIEWER_HEADERS = {"X-Reviewer-Id": "viewer-001", "X-Reviewer-Role": "viewer"}
PDF_BYTES = b"%PDF-1.4\n% Synthetic application for automated tests\n%%EOF\n"
TXT_BYTES = b"Synthetic supporting note for automated tests.\n"
JSON_BYTES = b'{"synthetic": true, "purpose": "test"}'
APPROVE_BODY = {"decision": "approve", "rationale": "Evidence reviewed; no changes required."}


def make_settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "agent_timeout_seconds": 5.0,
        "max_upload_bytes": 1024 * 1024,
        "max_supporting_documents": 2,
        "mock_agent_scenario": MockScenario.SUCCESS,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_client(settings: Settings | None = None, **container_overrides) -> tuple[TestClient, Container]:
    settings = settings or make_settings()
    container = build_container(settings, **container_overrides)
    app = create_app(settings, container)
    return TestClient(app), container


def upload(
    client: TestClient,
    *,
    application: tuple[str, bytes, str] | None = ("application.pdf", PDF_BYTES, "application/pdf"),
    supporting: tuple = (),
    headers: dict | None = None,
):
    files = []
    if application is not None:
        files.append(("application", application))
    files.extend(("supporting", item) for item in supporting)
    return client.post(
        "/applications/upload",
        files=files,
        headers=REVIEWER_HEADERS if headers is None else headers,
    )


def create_assessment(client: TestClient) -> str:
    response = upload(client)
    assert response.status_code == 202, response.text
    return response.json()["assessment_id"]


def sample_context() -> WorkflowContext:
    now = datetime.now(timezone.utc)
    document = DocumentRef(
        document_id="doc-000000000001",
        role=DocumentRole.APPLICATION,
        original_filename="application.pdf",
        content_type="application/pdf",
        size_bytes=len(PDF_BYTES),
        sha256="a" * 64,
        storage_ref="applications/asm-000000000001/doc-000000000001/application.pdf",
        uploaded_at=now,
    )
    return WorkflowContext(
        assessment_id="asm-000000000001",
        correlation_id="corr-000000000001",
        data_origin="mock",
        documents=[document],
        timeout_seconds=5.0,
    )