"""Round-trip tests against real MinIO and PostgreSQL.

Skipped unless these environment variables are set in the terminal before running pytest:
  UW_TEST_MINIO_ENDPOINT, UW_TEST_MINIO_ACCESS_KEY, UW_TEST_MINIO_SECRET_KEY, UW_TEST_MINIO_BUCKET
  UW_TEST_MINIO_SECURE (optional, true or false)
  UW_TEST_DATABASE_URL

Use disposable test services. The PostgreSQL test leaves its rows in place.
"""

import os
import uuid
from datetime import datetime, timezone

import pytest

from backend.schemas.assessment import AssessmentRecord
from backend.schemas.common import AssessmentStatus
from backend.storage.minio_store import MinioDocumentStore
from backend.storage.postgres_repository import PostgresAssessmentRepository

MINIO_READY = all(
    os.environ.get(name)
    for name in ("UW_TEST_MINIO_ENDPOINT", "UW_TEST_MINIO_ACCESS_KEY", "UW_TEST_MINIO_SECRET_KEY", "UW_TEST_MINIO_BUCKET")
)
POSTGRES_READY = bool(os.environ.get("UW_TEST_DATABASE_URL"))


@pytest.mark.skipif(not MINIO_READY, reason="UW_TEST_MINIO_* variables are not set")
def test_minio_round_trip_against_a_live_server():
    store = MinioDocumentStore(
        endpoint=os.environ["UW_TEST_MINIO_ENDPOINT"],
        access_key=os.environ["UW_TEST_MINIO_ACCESS_KEY"],
        secret_key=os.environ["UW_TEST_MINIO_SECRET_KEY"],
        bucket=os.environ["UW_TEST_MINIO_BUCKET"],
        secure=os.environ.get("UW_TEST_MINIO_SECURE", "false").lower() == "true",
    )
    key = f"tests/{uuid.uuid4().hex}.txt"
    store.put_document(key, b"synthetic", "text/plain", {"test": "true"})
    try:
        assert store.get_document(key) == b"synthetic"
    finally:
        store.delete_document(key)


@pytest.mark.skipif(not POSTGRES_READY, reason="UW_TEST_DATABASE_URL is not set")
def test_postgres_round_trip_against_a_live_database():
    repo = PostgresAssessmentRepository(dsn=os.environ["UW_TEST_DATABASE_URL"])
    assessment_id = f"asm-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)
    record = AssessmentRecord(
        assessment_id=assessment_id,
        status=AssessmentStatus.UPLOADED,
        data_origin="mock",
        created_at=now,
        updated_at=now,
    )
    repo.create(record)
    assert repo.get(assessment_id).assessment_id == assessment_id
    assert any(item.assessment_id == assessment_id for item in repo.list_recent(200))