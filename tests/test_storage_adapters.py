"""Storage adapters tested without running any external service.

* MinIO: the client is a mock object.
* PostgreSQL: the SQL runs against an in-memory SQLite database through a small adapter.
"""

import sqlite3
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from backend.core.errors import ConflictError, StorageError
from backend.schemas.assessment import AssessmentRecord, AuditEvent, AuditEventType
from backend.schemas.common import AssessmentStatus
from backend.schemas.knowledge import KnowledgeDocumentType, KnowledgeFileRecord
from backend.storage.minio_store import MinioDocumentStore
from backend.storage.postgres_repository import PostgresAssessmentRepository

# ---- MinIO ---------------------------------------------------------------------------------


def _minio(client=None):
    client = client or MagicMock()
    client.bucket_exists.return_value = True
    return MinioDocumentStore(endpoint="localhost:9000", access_key="k", secret_key="s", bucket="uw", client=client), client


def test_minio_store_writes_and_reads_objects():
    store, client = _minio()
    key = store.put_document("applications/a/b/app.pdf", b"%PDF-1.4 synthetic", "application/pdf", {"sha256": "x"})
    assert key == "applications/a/b/app.pdf"
    args = client.put_object.call_args
    assert args.args[0] == "uw"
    assert args.args[1] == key
    assert args.kwargs["content_type"] == "application/pdf"
    assert args.kwargs["length"] == len(b"%PDF-1.4 synthetic")

    response = MagicMock()
    response.read.return_value = b"abc"
    client.get_object.return_value = response
    assert store.get_document(key) == b"abc"
    response.close.assert_called_once()
    response.release_conn.assert_called_once()


def test_minio_store_creates_missing_bucket():
    client = MagicMock()
    client.bucket_exists.return_value = False
    MinioDocumentStore(endpoint="localhost:9000", access_key="k", secret_key="s", bucket="uw", client=client)
    client.make_bucket.assert_called_once_with("uw")


def test_minio_delete_removes_the_object():
    store, client = _minio()
    store.delete_document("reports/asm-1/report-v1.json")
    client.remove_object.assert_called_once_with("uw", "reports/asm-1/report-v1.json")


def test_minio_put_failure_becomes_storage_error():
    store, client = _minio()
    client.put_object.side_effect = RuntimeError("network down")
    with pytest.raises(StorageError):
        store.put_document("k", b"d", "text/plain", {})


def test_minio_get_failure_becomes_storage_error():
    store, client = _minio()
    client.get_object.side_effect = RuntimeError("missing")
    with pytest.raises(StorageError):
        store.get_document("k")


# ---- PostgreSQL (real SQL on SQLite) -------------------------------------------------------


class _Cursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._cursor.close()
        return False

    def execute(self, sql, params=()):
        self._cursor.execute(sql.replace("%s", "?"), params)

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def rowcount(self):
        return self._cursor.rowcount


class _Connection:
    def __init__(self, db):
        self._db = db

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._db.commit()
        return False

    def cursor(self):
        return _Cursor(self._db.cursor())


@pytest.fixture
def repo():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    return PostgresAssessmentRepository(connect=lambda: _Connection(db))


def _record(assessment_id="asm-000000000001", created=datetime(2026, 10, 13, 9, 0, tzinfo=timezone.utc)):
    return AssessmentRecord(
        assessment_id=assessment_id,
        status=AssessmentStatus.UPLOADED,
        data_origin="mock",
        created_at=created,
        updated_at=created,
    )


def _event(assessment_id, minute, event_id="evt-1"):
    return AuditEvent(
        event_id=event_id,
        assessment_id=assessment_id,
        event_type=AuditEventType.ASSESSMENT_CREATED,
        occurred_at=datetime(2026, 10, 13, 9, minute, tzinfo=timezone.utc),
        actor="uw-001",
    )


def test_create_then_get_round_trips_the_record(repo):
    repo.create(_record())
    loaded = repo.get("asm-000000000001")
    assert loaded is not None
    assert loaded.status is AssessmentStatus.UPLOADED


def test_duplicate_create_is_a_conflict(repo):
    repo.create(_record())
    with pytest.raises(ConflictError):
        repo.create(_record())


def test_get_returns_none_for_unknown_assessment(repo):
    assert repo.get("asm-missing") is None


def test_save_updates_the_status(repo):
    repo.create(_record())
    repo.save(_record().model_copy(update={"status": AssessmentStatus.FAILED}))
    assert repo.get("asm-000000000001").status is AssessmentStatus.FAILED


def test_list_recent_is_newest_first_and_excludes_audit_and_knowledge(repo):
    older = _record("asm-000000000001")
    newer = _record("asm-000000000002", created=datetime(2026, 10, 14, tzinfo=timezone.utc))
    repo.create(older)
    repo.create(newer)
    repo.append_audit(_event("asm-000000000001", 1))
    repo.save_knowledge(
        KnowledgeFileRecord(
            file_id="kb-000000000001",
            original_filename="policy.txt",
            content_type="text/plain",
            size_bytes=10,
            sha256="b" * 64,
            storage_ref="knowledge/policy/kb-000000000001/policy.txt",
            document_type=KnowledgeDocumentType.POLICY,
            approval_reference="GOV-2026-014",
            approved_by="governance.lead",
            uploaded_by="uw-001",
            uploaded_at=datetime(2026, 10, 13, 9, 2, tzinfo=timezone.utc),
        )
    )
    ids = [record.assessment_id for record in repo.list_recent(10)]
    assert ids == ["asm-000000000002", "asm-000000000001"]


def test_audit_events_round_trip_in_time_order(repo):
    repo.append_audit(_event("asm-000000000001", 5, event_id="evt-b"))
    repo.append_audit(_event("asm-000000000001", 2, event_id="evt-a"))
    events = repo.list_audit("asm-000000000001")
    assert [event.event_id for event in events] == ["evt-a", "evt-b"]


def test_knowledge_registry_round_trip(repo):
    record = KnowledgeFileRecord(
        file_id="kb-000000000002",
        original_filename="case.json",
        content_type="application/json",
        size_bytes=20,
        sha256="c" * 64,
        storage_ref="knowledge/historical_case/kb-000000000002/case.json",
        document_type=KnowledgeDocumentType.HISTORICAL_CASE,
        approval_reference="GOV-2026-021",
        approved_by="governance.lead",
        uploaded_by="uw-001",
        uploaded_at=datetime(2026, 10, 13, 9, 3, tzinfo=timezone.utc),
    )
    repo.save_knowledge(record)
    assert [item.file_id for item in repo.list_knowledge()] == ["kb-000000000002"]


def test_database_driver_failure_becomes_storage_error():
    def broken_connect():
        raise RuntimeError("connection refused")

    with pytest.raises(StorageError):
        PostgresAssessmentRepository(connect=broken_connect)


def test_postgres_repository_requires_a_connection_string():
    with pytest.raises(ValueError):
        PostgresAssessmentRepository(dsn=None)