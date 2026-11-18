"""Retrieval over approved knowledge (self-hosted index). OWNER: Person 2.

Returns passages with source and document identifiers and page or section references.
"""

from typing import Any


def retrieve_passages(query: str, assessment_id: str) -> list[dict[str, Any]]:
    """Return retrieved passages with citations. Owned by Person 2."""
    raise NotImplementedError("Retrieval is not yet implemented (owned by Person 2).")