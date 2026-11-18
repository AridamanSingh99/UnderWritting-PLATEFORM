"""Approved knowledge file registry: underwriters register files, everyone can list them."""

import asyncio

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from backend.core.identity import Reviewer
from backend.dependencies.auth import get_reviewer, require_underwriter
from backend.dependencies.container import get_container
from backend.schemas.common import DocumentRole
from backend.schemas.knowledge import KnowledgeDocumentType, KnowledgeFileView, KnowledgeListResponse
from backend.services.upload_validation import read_limited, validate_upload

router = APIRouter(prefix="/knowledge", tags=["knowledge"])

APPROVAL_REFERENCE_PATTERN = r"^[A-Za-z0-9._/-]{3,100}$"
APPROVER_PATTERN = r"^[A-Za-z0-9._@-]{1,64}$"


@router.post("/files", status_code=201, response_model=KnowledgeFileView, summary="Register an approved policy or historical-case file")
async def upload_knowledge_file(
    request: Request,
    file: UploadFile = File(...),
    document_type: KnowledgeDocumentType = Form(...),
    approval_reference: str = Form(..., min_length=3, max_length=100, pattern=APPROVAL_REFERENCE_PATTERN),
    approved_by: str = Form(..., min_length=1, max_length=64, pattern=APPROVER_PATTERN),
    reviewer: Reviewer = Depends(require_underwriter),
) -> KnowledgeFileView:
    container = get_container(request)
    data = await read_limited(file, container.settings.max_upload_bytes)
    validated = validate_upload(role=DocumentRole.SUPPORTING, raw_filename=file.filename, data=data)
    record = await asyncio.to_thread(
        container.knowledge.store,
        validated,
        document_type=document_type,
        approval_reference=approval_reference,
        approved_by=approved_by,
        uploaded_by=reviewer.reviewer_id,
    )
    return KnowledgeFileView.from_record(record)


@router.get("/files", response_model=KnowledgeListResponse, summary="List approved knowledge files")
def list_knowledge_files(request: Request, reviewer: Reviewer = Depends(get_reviewer)) -> KnowledgeListResponse:
    items = [KnowledgeFileView.from_record(record) for record in get_container(request).knowledge.list_files()]
    return KnowledgeListResponse(items=items, count=len(items))  