"""Coordinator Agent integration point.

OWNER: Person 1 (Agentic AI and Orchestration).

Contract with the backend:
    run_workflow(context: WorkflowContext) -> dict
        Must return a dict that validates as CoordinatorOutput (backend/schemas/agent_contracts.py).

Until this is implemented, AGENT_BACKEND=coordinator makes assessments fail with AGENT_UNAVAILABLE.
"""

from typing import Any

from backend.schemas.agent_contracts import WorkflowContext


def run_workflow(context: WorkflowContext) -> dict[str, Any]:
    """Run the agent workflow for one assessment. Owned by Person 1."""
    raise NotImplementedError("The Coordinator Agent is not yet implemented (owned by Person 1).")