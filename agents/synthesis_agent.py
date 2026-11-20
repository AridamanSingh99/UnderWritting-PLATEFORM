
"""Synthesis Agent: combines retrieval, risk and compliance outputs."""

from typing import Any

from backend.schemas.agent_contracts import (
    AgentName,
    AgentResult,
    AgentStatus,
    Finding,
    SynthesisPayload,
    WorkflowContext,
)


def run_synthesis(
    context: WorkflowContext,
    specialist_outputs: dict[str, Any],
) -> dict[str, Any]:
    """Combine specialist outputs into a unified assessment summary."""

    try:
        retrieval = specialist_outputs.get("retrieval", {})
        risk = specialist_outputs.get("risk", {})
        compliance = specialist_outputs.get("compliance", {})

        retrieval_payload = retrieval.get("payload") or {}
        risk_payload = risk.get("payload") or {}
        compliance_payload = compliance.get("payload") or {}

        findings = []
        unresolved = []
        disagreements = []

        # Retrieval findings
        passages = retrieval_payload.get("passages", [])

        if passages:
            findings.append(
                Finding(
                    title="Policy evidence retrieved",
                    detail=(
                        f"{len(passages)} policy passages were retrieved "
                        "for this assessment."
                    ),
                    evidence_refs=[
                        item["passage_id"]
                        for item in passages
                        if item.get("passage_id")
                    ],
                    source_agents=[AgentName.RETRIEVAL],
                )
            )
        else:
            unresolved.append("No policy evidence passages were retrieved.")

        # Risk findings
        if risk_payload:
            category = risk_payload.get("category", "undetermined")
            score = risk_payload.get("score")

            findings.append(
                Finding(
                    title="Risk assessment",
                    detail=(
                        f"Risk category: {category}. "
                        f"Risk score: {score if score is not None else 'Undetermined'}."
                    ),
                    evidence_refs=[],
                    source_agents=[AgentName.RISK],
                )
            )

            for reason in risk_payload.get("reasons", []):
                findings.append(
                    Finding(
                        title=f"Risk rule {reason['rule_id']}",
                        detail=reason["description"],
                        evidence_refs=reason.get("evidence_refs", []),
                        source_agents=[AgentName.RISK],
                    )
                )
        else:
            unresolved.append("Risk assessment did not return a result.")

        # Compliance findings
        if compliance_payload:
            outcome = compliance_payload.get("outcome", "undetermined")

            findings.append(
                Finding(
                    title="Compliance assessment",
                    detail=f"Compliance outcome: {outcome}.",
                    evidence_refs=[],
                    source_agents=[AgentName.COMPLIANCE],
                )
            )

            for violation in compliance_payload.get("violations", []):
                findings.append(
                    Finding(
                        title=f"Compliance rule {violation['rule_id']}",
                        detail=violation["rationale"],
                        evidence_refs=violation.get("evidence_refs", []),
                        source_agents=[AgentName.COMPLIANCE],
                    )
                )

            for field in compliance_payload.get("missing_fields", []):
                unresolved.append(f"Required applicant field is missing: {field}")

            for document in compliance_payload.get("missing_documents", []):
                unresolved.append(f"Required document is missing: {document}")
        else:
            unresolved.append("Compliance assessment did not return a result.")

        # Collect specialist limitations and failures
        for agent_name, output in specialist_outputs.items():
            for limitation in output.get("limitations", []):
                if limitation not in unresolved:
                    unresolved.append(limitation)

            if output.get("status") != "succeeded":
                unresolved.append(
                    f"{agent_name.capitalize()} agent did not complete fully."
                )

        # Identify inconsistent specialist outcomes
        if (
            risk_payload.get("category") == "low"
            and compliance_payload.get("outcome") == "non_compliant"
        ):
            disagreements.append(
                "Risk is categorized as low while compliance reports non-compliance. "
                "Both results require human review."
            )

        executive_summary = (
            f"Assessment {context.assessment_id}: "
            f"risk is {risk_payload.get('category', 'undetermined')} "
            f"and compliance is {compliance_payload.get('outcome', 'undetermined')}. "
            "The findings are advisory and require human-underwriter review."
        )

        recommendation = (
            "Forward this assessment to a human underwriter. "
            "Verify the retrieved policy evidence, applicant information, "
            "and all unresolved compliance conditions before making a claim decision. "
            "This system does not automatically approve or reject claims."
        )

        payload = SynthesisPayload(
            executive_summary=executive_summary,
            findings=findings,
            disagreements=disagreements,
            unresolved_issues=unresolved,
            recommendation_for_review=recommendation,
        )

        partial = any(
            output.get("status") != "succeeded"
            for output in specialist_outputs.values()
        )

        return AgentResult(
            agent=AgentName.SYNTHESIS,
            status=AgentStatus.PARTIAL if partial else AgentStatus.SUCCEEDED,
            data_origin=context.data_origin,
            payload=payload,
            errors=[],
            limitations=[],
        ).model_dump(mode="json")

    except Exception as exc:
        return AgentResult(
            agent=AgentName.SYNTHESIS,
            status=AgentStatus.FAILED,
            data_origin=context.data_origin,
            payload=None,
            errors=[{
                "code": "SYNTHESIS_FAILED",
                "message": str(exc)[:500],
            }],
            limitations=[],
        ).model_dump(mode="json")
