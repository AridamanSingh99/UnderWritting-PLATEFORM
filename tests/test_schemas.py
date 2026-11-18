import pytest
from pydantic import ValidationError

from backend.core.config import MockScenario
from backend.schemas.agent_contracts import (
    AgentName,
    AgentResult,
    AgentStatus,
    CoordinatorOutput,
    EvidencePassage,
    RetrievalPayload,
    RiskCategory,
    RiskPayload,
    SourceCitation,
)
from backend.schemas.decision import DecisionRequest
from backend.services.mock_agents import build_mock_output
from tests.helpers import sample_context


def test_modify_decision_requires_replacement_text():
    with pytest.raises(ValidationError):
        DecisionRequest(decision="modify", rationale="Valid rationale here.")


def test_non_modify_decision_rejects_replacement_text():
    with pytest.raises(ValidationError):
        DecisionRequest(decision="reject", rationale="Valid rationale here.", modified_recommendation="Changed.")


def test_risk_score_is_required_unless_undetermined():
    with pytest.raises(ValidationError):
        RiskPayload(category=RiskCategory.LOW)
    assert RiskPayload(category=RiskCategory.UNDETERMINED).score is None


def test_risk_score_bounds_are_enforced():
    with pytest.raises(ValidationError):
        RiskPayload(score=101, category=RiskCategory.HIGH)


def test_failed_agent_requires_error_and_forbids_payload():
    with pytest.raises(ValidationError):
        AgentResult[RetrievalPayload](agent="retrieval", status="failed", data_origin="mock")
    with pytest.raises(ValidationError):
        AgentResult[RetrievalPayload](
            agent="retrieval",
            status="failed",
            data_origin="mock",
            payload=RetrievalPayload(),
            errors=[{"code": "X", "message": "boom"}],
        )


def test_succeeded_agent_requires_payload():
    with pytest.raises(ValidationError):
        AgentResult[RetrievalPayload](agent="retrieval", status="succeeded", data_origin="mock")


def test_contracts_reject_unknown_fields():
    with pytest.raises(ValidationError):
        EvidencePassage(
            passage_id="p1",
            text="Synthetic text.",
            citation=SourceCitation(source_document_id="doc-1"),
            unexpected_field="value",
        )


def test_citation_page_must_be_positive():
    with pytest.raises(ValidationError):
        SourceCitation(source_document_id="doc-1", page=0)


def test_coordinator_output_rejects_agent_name_mismatch():
    raw = build_mock_output(sample_context(), MockScenario.SUCCESS).model_dump(mode="json")
    raw["retrieval"]["agent"] = "risk"
    with pytest.raises(ValidationError):
        CoordinatorOutput.model_validate(raw)


def test_valid_mock_output_round_trips_through_validation():
    raw = build_mock_output(sample_context(), MockScenario.SUCCESS).model_dump(mode="json")
    output = CoordinatorOutput.model_validate(raw)
    assert output.risk.status is AgentStatus.SUCCEEDED
    assert output.risk.agent is AgentName.RISK