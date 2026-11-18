"""Document references. Storage references are internal keys, never public URLs."""

from datetime import datetime

from pydantic import Field

from backend.schemas.common import DocumentRole, StrictModel


class DocumentRef(StrictModel):
    """Internal record of one stored document. The storage_ref is not exposed through the API."""

    document_id: str = Field(min_length=1, max_length=64)
    role: DocumentRole
    original_filename: str = Field(min_length=1, max_length=128)
    content_type: str = Field(min_length=1, max_length=100)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    storage_ref: str = Field(min_length=1, max_length=1024)
    uploaded_at: datetime