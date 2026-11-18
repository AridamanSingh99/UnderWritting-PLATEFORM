"""Compliance Agent placeholder. OWNER: Person 2 (checklists in rules/compliance_rules.py).

Output contract: AgentResult[CompliancePayload].
"""

from typing import Any

from backend.schemas.agent_contracts import WorkflowContext


def run_compliance(context: WorkflowContext) -> dict[str, Any]:
    """Check compliance rules and missing information. Owned by Person 2."""
    raise NotImplementedError("The Compliance Agent is not yet implemented (owned by Person 2).")