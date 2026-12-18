"""Assessment records (persisted), API views, upload responses, and audit events."""

from datetime import datetime
from enum import Enum

from pydantic import Field

from backend.schemas.agent_contracts import AgentStatus
from backend.schemas.common import AssessmentStatus, DataOrigin, DocumentRole, StrictModel
from backend.schemas.decision import DecisionRecord
from backend.schemas.documents import DocumentRef
from backend.schemas.report import ReportStatus


class DocumentView(StrictModel):
    document_id: str
    role: DocumentRole
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime

    @classmethod
    def from_ref(cls, ref: DocumentRef) -> "DocumentView":
        return cls(
            document_id=ref.document_id,
            role=ref.role,
            original_filename=ref.original_filename,
            content_type=ref.content_type,
            size_bytes=ref.size_bytes,
            sha256=ref.sha256,
            uploaded_at=ref.uploaded_at,
        )


class ReportVersionRef(StrictModel):
    """Internal pointer to one stored report version. Storage keys never leave the backend."""

    version: int = Field(ge=1)
    report_ref: str
    outputs_ref: str
    report_status: ReportStatus
    generated_at: datetime
    data_origin: DataOrigin
    agent_statuses: dict[str, AgentStatus] = Field(default_factory=dict)


class ReportVersionSummary(StrictModel):
    version: int
    report_status: ReportStatus
    generated_at: datetime
    data_origin: DataOrigin
    agent_statuses: dict[str, AgentStatus] = Field(default_factory=dict)

    @classmethod
    def from_ref(cls, ref: ReportVersionRef) -> "ReportVersionSummary":
        return cls(
            version=ref.version,
            report_status=ref.report_status,
            generated_at=ref.generated_at,
            data_origin=ref.data_origin,
            agent_statuses=ref.agent_statuses,
        )


class AssessmentRecord(StrictModel):
    assessment_id: str = Field(min_length=1, max_length=64)
    status: AssessmentStatus
    data_origin: DataOrigin
    application_fields: dict[str, str] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentRef] = Field(default_factory=list)
    agent_statuses: dict[str, AgentStatus] = Field(default_factory=dict)
    agent_outputs_ref: str | None = None
    report_ref: str | None = None
    report_version: int | None = None
    report_versions: list[ReportVersionRef] = Field(default_factory=list)
    failure_code: str | None = None
    failure_message: str | None = None
    decision: DecisionRecord | None = None


class AssessmentView(StrictModel):
    assessment_id: str
    status: AssessmentStatus
    data_origin: DataOrigin
    created_at: datetime
    updated_at: datetime
    documents: list[DocumentView] = Field(default_factory=list)
    agent_statuses: dict[str, AgentStatus] = Field(default_factory=dict)
    report_available: bool
    report_version: int | None = None
    report_versions: list[ReportVersionSummary] = Field(default_factory=list)
    failure_code: str | None = None
    failure_message: str | None = None
    decision: DecisionRecord | None = None

    @classmethod
    def from_record(cls, record: AssessmentRecord) -> "AssessmentView":
        return cls(
            assessment_id=record.assessment_id,
            status=record.status,
            data_origin=record.data_origin,
            created_at=record.created_at,
            updated_at=record.updated_at,
            documents=[DocumentView.from_ref(doc) for doc in record.documents],
            agent_statuses=record.agent_statuses,
            report_available=bool(record.report_versions),
            report_version=record.report_version,
            report_versions=[ReportVersionSummary.from_ref(ref) for ref in record.report_versions],
            failure_code=record.failure_code,
            failure_message=record.failure_message,
            decision=record.decision,
        )


class UploadResponse(StrictModel):
    assessment_id: str
    status: AssessmentStatus
    data_origin: DataOrigin
    documents: list[DocumentView]
    message: str


class AssessmentListResponse(StrictModel):
    items: list[AssessmentView]
    count: int


class AuditEventType(str, Enum):
    DOCUMENTS_STORED = "documents_stored"
    ASSESSMENT_CREATED = "assessment_created"
    RUN_REQUESTED = "run_requested"
    PROCESSING_STARTED = "processing_started"
    PROCESSING_FAILED = "processing_failed"
    REPORT_STORED = "report_stored"
    PROCESSING_COMPLETED = "processing_completed"
    DECISION_RECORDED = "decision_recorded"


class AuditEvent(StrictModel):
    """One audit record. Details hold identifiers and outcomes only, never document or rationale text."""

    event_id: str = Field(min_length=1, max_length=64)
    assessment_id: str = Field(min_length=1, max_length=64)
    event_type: AuditEventType
    occurred_at: datetime
    actor: str = Field(min_length=1, max_length=64)
    details: dict[str, str | int | bool | None] = Field(default_factory=dict)


class AuditTrailResponse(StrictModel):
    assessment_id: str
    events: list[AuditEvent]