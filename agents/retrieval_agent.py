
"""Retrieval Agent backed by Person 2's semantic policy retriever."""

from typing import Any

from backend.schemas.agent_contracts import (
    AgentName,
    AgentResult,
    AgentStatus,
    EvidencePassage,
    RetrievalPayload,
    SourceCitation,
    WorkflowContext,
)
from agents.person2_adapter import retrieve_policy_evidence


def run_retrieval(context: WorkflowContext) -> dict[str, Any]:
    """Retrieve policy evidence and return Person 3's contract."""

    try:
        results = retrieve_policy_evidence(
            "Mosquito Disease Protection Policy coverage, "
            "waiting period, continuous coverage, accident exception, "
            "hospitalization and recovery benefit",
            top_k=5,
        )

        passages = []
        seen_chunks = set()

        for item in results:
            chunk_id = int(item["chunk_id"])

            if chunk_id in seen_chunks:
                continue

            seen_chunks.add(chunk_id)

            passages.append(
                EvidencePassage(
                    passage_id=f"policy-chunk-{chunk_id}",
                    text=str(item["text"])[:2000],
                    citation=SourceCitation(
                        source_document_id=str(item["document_id"]),
                        page=int(item["page_number"]),
                        section=f"Policy chunk {chunk_id}",
                    ),
                    relevance_score=float(item["relevance_score"]),
                )
            )

        payload = RetrievalPayload(passages=passages)

        return AgentResult(
            agent=AgentName.RETRIEVAL,
            status=AgentStatus.SUCCEEDED if passages else AgentStatus.PARTIAL,
            data_origin=context.data_origin,
            payload=payload,
            errors=[],
            limitations=[
                "Retrieval currently uses Person 2's supplied mosquito policy dataset."
            ],
        ).model_dump(mode="json")

    except Exception as exc:
        return AgentResult(
            agent=AgentName.RETRIEVAL,
            status=AgentStatus.FAILED,
            data_origin=context.data_origin,
            payload=None,
            errors=[{
                "code": "RETRIEVAL_FAILED",
                "message": str(exc)[:500],
            }],
            limitations=[],
        ).model_dump(mode="json")
