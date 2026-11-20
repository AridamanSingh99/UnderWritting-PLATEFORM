
"""Coordinator Agent: orchestrates the complete underwriting workflow."""

from typing import Any

from backend.schemas.agent_contracts import (
    CoordinatorOutput,
    WorkflowContext,
)

from agents.retrieval_agent import run_retrieval
from agents.risk_agent import run_risk
from agents.compliance_agent import run_compliance
from agents.synthesis_agent import run_synthesis


def run_workflow(context: WorkflowContext) -> dict[str, Any]:
    """Run retrieval, risk, compliance and synthesis in sequence."""

    # Step 1: Retrieve relevant policy evidence
    retrieval_result = run_retrieval(context)

    # Step 2: Analyse applicant risk
    risk_result = run_risk(context)

    # Step 3: Check policy compliance
    compliance_result = run_compliance(context)

    # Step 4: Combine all specialist results
    specialist_outputs = {
        "retrieval": retrieval_result,
        "risk": risk_result,
        "compliance": compliance_result,
    }

    synthesis_result = run_synthesis(context, specialist_outputs)

    # Step 5: Validate the final output against the backend contract
    workflow_output = CoordinatorOutput(
        assessment_id=context.assessment_id,
        retrieval=retrieval_result,
        risk=risk_result,
        compliance=compliance_result,
        synthesis=synthesis_result,
    )

    return workflow_output.model_dump(mode="json")
