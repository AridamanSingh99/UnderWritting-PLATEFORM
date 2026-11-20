"""Application upload endpoint: validates files, stores them, creates an assessment, and starts the first run."""



import asyncio



from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile



from backend.core.errors import ValidationFailed

from backend.core.identity import Reviewer

from backend.dependencies import container

from backend.dependencies.auth import get_reviewer

from backend.dependencies.container import get_container

from backend.schemas.assessment import DocumentView, UploadResponse

from backend.schemas.common import DocumentRole

from backend.services.upload_validation import read_limited, validate_upload



router = APIRouter(prefix="/applications", tags=["applications"])





@router.post(

    "/upload",

    status_code=202,

    response_model=UploadResponse,

    summary="Upload an application and optional supporting documents",

)

async def upload_application(

    request: Request,

    background: BackgroundTasks,

    application: UploadFile = File(..., description="The application document (.pdf, .txt, or .json)."),

    supporting: list[UploadFile] | None = File(default=None, description="Optional supporting documents."),

    policy_start_date: str | None = Form(default=None),

    treatment_date: str | None = Form(default=None),

    continuous_coverage_months: str | None = Form(default=None),

    is_accident: str | None = Form(default=None),

    hospitalization_days: str | None = Form(default=None),

    recovery_benefit_opted: str | None = Form(default=None),

    reviewer: Reviewer = Depends(get_reviewer),

) -> UploadResponse:

    container = get_container(request)

    settings = container.settings

    supporting_files = supporting or []

    if len(supporting_files) > settings.max_supporting_documents:

        raise ValidationFailed(

            f"At most {settings.max_supporting_documents} supporting documents may be uploaded per assessment.",

            code="TOO_MANY_DOCUMENTS",

        )



    pairs = [(DocumentRole.APPLICATION, application)] + [(DocumentRole.SUPPORTING, item) for item in supporting_files]

    validated = []

    for role, upload in pairs:

        data = await read_limited(upload, settings.max_upload_bytes)

        validated.append(validate_upload(role=role, raw_filename=upload.filename, data=data))



    application_fields = {

    key: value

    for key, value in {

        "policy_start_date": policy_start_date,

        "treatment_date": treatment_date,

        "continuous_coverage_months": continuous_coverage_months,

        "is_accident": is_accident,

        "hospitalization_days": hospitalization_days,

        "recovery_benefit_opted": recovery_benefit_opted,

    }.items()

    if value is not None and value.strip() != ""

    }



    record = await asyncio.to_thread(

    container.assessments.submit,

    validated,

    reviewer.reviewer_id,

    application_fields,

    )



    background.add_task(container.assessments.process, record.assessment_id)

    return UploadResponse(

        assessment_id=record.assessment_id,

        status=record.status,

        data_origin=record.data_origin,

        documents=[DocumentView.from_ref(doc) for doc in record.documents],

        message="Assessment created. Processing has started; poll GET /assessments/{assessment_id} for status.",

    )