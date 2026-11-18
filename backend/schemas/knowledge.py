"""Approved knowledge files (policies and historical cases) held in S3 for Person 2's retrieval.

Every file carries an approval reference and approver, so the source of each knowledge item is
traceable to a governance decision.
"""

from datetime import datetime
from enum import Enum

from pydantic import Field

from backend.schemas.common import StrictModel


class KnowledgeDocumentType(str, Enum):
    POLICY = "policy"
    HISTORICAL_CASE = "historical_case"


class KnowledgeFileRecord(StrictModel):
    file_id: str = Field(min_length=1, max_length=64)
    original_filename: str = Field(min_length=1, max_length=128)
    content_type: str = Field(min_length=1, max_length=100)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    storage_ref: str = Field(min_length=1, max_length=1024)
    document_type: KnowledgeDocumentType
    approval_reference: str = Field(min_length=3, max_length=100)
    approved_by: str = Field(min_length=1, max_length=64)
    uploaded_by: str = Field(min_length=1, max_length=64)
    uploaded_at: datetime


class KnowledgeFileView(StrictModel):
    file_id: str
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    document_type: KnowledgeDocumentType
    approval_reference: str
    approved_by: str
    uploaded_by: str
    uploaded_at: datetime

    @classmethod
    def from_record(cls, record: KnowledgeFileRecord) -> "KnowledgeFileView":
        return cls(**record.model_dump(exclude={"storage_ref"}))


class KnowledgeListResponse(StrictModel):
    items: list[KnowledgeFileView]
    count: int
    