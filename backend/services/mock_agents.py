"""Mock agent gateway for local development and tests.

Every output is labelled as mock (data_origin='mock' and '[MOCK]' text) and uses synthetic content.
Nothing here reads the uploaded file, calls a model, or makes a network request.
"""

from __future__ import annotations

import asyncio
from typing import Any

from backend.core.config import MockScenario
from backend.schemas.agent_contracts import (
    AgentError,
    AgentName,
    AgentResult,
    AgentStatus,
    CompliancePayload,
    ComplianceOutcome,
    ComplianceViolation,
    CoordinatorOutput,
    EvidencePassage,
    Finding,
    RetrievalPayload,
    RiskCategory,
    RiskPayload,
    RiskReason,
    Severity,
    SourceCitation,
    SynthesisPayload,
    WorkflowContext,
)
from backend.schemas.documents import DocumentRef

MOCK_ORIGIN = "mock"
_PASSAGE_LIMITATION = "MOCK: passages are synthetic placeholders and were not extracted from the uploaded document."
_RISK_LIMITATION = "MOCK: score is not calibrated and has not been validated by underwriting professionals."
_RISK_BY_SCENARIO: dict[MockScenario, tuple[float, RiskCategory]] = {
    MockScenario.HIGH_RISK: (82.0, RiskCategory.HIGH),
    MockScenario.MISSING_DOCUMENTS: (50.0, RiskCategory.MEDIUM),
}


class MockAgentGateway:
    """Returns synthetic Coordinator output for the configured scenario."""

    def __init__(self, scenario: MockScenario = MockScenario.SUCCESS) -> None:
        self._scenario = scenario

    async def run(self, context: WorkflowContext) -> dict[str, Any]:
        if self._scenario is MockScenario.TIMEOUT:
            await asyncio.sleep(3600)  # the service's timeout cancels this coroutine
        if self._scenario is MockScenario.MALFORMED:
            return {"assessment_id": context.assessment_id, "retrieval": "not-an-agent-result"}
        return build_mock_output(context, self._scenario).model_dump(mode="json")


def build_mock_output(context: WorkflowContext, scenario: MockScenario) -> CoordinatorOutput:
    """Construct a valid, clearly labelled mock Coordinator output."""
    passages = [_passage(doc, index) for index, doc in enumerate(context.documents[:2], start=1)]
    passage_ids = [passage.passage_id for passage in passages]

    retrieval = AgentResult[RetrievalPayload](
        agent=AgentName.RETRIEVAL,
        status=AgentStatus.SUCCEEDED,
        data_origin=MOCK_ORIGIN,
        payload=RetrievalPayload(passages=passages),
        limitations=[_PASSAGE_LIMITATION],
    )
    synthesis_issues = (
        ["MOCK: the Risk Agent did not return a score in this scenario."]
        if scenario is MockScenario.PARTIAL_FAILURE
        else []
    )
    synthesis = AgentResult[SynthesisPayload](
        agent=AgentName.SYNTHESIS,
        status=AgentStatus.SUCCEEDED,
        data_origin=MOCK_ORIGIN,
        payload=SynthesisPayload(
            executive_summary=f"MOCK summary for scenario '{scenario.value}'. No underwriting decision has been made.",
            findings=[
                Finding(
                    title="MOCK finding",
                    detail="Synthetic finding that links to the first mock passage.",
                    evidence_refs=passage_ids[:1],
                    source_agents=[AgentName.RETRIEVAL],
                )
            ],
            disagreements=[],
            unresolved_issues=synthesis_issues,
            recommendation_for_review="MOCK: route to an authorised human underwriter for review.",
        ),
    )
    return CoordinatorOutput(
        assessment_id=context.assessment_id,
        retrieval=retrieval,
        risk=_risk_result(scenario, passage_ids),
        compliance=_compliance_result(scenario),
        synthesis=synthesis,
    )


def _passage(doc: DocumentRef, index: int) -> EvidencePassage:
    return EvidencePassage(
        passage_id=f"{doc.document_id}-p{index}",
        text=f"MOCK placeholder passage for the {doc.role.value} document. Not extracted from the uploaded file.",
        citation=SourceCitation(source_document_id=doc.document_id, page=1, section=f"MOCK section {index}"),
        relevance_score=0.5,
    )


def _risk_result(scenario: MockScenario, passage_ids: list[str]) -> AgentResult[RiskPayload]:
    if scenario is MockScenario.PARTIAL_FAILURE:
        return AgentResult[RiskPayload](
            agent=AgentName.RISK,
            status=AgentStatus.FAILED,
            data_origin=MOCK_ORIGIN,
            payload=None,
            errors=[AgentError(code="MOCK_RISK_FAILURE", message="Simulated Risk Agent failure for testing.")],
        )
    score, category = _RISK_BY_SCENARIO.get(scenario, (42.0, RiskCategory.MEDIUM))
    payload = RiskPayload(
        score=score,
        category=category,
        reasons=[
            RiskReason(
                rule_id="MOCK-RISK-001",
                description="Synthetic rule outcome used to exercise the risk display.",
                evidence_refs=passage_ids[:1],
            )
        ],
        confidence=None,
        calibrated=False,
    )
    return AgentResult[RiskPayload](
        agent=AgentName.RISK,
        status=AgentStatus.SUCCEEDED,
        data_origin=MOCK_ORIGIN,
        payload=payload,
        limitations=[_RISK_LIMITATION],
    )


def _compliance_result(scenario: MockScenario) -> AgentResult[CompliancePayload]:
    if scenario is MockScenario.HIGH_RISK:
        payload = CompliancePayload(
            outcome=ComplianceOutcome.NON_COMPLIANT,
            violations=[
                ComplianceViolation(
                    rule_id="MOCK-COMP-002",
                    severity=Severity.HIGH,
                    rationale="MOCK: synthetic violation used to test the high-severity display.",
                    remediation="MOCK: request corrected information from the applicant.",
                )
            ],
        )
    elif scenario is MockScenario.MISSING_DOCUMENTS:
        payload = CompliancePayload(
            outcome=ComplianceOutcome.INCOMPLETE,
            missing_documents=["MOCK: signed applicant declaration"],
            missing_fields=["MOCK: annual_revenue"],
        )
    else:
        payload = CompliancePayload(outcome=ComplianceOutcome.COMPLIANT)
    return AgentResult[CompliancePayload](
        agent=AgentName.COMPLIANCE,
        status=AgentStatus.SUCCEEDED,
        data_origin=MOCK_ORIGIN,
        payload=payload,
    )