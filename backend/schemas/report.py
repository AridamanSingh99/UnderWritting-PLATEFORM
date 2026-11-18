"""The final structured assessment report that the frontend displays and reviewers decide on."""

from datetime import datetime
from enum import Enum

from pydantic import Field

from backend.schemas.agent_contracts import (
    AgentStatus,
    CompliancePayload,
    EvidencePassage,
    Finding,
    RiskPayload,
)
from backend.schemas.common import DataOrigin, StrictModel


class ReportStatus(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"


class UnresolvedIssue(StrictModel):
    source: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1000)


class AssessmentReport(StrictModel):
    assessment_id: str
    report_version: int = Field(ge=1)
    generated_at: datetime
    data_origin: DataOrigin
    status: ReportStatus
    disclaimer: str
    executive_summary: str
    findings: list[Finding] = Field(default_factory=list)
    risk: RiskPayload | None = None
    compliance: CompliancePayload | None = None
    evidence: list[EvidencePassage] = Field(default_factory=list)
    unresolved_issues: list[UnresolvedIssue] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    recommendation_for_review: str
    agent_statuses: dict[str, AgentStatus] = Field(default_factory=dict)