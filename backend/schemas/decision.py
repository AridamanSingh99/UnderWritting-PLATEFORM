"""Human underwriter decisions: request validation and the persisted audit-ready record."""

from datetime import datetime
from enum import Enum

from pydantic import Field, model_validator

from backend.schemas.common import StrictModel


class DecisionType(str, Enum):
    APPROVE = "approve"
    MODIFY = "modify"
    REJECT = "reject"


class DecisionRequest(StrictModel):
    """Body of POST /assessments/{id}/decision."""

    decision: DecisionType
    rationale: str = Field(min_length=5, max_length=2000)
    modified_recommendation: str | None = Field(default=None, min_length=5, max_length=2000)
    acknowledge_limitations: bool = False

    @model_validator(mode="after")
    def _check_modification(self) -> "DecisionRequest":
        if self.decision is DecisionType.MODIFY and not self.modified_recommendation:
            raise ValueError("modified_recommendation is required when decision is 'modify'.")
        if self.decision is not DecisionType.MODIFY and self.modified_recommendation:
            raise ValueError("modified_recommendation is only allowed when decision is 'modify'.")
        return self


class DecisionRecord(StrictModel):
    """The decision as persisted. Reviewer identity and timestamp are stored for audit."""

    decision: DecisionType
    rationale: str
    modified_recommendation: str | None = None
    reviewer_id: str
    decided_at: datetime
    report_version: int
    acknowledged_limitations: bool