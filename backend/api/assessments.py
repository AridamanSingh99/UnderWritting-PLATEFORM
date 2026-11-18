"""Assessment endpoints: history, status, runs, report versions, audit trail, and decisions."""

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request

from backend.core.identity import Reviewer
from backend.dependencies.auth import get_reviewer, require_underwriter
from backend.dependencies.container import get_container
from backend.schemas.assessment import AssessmentListResponse, AssessmentView, AuditTrailResponse
from backend.schemas.decision import DecisionRequest
from backend.schemas.report import AssessmentReport

router = APIRouter(prefix="/assessments", tags=["assessments"])


@router.get("", response_model=AssessmentListResponse, summary="List recent assessments (newest first)")
def list_assessments(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    reviewer: Reviewer = Depends(get_reviewer),
) -> AssessmentListResponse:
    records = get_container(request).assessments.list_recent(limit)
    items = [AssessmentView.from_record(record) for record in records]
    return AssessmentListResponse(items=items, count=len(items))


@router.get("/{assessment_id}", response_model=AssessmentView, summary="Get status, documents, and report versions")
def get_assessment(assessment_id: str, request: Request, reviewer: Reviewer = Depends(get_reviewer)) -> AssessmentView:
    return AssessmentView.from_record(get_container(request).assessments.get(assessment_id))


@router.post(
    "/{assessment_id}/runs",
    status_code=202,
    response_model=AssessmentView,
    summary="Start an analysis run (creates a new report version when it completes)",
)
def start_run(
    assessment_id: str,
    request: Request,
    background: BackgroundTasks,
    reviewer: Reviewer = Depends(require_underwriter),
) -> AssessmentView:
    container = get_container(request)
    record = container.assessments.request_run(assessment_id, reviewer.reviewer_id)
    background.add_task(container.assessments.process, assessment_id)
    return AssessmentView.from_record(record)


@router.get("/{assessment_id}/report", response_model=AssessmentReport, summary="Get a report (latest or a given version)")
def get_report(
    assessment_id: str,
    request: Request,
    version: int | None = Query(default=None, ge=1),
    reviewer: Reviewer = Depends(get_reviewer),
) -> AssessmentReport:
    return get_container(request).assessments.get_report(assessment_id, version)


@router.get("/{assessment_id}/audit", response_model=AuditTrailResponse, summary="Get the audit trail")
def get_audit_trail(assessment_id: str, request: Request, reviewer: Reviewer = Depends(get_reviewer)) -> AuditTrailResponse:
    events = get_container(request).assessments.audit_trail(assessment_id)
    return AuditTrailResponse(assessment_id=assessment_id, events=events)


@router.post("/{assessment_id}/decision", response_model=AssessmentView, summary="Record an underwriter decision")
def record_decision(
    assessment_id: str,
    body: DecisionRequest,
    request: Request,
    reviewer: Reviewer = Depends(require_underwriter),
) -> AssessmentView:
    record = get_container(request).assessments.record_decision(assessment_id, reviewer.reviewer_id, body)
    return AssessmentView.from_record(record)