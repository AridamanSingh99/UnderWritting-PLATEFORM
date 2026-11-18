"""Document extraction, chunking, and embeddings. OWNER: Person 2.

The backend stores the original file. Person 2 reads it through DocumentStore.get_document(storage_ref).
"""

from typing import Any


def ingest_document(storage_ref: str, document_id: str) -> list[dict[str, Any]]:
    """Return text chunks with page and section metadata. Owned by Person 2."""
    raise NotImplementedError("Document ingestion is not yet implemented (owned by Person 2).")