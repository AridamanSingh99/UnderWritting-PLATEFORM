
"""Risk Agent backed by Person 2's underwriting engine."""

from typing import Any

from backend.schemas.agent_contracts import (
    AgentName,
    AgentResult,
    AgentStatus,
    RiskCategory,
    RiskPayload,
    RiskReason,
    WorkflowContext,
)
from agents.person2_adapter import run_underwriting_assessment


def _build_applicant(fields: dict[str, str]) -> dict[str, Any]:
    """Convert workflow string fields into Person 2's expected types."""

    applicant = dict(fields)

    for field in ("continuous_coverage_months",):
        if field in applicant:
            try:
                applicant[field] = float(applicant[field])
            except (ValueError, TypeError):
                pass

    if "hospitalization_days" in applicant:
        try:
            applicant["hospitalization_days"] = int(
                applicant["hospitalization_days"]
            )
        except (ValueError, TypeError):
            pass

    for field in ("is_accident", "recovery_benefit_opted"):
        if field in applicant:
            value = str(applicant[field]).strip().lower()

            if value in ("true", "yes", "1"):
                applicant[field] = True
            elif value in ("false", "no", "0"):
                applicant[field] = False

    return applicant


def run_risk(context: WorkflowContext) -> dict[str, Any]:
    """Calculate risk and return Person 3's RiskPayload contract."""

    try:
        applicant = _build_applicant(context.application_fields)

        assessment = run_underwriting_assessment(applicant)
        result = assessment["risk_analysis"]

        raw_score = result.get("risk_score")
        validation_errors = result.get("validation_errors", [])

        # Missing or invalid input must not appear as zero risk.
        if validation_errors:
            category = RiskCategory.UNDETERMINED
            score = None
        else:
            category_map = {
                "LOW": RiskCategory.LOW,
                "MODERATE": RiskCategory.MEDIUM,
                "HIGH": RiskCategory.HIGH,
            }
            category = category_map.get(
                result.get("risk_category"),
                RiskCategory.UNDETERMINED,
            )
            score = raw_score if category != RiskCategory.UNDETERMINED else None

        reasons = []

        for finding in result.get("findings", []):
            evidence_refs = [
                f"policy-chunk-{item['chunk_id']}"
                for item in finding.get("evidence_references", [])
                if item.get("chunk_id") is not None
            ]

            reasons.append(
                RiskReason(
                    rule_id=str(finding["rule_id"]),
                    description=str(finding["detail"]),
                    evidence_refs=list(dict.fromkeys(evidence_refs)),
                )
            )

        payload = RiskPayload(
            score=score,
            category=category,
            reasons=reasons,
            confidence=None,
            calibrated=False,
        )

        status = (
            AgentStatus.PARTIAL
            if category == RiskCategory.UNDETERMINED
            else AgentStatus.SUCCEEDED
        )

        limitations = list(result.get("evidence_summary", []))

        if validation_errors:
            limitations.extend(validation_errors)

        return AgentResult(
            agent=AgentName.RISK,
            status=status,
            data_origin=context.data_origin,
            payload=payload,
            errors=[],
            limitations=limitations,
        ).model_dump(mode="json")

    except Exception as exc:
        return AgentResult(
            agent=AgentName.RISK,
            status=AgentStatus.FAILED,
            data_origin=context.data_origin,
            payload=None,
            errors=[{
                "code": "RISK_ANALYSIS_FAILED",
                "message": str(exc)[:500],
            }],
            limitations=[],
        ).model_dump(mode="json")
