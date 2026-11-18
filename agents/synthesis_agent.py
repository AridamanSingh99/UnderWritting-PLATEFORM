"""Synthesis Agent placeholder. OWNER: Person 1.

Combines the three specialist outputs into a SynthesisPayload. Output contract: AgentResult[SynthesisPayload].
"""

from typing import Any

from backend.schemas.agent_contracts import WorkflowContext


def run_synthesis(context: WorkflowContext, specialist_outputs: dict[str, Any]) -> dict[str, Any]:
    """Produce the unified assessment summary. Owned by Person 1."""
    raise NotImplementedError("The Synthesis Agent is not yet implemented (owned by Person 1).")