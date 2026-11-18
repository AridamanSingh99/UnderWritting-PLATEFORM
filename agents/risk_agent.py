"""Risk Agent placeholder. OWNER: Person 2 (rules in rules/risk_rules.py).

Output contract: AgentResult[RiskPayload].
"""

from typing import Any

from backend.schemas.agent_contracts import WorkflowContext


def run_risk(context: WorkflowContext) -> dict[str, Any]:
    """Compute the risk score, category, and reasons. Owned by Person 2."""
    raise NotImplementedError("The Risk Agent is not yet implemented (owned by Person 2).")