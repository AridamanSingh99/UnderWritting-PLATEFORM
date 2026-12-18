"""Assessment lifecycle: intake, analysis runs, report versions, and human decisions.

Status flow:
  uploaded -> processing -> review_ready | partial_review_ready | failed
  review_ready | partial_review_ready | failed -> processing   (a new run creates a new report version)
  review_ready | partial_review_ready -> decided               (one decision per assessment)

Runs execute as background tasks. Every failure path records a failure code and an audit event.
No failure is ever converted into a successful report.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from backend.core.config import Settings
from backend.core.errors import ConflictError, NotFoundError, StorageError, ValidationFailed
from backend.core.logging_utils import get_logger
from backend.core.metrics import emit_metric
from backend.schemas.agent_contracts import CoordinatorOutput, WorkflowContext
from backend.schemas.assessment import (
    AssessmentRecord,
    AuditEvent,
    AuditEventType,
    ReportVersionRef,
)
from backend.schemas.common import AssessmentStatus
from backend.schemas.decision import DecisionRecord, DecisionRequest
from backend.schemas.documents import DocumentRef
from backend.schemas.report import AssessmentReport, ReportStatus
from backend.services.agent_gateway import AgentGateway, AgentUnavailableError
from backend.services.report_builder import build_report
from backend.services.upload_validation import ValidatedFile
from backend.storage.interfaces import AssessmentRepository, DocumentStore

logger = get_logger("assessments")
_REVIEWABLE = {AssessmentStatus.REVIEW_READY, AssessmentStatus.PARTIAL_REVIEW_READY}
_IN_FLIGHT = {AssessmentStatus.UPLOADED, AssessmentStatus.PROCESSING}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class AssessmentService:
    def __init__(
        self,
        *,
        settings: Settings,
        documents: DocumentStore,
        repository: AssessmentRepository,
        gateway: AgentGateway,
    ) -> None:
        self._settings = settings
        self._documents = documents
        self._repository = repository
        self._gateway = gateway

    # ---- intake ------------------------------------------------------------------------------

    def submit(
        self,
        files: list[ValidatedFile],
        reviewer_id: str,
        application_fields: dict[str, str] | None = None,
    ) -> AssessmentRecord:
        assessment_id = _new_id("asm")
        now = utcnow()
        stored: list[DocumentRef] = []
        try:
            for file in files:
                document_id = _new_id("doc")
                key = f"applications/{assessment_id}/{document_id}/{file.original_filename}"
                digest = hashlib.sha256(file.data).hexdigest()
                self._documents.put_document(
                    key,
                    file.data,
                    file.content_type,
                    {"assessment_id": assessment_id, "document_id": document_id, "sha256": digest},
                )
                stored.append(
                    DocumentRef(
                        document_id=document_id,
                        role=file.role,
                        original_filename=file.original_filename,
                        content_type=file.content_type,
                        size_bytes=len(file.data),
                        sha256=digest,
                        storage_ref=key,
                        uploaded_at=now,
                    )
                )
            record = AssessmentRecord(
                assessment_id=assessment_id,
                status=AssessmentStatus.UPLOADED,
                data_origin=self._settings.data_origin,
                application_fields=application_fields or {},
                created_at=now,
                updated_at=now,
                documents=stored,
            )
            self._repository.create(record)
        except Exception:
            self._discard_documents(stored)
            raise
        self._audit(assessment_id, AuditEventType.DOCUMENTS_STORED, actor=reviewer_id, details={"document_count": len(stored)})
        self._audit(assessment_id, AuditEventType.ASSESSMENT_CREATED, actor=reviewer_id)
        return record

    def _discard_documents(self, documents: list[DocumentRef]) -> None:
        for document in documents:
            try:
                self._documents.delete_document(document.storage_ref)
            except Exception as exc:
                logger.warning("document_cleanup_failed error=%s", type(exc).__name__)

    # ---- queries -----------------------------------------------------------------------------

    def get(self, assessment_id: str) -> AssessmentRecord:
        record = self._repository.get(assessment_id)
        if record is None:
            raise NotFoundError(f"Assessment '{assessment_id}' was not found.")
        return record

    def list_recent(self, limit: int) -> list[AssessmentRecord]:
        return self._repository.list_recent(limit)

    def audit_trail(self, assessment_id: str) -> list[AuditEvent]:
        self.get(assessment_id)
        return self._repository.list_audit(assessment_id)

    def get_report(self, assessment_id: str, version: int | None = None) -> AssessmentReport:
        record = self.get(assessment_id)
        if not record.report_versions:
            if record.status is AssessmentStatus.FAILED:
                raise ConflictError(
                    f"No report is available because the assessment failed ({record.failure_code}).",
                    code="REPORT_UNAVAILABLE",
                )
            raise ConflictError("The report is not ready yet.", code="REPORT_NOT_READY")
        if version is None:
            target = record.report_versions[-1]
        else:
            target = next((ref for ref in record.report_versions if ref.version == version), None)
            if target is None:
                raise NotFoundError(f"Report version {version} was not found for this assessment.")
        raw = self._documents.get_document(target.report_ref)
        return AssessmentReport.model_validate_json(raw)

    # ---- runs --------------------------------------------------------------------------------

    def request_run(self, assessment_id: str, reviewer_id: str) -> AssessmentRecord:
        """Mark the assessment as processing and audit the request. The caller schedules process()."""
        record = self.get(assessment_id)
        if record.status is AssessmentStatus.DECIDED:
            raise ConflictError(
                "This assessment already has a recorded decision; start a new assessment instead.",
                code="ALREADY_DECIDED",
            )
        if record.status in _IN_FLIGHT:
            raise ConflictError("An analysis run is already in progress for this assessment.", code="ALREADY_PROCESSING")
        updated = self._save(record, status=AssessmentStatus.PROCESSING)
        self._audit(assessment_id, AuditEventType.RUN_REQUESTED, actor=reviewer_id)
        return updated

    def process(self, assessment_id: str) -> None:
        """Run the agent workflow. Designed to run as a background task."""
        started = time.perf_counter()
        outcome = self._run_pipeline(assessment_id)
        namespace = self._settings.metrics_namespace
        emit_metric(namespace, "AssessmentProcessed", 1, "Count", {"Outcome": outcome})
        emit_metric(
            namespace,
            "ProcessingDuration",
            (time.perf_counter() - started) * 1000,
            "Milliseconds",
            {"Outcome": outcome},
        )

    def _run_pipeline(self, assessment_id: str) -> str:
        try:
            record = self.get(assessment_id)
        except NotFoundError:
            logger.error("process_skipped_missing_assessment")
            return "missing"
        record = self._save(record, status=AssessmentStatus.PROCESSING)
        self._audit(assessment_id, AuditEventType.PROCESSING_STARTED, actor="system")

        context = WorkflowContext(
            assessment_id=assessment_id,
            correlation_id=_new_id("corr"),
            data_origin=record.data_origin,
            documents=record.documents,
            application_fields=record.application_fields,
            timeout_seconds=self._settings.agent_timeout_seconds,
        )
        try:
            raw_output = asyncio.run(self._run_gateway(context))
        except (TimeoutError, asyncio.TimeoutError):
            return self._fail(record, "AGENT_TIMEOUT", f"The agent workflow did not finish within {context.timeout_seconds:g} seconds.")
        except AgentUnavailableError as exc:
            return self._fail(record, "AGENT_UNAVAILABLE", str(exc))
        except Exception as exc:
            logger.error("assessment=%s agent_workflow_error=%s", assessment_id, type(exc).__name__)
            return self._fail(record, "AGENT_ERROR", "The agent workflow failed unexpectedly.")

        try:
            output = CoordinatorOutput.model_validate(raw_output)
        except ValidationError as exc:
            return self._fail(
                record,
                "AGENT_OUTPUT_MALFORMED",
                f"Coordinator output failed schema validation with {exc.error_count()} error(s).",
            )

        problem = self._contract_problem(output, record)
        if problem is not None:
            return self._fail(record, "AGENT_OUTPUT_MALFORMED", problem)

        if output.synthesis.payload is None:
            detail = output.synthesis.errors[0].message if output.synthesis.errors else "no report was produced"
            return self._fail(record, "SYNTHESIS_FAILED", f"The Synthesis Agent did not produce a report: {detail}")

        try:
            return self._persist_report(record, output)
        except StorageError as exc:
            return self._fail(record, exc.code, exc.message)
        except Exception as exc:
            logger.error("assessment=%s report_assembly_error=%s", assessment_id, type(exc).__name__)
            return self._fail(record, "REPORT_ASSEMBLY_ERROR", "The report could not be assembled from the agent outputs.")

    async def _run_gateway(self, context: WorkflowContext) -> Any:
        return await asyncio.wait_for(self._gateway.run(context), timeout=context.timeout_seconds)

    def _contract_problem(self, output: CoordinatorOutput, record: AssessmentRecord) -> str | None:
        if output.assessment_id != record.assessment_id:
            return "Coordinator output refers to a different assessment ID."
        for result in (output.retrieval, output.risk, output.compliance, output.synthesis):
            if result.data_origin != record.data_origin:
                return (
                    f"The {result.agent.value} result has data_origin '{result.data_origin}', "
                    f"which does not match the assessment data_origin '{record.data_origin}'."
                )
        return None

    def _persist_report(self, record: AssessmentRecord, output: CoordinatorOutput) -> str:
        assessment_id = record.assessment_id
        version = len(record.report_versions) + 1
        generated_at = utcnow()
        report = build_report(output, data_origin=record.data_origin, report_version=version, generated_at=generated_at)
        outputs_ref = f"assessments/{assessment_id}/agent-outputs-v{version}.json"
        report_ref = f"reports/{assessment_id}/report-v{version}.json"
        self._documents.put_document(
            outputs_ref,
            output.model_dump_json().encode("utf-8"),
            "application/json",
            {"assessment_id": assessment_id, "artifact": "agent-outputs", "version": str(version)},
        )
        self._documents.put_document(
            report_ref,
            report.model_dump_json().encode("utf-8"),
            "application/json",
            {"assessment_id": assessment_id, "artifact": "report", "version": str(version)},
        )
        version_ref = ReportVersionRef(
            version=version,
            report_ref=report_ref,
            outputs_ref=outputs_ref,
            report_status=report.status,
            generated_at=generated_at,
            data_origin=record.data_origin,
            agent_statuses=report.agent_statuses,
        )
        status = (
            AssessmentStatus.REVIEW_READY
            if report.status is ReportStatus.COMPLETE
            else AssessmentStatus.PARTIAL_REVIEW_READY
        )
        self._save(
            record,
            status=status,
            agent_statuses=report.agent_statuses,
            agent_outputs_ref=outputs_ref,
            report_ref=report_ref,
            report_version=version,
            report_versions=[*record.report_versions, version_ref],
            failure_code=None,
            failure_message=None,
        )
        self._audit(
            assessment_id,
            AuditEventType.REPORT_STORED,
            actor="system",
            details={"report_version": version, "report_status": report.status.value},
        )
        self._audit(
            assessment_id,
            AuditEventType.PROCESSING_COMPLETED,
            actor="system",
            details={"assessment_status": status.value},
        )
        return status.value

    def _fail(self, record: AssessmentRecord, code: str, message: str) -> str:
        logger.warning("assessment=%s failed code=%s", record.assessment_id, code)
        self._save(record, status=AssessmentStatus.FAILED, failure_code=code, failure_message=message)
        self._audit(record.assessment_id, AuditEventType.PROCESSING_FAILED, actor="system", details={"failure_code": code})
        return AssessmentStatus.FAILED.value

    # ---- human decision ----------------------------------------------------------------------

    def record_decision(self, assessment_id: str, reviewer_id: str, request: DecisionRequest) -> AssessmentRecord:
        """Record an underwriter's decision once. The platform never finalises a decision by itself."""
        record = self.get(assessment_id)
        if record.status is AssessmentStatus.DECIDED:
            raise ConflictError("A decision has already been recorded for this assessment.", code="ALREADY_DECIDED")
        if record.status not in _REVIEWABLE or record.report_version is None:
            raise ConflictError("The assessment is not awaiting human review.", code="NOT_AWAITING_REVIEW")
        if record.status is AssessmentStatus.PARTIAL_REVIEW_READY and not request.acknowledge_limitations:
            raise ValidationFailed(
                "This report contains unresolved agent failures or limitations. "
                "Set acknowledge_limitations to true to record a decision.",
                code="LIMITATIONS_NOT_ACKNOWLEDGED",
            )
        decision = DecisionRecord(
            decision=request.decision,
            rationale=request.rationale,
            modified_recommendation=request.modified_recommendation,
            reviewer_id=reviewer_id,
            decided_at=utcnow(),
            report_version=record.report_version,
            acknowledged_limitations=request.acknowledge_limitations,
        )
        updated = self._save(record, status=AssessmentStatus.DECIDED, decision=decision)
        self._audit(
            assessment_id,
            AuditEventType.DECISION_RECORDED,
            actor=reviewer_id,
            details={
                "decision": request.decision.value,
                "report_version": record.report_version,
                "acknowledged_limitations": request.acknowledge_limitations,
            },
        )
        return updated

    # ---- helpers -----------------------------------------------------------------------------

    def _save(self, record: AssessmentRecord, **changes: Any) -> AssessmentRecord:
        updated = record.model_copy(update={**changes, "updated_at": utcnow()})
        self._repository.save(updated)
        return updated

    def _audit(
        self,
        assessment_id: str,
        event_type: AuditEventType,
        *,
        actor: str,
        details: dict[str, str | int | bool | None] | None = None,
    ) -> None:
        event = AuditEvent(
            event_id=_new_id("evt"),
            assessment_id=assessment_id,
            event_type=event_type,
            occurred_at=utcnow(),
            actor=actor,
            details=details or {},
        )
        self._repository.append_audit(event)