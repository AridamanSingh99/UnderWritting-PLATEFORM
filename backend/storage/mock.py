"""In-memory storage for local development and tests. No network, no credentials, and no
persistence across process restarts."""

import threading

from backend.core.errors import ConflictError, StorageError
from backend.schemas.assessment import AssessmentRecord, AuditEvent
from backend.schemas.knowledge import KnowledgeFileRecord


class InMemoryDocumentStore:
    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}
        self._metadata: dict[str, dict[str, str]] = {}
        self._lock = threading.Lock()

    def put_document(self, key: str, data: bytes, content_type: str, metadata: dict[str, str]) -> str:
        with self._lock:
            self._objects[key] = bytes(data)
            self._metadata[key] = {**metadata, "content_type": content_type}
        return key

    def get_document(self, key: str) -> bytes:
        with self._lock:
            try:
                return self._objects[key]
            except KeyError as exc:
                raise StorageError("Stored document is missing.") from exc

    def delete_document(self, key: str) -> None:
        with self._lock:
            self._objects.pop(key, None)
            self._metadata.pop(key, None)


class InMemoryAssessmentRepository:
    def __init__(self) -> None:
        self._records: dict[str, AssessmentRecord] = {}
        self._audit: dict[str, list[AuditEvent]] = {}
        self._knowledge: dict[str, KnowledgeFileRecord] = {}
        self._lock = threading.Lock()

    def create(self, record: AssessmentRecord) -> None:
        with self._lock:
            if record.assessment_id in self._records:
                raise ConflictError("Assessment already exists.", code="ASSESSMENT_EXISTS")
            self._records[record.assessment_id] = record

    def get(self, assessment_id: str) -> AssessmentRecord | None:
        with self._lock:
            return self._records.get(assessment_id)

    def save(self, record: AssessmentRecord) -> None:
        with self._lock:
            self._records[record.assessment_id] = record

    def list_recent(self, limit: int) -> list[AssessmentRecord]:
        with self._lock:
            ordered = sorted(self._records.values(), key=lambda item: item.created_at, reverse=True)
            return ordered[:limit]

    def append_audit(self, event: AuditEvent) -> None:
        with self._lock:
            self._audit.setdefault(event.assessment_id, []).append(event)

    def list_audit(self, assessment_id: str) -> list[AuditEvent]:
        with self._lock:
            return list(self._audit.get(assessment_id, []))

    def save_knowledge(self, record: KnowledgeFileRecord) -> None:
        with self._lock:
            self._knowledge[record.file_id] = record

    def list_knowledge(self) -> list[KnowledgeFileRecord]:
        with self._lock:
            return sorted(self._knowledge.values(), key=lambda item: item.uploaded_at, reverse=True)