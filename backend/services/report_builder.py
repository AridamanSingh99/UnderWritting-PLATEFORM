"""Assembles the final AssessmentReport from validated agent outputs.

Rules enforced by the backend, not by the agents:
  * Citations must reference passages that were actually retrieved. Unmatched references are
    removed and recorded as an unresolved issue. Nothing is presented as cited when it is not.
  * Any agent that did not succeed makes the report partial and is listed as an unresolved issue.
  * Limitations and synthesis-level unresolved issues are carried into the report, never dropped.
"""

from datetime import datetime

from backend.schemas.agent_contracts import AgentStatus, CoordinatorOutput
from backend.schemas.common import DataOrigin
from backend.schemas.report import AssessmentReport, ReportStatus, UnresolvedIssue

DISCLAIMER = (
    "Generated to assist a human underwriter. It is not a binding underwriting decision. "
    "Risk scores and compliance rules have not been validated by qualified underwriting or compliance professionals."
)
_MAX_DESCRIPTION = 900


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_DESCRIPTION else text[: _MAX_DESCRIPTION - 3] + "..."


def build_report(
    output: CoordinatorOutput,
    *,
    data_origin: DataOrigin,
    report_version: int,
    generated_at: datetime,
) -> AssessmentReport:
    """Build the report. Requires a synthesis payload, which the caller checks first."""
    synthesis = output.synthesis.payload
    if synthesis is None:
        raise ValueError("A synthesis payload is required to build a report.")

    evidence = list(output.retrieval.payload.passages) if output.retrieval.payload is not None else []
    known_passages = {passage.passage_id for passage in evidence}
    issues: list[UnresolvedIssue] = []
    degraded = False

    def check_refs(refs: list[str], label: str) -> list[str]:
        nonlocal degraded
        kept = [ref for ref in refs if ref in known_passages]
        dropped = len(refs) - len(kept)
        if dropped:
            degraded = True
            issues.append(
                UnresolvedIssue(
                    source="citation_check",
                    description=_clip(
                        f"{label}: {dropped} citation reference(s) did not match retrieved evidence and were removed."
                    ),
                )
            )
        return kept

    findings = [
        finding.model_copy(update={"evidence_refs": check_refs(finding.evidence_refs, f"Finding '{finding.title}'")})
        for finding in synthesis.findings
    ]

    risk = output.risk.payload
    if risk is not None:
        reasons = [
            reason.model_copy(update={"evidence_refs": check_refs(reason.evidence_refs, f"Risk rule {reason.rule_id}")})
            for reason in risk.reasons
        ]
        risk = risk.model_copy(update={"reasons": reasons})

    compliance = output.compliance.payload
    if compliance is not None:
        violations = [
            violation.model_copy(
                update={"evidence_refs": check_refs(violation.evidence_refs, f"Compliance rule {violation.rule_id}")}
            )
            for violation in compliance.violations
        ]
        compliance = compliance.model_copy(update={"violations": violations})

    results = (output.retrieval, output.risk, output.compliance, output.synthesis)
    limitations: list[str] = []
    for result in results:
        limitations.extend(f"{result.agent.value}: {text}" for text in result.limitations)
        if result.status is not AgentStatus.SUCCEEDED:
            degraded = True
            detail = "; ".join(error.message for error in result.errors) or "no details were provided"
            issues.append(
                UnresolvedIssue(
                    source=result.agent.value,
                    description=_clip(
                        f"{result.agent.value.capitalize()} Agent status '{result.status.value}': {detail}"
                    ),
                )
            )

    for text in synthesis.unresolved_issues:
        if text.strip():
            issues.append(UnresolvedIssue(source="synthesis", description=_clip(text)))

    return AssessmentReport(
        assessment_id=output.assessment_id,
        report_version=report_version,
        generated_at=generated_at,
        data_origin=data_origin,
        status=ReportStatus.PARTIAL if degraded else ReportStatus.COMPLETE,
        disclaimer=DISCLAIMER,
        executive_summary=synthesis.executive_summary,
        findings=findings,
        risk=risk,
        compliance=compliance,
        evidence=evidence,
        unresolved_issues=issues,
        disagreements=list(synthesis.disagreements),
        limitations=limitations,
        recommendation_for_review=synthesis.recommendation_for_review,
        agent_statuses={result.agent.value: result.status for result in results},
    )