
"""Compliance Agent backed by Person 2's underwriting engine."""

from typing import Any

from backend.schemas.agent_contracts import (
    AgentName,
    AgentResult,
    AgentStatus,
    ComplianceOutcome,
    CompliancePayload,
    ComplianceViolation,
    Severity,
    WorkflowContext,
)
from agents.risk_agent import _build_applicant
from agents.person2_adapter import run_underwriting_assessment


def run_compliance(context: WorkflowContext) -> dict[str, Any]:
    """Run Person 2's compliance checker and map its output."""

    try:
        applicant = _build_applicant(context.application_fields)
        assessment = run_underwriting_assessment(applicant)
        result = assessment["compliance_check"]

        missing_fields = [
            issue["field"]
            for issue in result.get("issues", [])
            if issue.get("rule_id") == "COMP-001" and issue.get("field")
        ]

        violations = []

        for issue in result.get("issues", []):
            chunk_ids = [
                item["chunk_id"]
                for item in issue.get("evidence_references", [])
                if item.get("chunk_id") is not None
            ]

            policy_reference = issue.get("policy_reference", {})
            if policy_reference.get("chunk_id") is not None:
                chunk_ids.append(policy_reference["chunk_id"])

            violations.append(
                ComplianceViolation(
                    rule_id=str(issue["rule_id"]),
                    severity=Severity.MEDIUM,
                    rationale=str(issue.get("message", "Compliance review required.")),
                    remediation=str(issue.get("remediation", "Review supporting documents.")),
                    evidence_refs=list(dict.fromkeys(
                        f"policy-chunk-{chunk_id}" for chunk_id in chunk_ids
                    )),
                )
            )

        checks = result.get("checks", [])
        requires_follow_up = any(
            check.get("status") in {
                "NOT_ASSESSED",
                "EXCEPTION_REQUIRES_VERIFICATION",
                "CONDITION_MET_REQUIRES_VERIFICATION",
            }
            for check in checks
        )

        validation_errors = result.get("validation_errors", [])

        if validation_errors:
            outcome = ComplianceOutcome.UNDETERMINED
        elif missing_fields or violations or requires_follow_up:
            outcome = ComplianceOutcome.INCOMPLETE
        else:
            outcome = ComplianceOutcome.COMPLIANT

        payload = CompliancePayload(
            outcome=outcome,
            missing_documents=[],
            missing_fields=list(dict.fromkeys(missing_fields)),
            violations=violations,
        )

        limitations = []

        if requires_follow_up:
            limitations.append(
                "Some policy conditions require claim-level information or human verification."
            )

        limitations.extend(validation_errors)

        status = (
            AgentStatus.PARTIAL
            if outcome in {
                ComplianceOutcome.INCOMPLETE,
                ComplianceOutcome.UNDETERMINED,
            }
            else AgentStatus.SUCCEEDED
        )

        return AgentResult(
            agent=AgentName.COMPLIANCE,
            status=status,
            data_origin=context.data_origin,
            payload=payload,
            errors=[],
            limitations=limitations,
        ).model_dump(mode="json")

    except Exception as exc:
        return AgentResult(
            agent=AgentName.COMPLIANCE,
            status=AgentStatus.FAILED,
            data_origin=context.data_origin,
            payload=None,
            errors=[{
                "code": "COMPLIANCE_CHECK_FAILED",
                "message": str(exc)[:500],
            }],
            limitations=[],
        ).model_dump(mode="json")
