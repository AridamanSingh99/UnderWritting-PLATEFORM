"""Pydantic contracts exchanged between the backend and the agents.

Persons 1 and 2 must produce data that validates against these models. Any change needs
agreement from all three owners, because the Coordinator output is validated here.
"""

from enum import Enum
from typing import Generic, TypeVar

from pydantic import Field, model_validator

from backend.schemas.common import DataOrigin, StrictModel
from backend.schemas.documents import DocumentRef

T = TypeVar("T")


class AgentName(str, Enum):
    RETRIEVAL = "retrieval"
    RISK = "risk"
    COMPLIANCE = "compliance"
    SYNTHESIS = "synthesis"


class AgentStatus(str, Enum):
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    MALFORMED = "malformed"
    NOT_RUN = "not_run"


# ---- Retrieval (Person 2 produces the content, Person 1 calls the agent) -------------------

class SourceCitation(StrictModel):
    source_document_id: str = Field(min_length=1, max_length=64)
    page: int | None = Field(default=None, ge=1)
    section: str | None = Field(default=None, max_length=200)


class EvidencePassage(StrictModel):
    passage_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=2000)
    citation: SourceCitation
    relevance_score: float | None = Field(default=None, ge=0.0, le=1.0)


class RetrievalPayload(StrictModel):
    passages: list[EvidencePassage] = Field(default_factory=list)


# ---- Risk (Person 2) -----------------------------------------------------------------------

class RiskCategory(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNDETERMINED = "undetermined"


class RiskReason(StrictModel):
    rule_id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1000)
    evidence_refs: list[str] = Field(default_factory=list)


class RiskPayload(StrictModel):
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    category: RiskCategory
    reasons: list[RiskReason] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    calibrated: bool = False

    @model_validator(mode="after")
    def _score_required_unless_undetermined(self) -> "RiskPayload":
        if self.score is None and self.category is not RiskCategory.UNDETERMINED:
            raise ValueError("score is required unless category is 'undetermined'.")
        return self


# ---- Compliance (Person 2) -----------------------------------------------------------------

class ComplianceOutcome(str, Enum):
    COMPLIANT = "compliant"
    NON_COMPLIANT = "non_compliant"
    INCOMPLETE = "incomplete"
    UNDETERMINED = "undetermined"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ComplianceViolation(StrictModel):
    rule_id: str = Field(min_length=1, max_length=64)
    severity: Severity
    rationale: str = Field(min_length=1, max_length=1000)
    remediation: str = Field(default="", max_length=1000)
    evidence_refs: list[str] = Field(default_factory=list)


class CompliancePayload(StrictModel):
    outcome: ComplianceOutcome
    missing_documents: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    violations: list[ComplianceViolation] = Field(default_factory=list)


# ---- Synthesis (Person 1) ------------------------------------------------------------------

class Finding(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list)
    source_agents: list[AgentName] = Field(default_factory=list)


class SynthesisPayload(StrictModel):
    executive_summary: str = Field(min_length=1, max_length=3000)
    findings: list[Finding] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    recommendation_for_review: str = Field(min_length=1, max_length=1000)


# ---- Envelopes -----------------------------------------------------------------------------

class AgentError(StrictModel):
    code: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=500)


class AgentResult(StrictModel, Generic[T]):
    """Standard envelope for one agent's output. Failed agents must carry an error and no payload."""

    agent: AgentName
    status: AgentStatus
    data_origin: DataOrigin
    payload: T | None = None
    errors: list[AgentError] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_status_consistency(self) -> "AgentResult":
        if self.status in (AgentStatus.SUCCEEDED, AgentStatus.PARTIAL) and self.payload is None:
            raise ValueError(f"payload is required when status is '{self.status.value}'.")
        if self.status in (AgentStatus.FAILED, AgentStatus.TIMED_OUT, AgentStatus.MALFORMED):
            if not self.errors:
                raise ValueError(f"errors are required when status is '{self.status.value}'.")
            if self.payload is not None:
                raise ValueError(f"payload must be empty when status is '{self.status.value}'.")
        return self


class WorkflowContext(StrictModel):
    """What the backend hands to the Coordinator Agent."""

    assessment_id: str = Field(min_length=1, max_length=64)
    correlation_id: str = Field(min_length=1, max_length=64)
    data_origin: DataOrigin
    documents: list[DocumentRef] = Field(min_length=1)
    application_fields: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float = Field(gt=0)


class CoordinatorOutput(StrictModel):
    """What the backend expects back from the Coordinator Agent."""

    assessment_id: str = Field(min_length=1, max_length=64)
    retrieval: AgentResult[RetrievalPayload]
    risk: AgentResult[RiskPayload]
    compliance: AgentResult[CompliancePayload]
    synthesis: AgentResult[SynthesisPayload]

    @model_validator(mode="after")
    def _check_agent_identity(self) -> "CoordinatorOutput":
        slots = {
            "retrieval": self.retrieval,
            "risk": self.risk,
            "compliance": self.compliance,
            "synthesis": self.synthesis,
        }
        for slot, result in slots.items():
            if result.agent.value != slot:
                raise ValueError(f"'{slot}' result reports agent '{result.agent.value}'.")
        return self