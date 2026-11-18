"""PostgreSQL repository: assessments, audit events, and the knowledge-file registry.

One table with this layout:
  assessment_id  partition key: an assessment ID, or '_knowledge' for the registry
  item_type      sort key: 'META', 'AUDIT#<iso-time>#<event_id>', or 'KNOWLEDGE#<file_id>'
  sort_time      ISO-8601 UTC time used for ordering
  status         assessment status (META rows only)
  payload        the full record as JSON text
Primary key: (assessment_id, item_type).

The psycopg driver is imported only when no connection factory is injected.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from backend.core.errors import ConflictError, StorageError
from backend.core.logging_utils import get_logger
from backend.schemas.assessment import AssessmentRecord, AuditEvent
from backend.schemas.knowledge import KnowledgeFileRecord

logger = get_logger("storage.postgres")

META_KEY = "META"
AUDIT_PREFIX = "AUDIT#"
KNOWLEDGE_PARTITION = "_knowledge"
KNOWLEDGE_PREFIX = "KNOWLEDGE#"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS uw_records (
    assessment_id TEXT NOT NULL,
    item_type     TEXT NOT NULL,
    sort_time     TEXT NOT NULL DEFAULT '',
    status        TEXT,
    payload       TEXT NOT NULL,
    PRIMARY KEY (assessment_id, item_type)
)
"""

_INSERT_IF_NEW = """
INSERT INTO uw_records (assessment_id, item_type, sort_time, status, payload)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (assessment_id, item_type) DO NOTHING
"""

_UPSERT = """
INSERT INTO uw_records (assessment_id, item_type, sort_time, status, payload)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (assessment_id, item_type) DO UPDATE SET
    sort_time = EXCLUDED.sort_time,
    status = EXCLUDED.status,
    payload = EXCLUDED.payload
"""


class PostgresAssessmentRepository:
    """Implements the AssessmentRepository protocol using one PostgreSQL table."""

    def __init__(self, *, dsn: str | None = None, connect: Callable[[], Any] | None = None) -> None:
        if connect is None:
            if not dsn:
                raise ValueError("A PostgreSQL connection string (DATABASE_URL) is required.")
            import psycopg  # imported lazily so mock mode never needs it

            def connect() -> Any:
                return psycopg.connect(dsn, autocommit=True)

        self._connect = connect
        self._execute("schema", _SCHEMA)

    # ---- low-level helper --------------------------------------------------------------------

    def _execute(self, action: str, sql: str, params: tuple[Any, ...] = (), fetch: bool = False) -> tuple[list[Any], int]:
        """Run one statement. Returns (rows, rowcount). Any driver error becomes a StorageError."""
        try:
            with self._connect() as conn:
                with conn.cursor() as cursor:
                    cursor.execute(sql, params)
                    rows = cursor.fetchall() if fetch else []
                    return rows, cursor.rowcount
        except Exception as exc:
            logger.error("postgres_%s_failed error=%s", action, type(exc).__name__)
            raise StorageError("Assessment storage is unavailable. Try again later.") from exc

    # ---- assessments -------------------------------------------------------------------------

    def create(self, record: AssessmentRecord) -> None:
        _, inserted = self._execute("create", _INSERT_IF_NEW, self._meta_row(record))
        if inserted == 0:
            raise ConflictError("Assessment already exists.", code="ASSESSMENT_EXISTS")

    def get(self, assessment_id: str) -> AssessmentRecord | None:
        rows, _ = self._execute(
            "get",
            "SELECT payload FROM uw_records WHERE assessment_id = %s AND item_type = %s",
            (assessment_id, META_KEY),
            fetch=True,
        )
        return AssessmentRecord.model_validate_json(rows[0][0]) if rows else None

    def save(self, record: AssessmentRecord) -> None:
        self._execute("save", _UPSERT, self._meta_row(record))

    def list_recent(self, limit: int) -> list[AssessmentRecord]:
        rows, _ = self._execute(
            "list",
            "SELECT payload FROM uw_records WHERE item_type = %s ORDER BY sort_time DESC LIMIT %s",
            (META_KEY, limit),
            fetch=True,
        )
        return [AssessmentRecord.model_validate_json(row[0]) for row in rows]

    def _meta_row(self, record: AssessmentRecord) -> tuple[Any, ...]:
        return (
            record.assessment_id,
            META_KEY,
            record.created_at.isoformat(),
            record.status.value,
            record.model_dump_json(),
        )

    # ---- audit -------------------------------------------------------------------------------

    def append_audit(self, event: AuditEvent) -> None:
        item_type = f"{AUDIT_PREFIX}{event.occurred_at.isoformat()}#{event.event_id}"
        self._execute(
            "audit_write",
            _INSERT_IF_NEW,
            (event.assessment_id, item_type, "", None, event.model_dump_json()),
        )

    def list_audit(self, assessment_id: str) -> list[AuditEvent]:
        rows, _ = self._execute(
            "audit_read",
            "SELECT payload FROM uw_records WHERE assessment_id = %s AND item_type LIKE %s ORDER BY item_type",
            (assessment_id, f"{AUDIT_PREFIX}%"),
            fetch=True,
        )
        return [AuditEvent.model_validate_json(row[0]) for row in rows]

    # ---- knowledge registry ------------------------------------------------------------------

    def save_knowledge(self, record: KnowledgeFileRecord) -> None:
        self._execute(
            "knowledge_write",
            _UPSERT,
            (
                KNOWLEDGE_PARTITION,
                f"{KNOWLEDGE_PREFIX}{record.file_id}",
                record.uploaded_at.isoformat(),
                None,
                record.model_dump_json(),
            ),
        )

    def list_knowledge(self) -> list[KnowledgeFileRecord]:
        rows, _ = self._execute(
            "knowledge_read",
            "SELECT payload FROM uw_records WHERE assessment_id = %s AND item_type LIKE %s ORDER BY sort_time DESC",
            (KNOWLEDGE_PARTITION, f"{KNOWLEDGE_PREFIX}%"),
            fetch=True,
        )
        return [KnowledgeFileRecord.model_validate_json(row[0]) for row in rows]