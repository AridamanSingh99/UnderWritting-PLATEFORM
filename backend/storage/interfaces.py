"""Storage interfaces. The API and services depend only on these protocols, so mock and AWS
implementations can be swapped without changing routes or business logic."""

from typing import Protocol

from backend.schemas.assessment import AssessmentRecord, AuditEvent
from backend.schemas.knowledge import KnowledgeFileRecord


class DocumentStore(Protocol):
    """Object storage for uploads, agent outputs, reports, and knowledge files (S3 in AWS mode)."""

    def put_document(self, key: str, data: bytes, content_type: str, metadata: dict[str, str]) -> str: ...

    def get_document(self, key: str) -> bytes: ...

    def delete_document(self, key: str) -> None: ...


class AssessmentRepository(Protocol):
    """Metadata, status, audit, and knowledge-file registry (DynamoDB in AWS mode)."""

    def create(self, record: AssessmentRecord) -> None: ...

    def get(self, assessment_id: str) -> AssessmentRecord | None: ...

    def save(self, record: AssessmentRecord) -> None: ...

    def list_recent(self, limit: int) -> list[AssessmentRecord]: ...

    def append_audit(self, event: AuditEvent) -> None: ...

    def list_audit(self, assessment_id: str) -> list[AuditEvent]: ...

    def save_knowledge(self, record: KnowledgeFileRecord) -> None: ...

    def list_knowledge(self) -> list[KnowledgeFileRecord]: ...