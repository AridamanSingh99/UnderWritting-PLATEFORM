"""Agent gateway: the single seam between the backend and the agent workflow.

Two implementations exist:
  * MockAgentGateway (services/mock_agents.py), used by default and in all tests.
  * CoordinatorAdapter (this module), which calls Person 1's agents.coordinator.run_workflow.
"""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from backend.schemas.agent_contracts import WorkflowContext


class AgentUnavailableError(Exception):
    """The agent workflow cannot run in the current configuration."""


class AgentGateway(Protocol):
    """Runs the agent workflow for one assessment and returns the raw Coordinator output."""

    async def run(self, context: WorkflowContext) -> dict[str, Any]:
        """Return a dict that must validate as CoordinatorOutput."""


class CoordinatorAdapter:
    """Calls the real Coordinator Agent (Person 1) in a worker thread.

    The coordinator must expose run_workflow(context: WorkflowContext) -> dict. Until it does,
    assessments fail with AGENT_UNAVAILABLE instead of producing invented results.
    """

    async def run(self, context: WorkflowContext) -> dict[str, Any]:
        try:
            from agents.coordinator import run_workflow
        except ImportError as exc:
            raise AgentUnavailableError("The Coordinator module could not be imported.") from exc
        try:
            return await asyncio.to_thread(run_workflow, context)
        except NotImplementedError as exc:
            raise AgentUnavailableError(str(exc)) from exc