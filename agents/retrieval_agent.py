"""Retrieval Agent placeholder. OWNER: Person 2 implements the logic.

Output contract: AgentResult[RetrievalPayload]. Every passage must carry a citation.
"""

from typing import Any

from backend.schemas.agent_contracts import WorkflowContext


def run_retrieval(context: WorkflowContext) -> dict[str, Any]:
    """Retrieve evidence passages for the application. Owned by Person 2."""
    raise NotImplementedError("The Retrieval Agent is not yet implemented (owned by Person 2).")