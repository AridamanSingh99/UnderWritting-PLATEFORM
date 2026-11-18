"""FastAPI application entry point.

Local (mock mode, no external services needed):   uvicorn backend.main:app --reload
"""

import re
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.api import applications, assessments, health, knowledge, session
from backend.core.config import Settings, get_settings
from backend.core.errors import AppError, error_payload
from backend.core.logging_utils import configure_logging, get_logger
from backend.dependencies.container import Container, build_container

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
_HTTP_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
access_log = get_logger("access")


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)
    container = container or build_container(settings)

    app = FastAPI(
        title="Agentic AI Underwriting Analysis Platform: Backend",
        version=settings.app_version,
        description=(
            "Proof-of-concept API for underwriter-assisted analysis. Outputs assist human review and "
            "never finalise underwriting decisions."
        ),
    )
    app.state.container = container
    for router_module in (health, session, applications, assessments, knowledge):
        app.include_router(router_module.router)
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-Id"] = request_id
        access_log.info(
            "request",
            extra={
                "event": "http_request",
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    @app.get("/", include_in_schema=False)
    def frontend_index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=error_payload(exc))

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Submitted values are omitted on purpose: they may contain document content or credentials.
        problems = [
            {"field": ".".join(str(part) for part in error.get("loc", ())), "problem": error.get("msg", "invalid")}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": {"errors": problems},
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "HTTP_ERROR")
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": code, "message": str(exc.detail)}},
            headers=exc.headers,
        )

    return app


app = create_app()