"""Registers approved knowledge files (policies and historical cases) in document storage.

Person 2's ingestion reads these objects and indexes them for retrieval. This service only
stores the approved file and its approval record. It does not index anything.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from backend.core.errors import StorageError
from backend.core.logging_utils import get_logger
from backend.schemas.knowledge import KnowledgeDocumentType, KnowledgeFileRecord
from backend.services.upload_validation import ValidatedFile
from backend.storage.interfaces import AssessmentRepository, DocumentStore

logger = get_logger("knowledge")


class KnowledgeService:
    def __init__(self, *, documents: DocumentStore, repository: AssessmentRepository) -> None:
        self._documents = documents
        self._repository = repository

    def store(
        self,
        file: ValidatedFile,
        *,
        document_type: KnowledgeDocumentType,
        approval_reference: str,
        approved_by: str,
        uploaded_by: str,
    ) -> KnowledgeFileRecord:
        file_id = f"kb-{uuid.uuid4().hex[:12]}"
        key = f"knowledge/{document_type.value}/{file_id}/{file.original_filename}"
        digest = hashlib.sha256(file.data).hexdigest()
        self._documents.put_document(
            key,
            file.data,
            file.content_type,
            {"file_id": file_id, "document_type": document_type.value, "sha256": digest},
        )
        record = KnowledgeFileRecord(
            file_id=file_id,
            original_filename=file.original_filename,
            content_type=file.content_type,
            size_bytes=len(file.data),
            sha256=digest,
            storage_ref=key,
            document_type=document_type,
            approval_reference=approval_reference,
            approved_by=approved_by,
            uploaded_by=uploaded_by,
            uploaded_at=datetime.now(timezone.utc),
        )
        try:
            self._repository.save_knowledge(record)
        except StorageError:
            try:
                self._documents.delete_document(key)
            except Exception as exc:
                logger.warning("knowledge_cleanup_failed error=%s", type(exc).__name__)
            raise
        logger.info("knowledge_file_stored file_id=%s document_type=%s", file_id, document_type.value)
        return record

    def list_files(self) -> list[KnowledgeFileRecord]:
        return self._repository.list_knowledge()