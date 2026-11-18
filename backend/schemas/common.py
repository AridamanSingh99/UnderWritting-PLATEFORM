"""Shared enums, the strict base model, and small response types."""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict

DataOrigin = Literal["mock", "live"]


class StrictModel(BaseModel):
    """Base for every contract. Unknown fields are rejected so integration drift surfaces early."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DocumentRole(str, Enum):
    APPLICATION = "application"
    SUPPORTING = "supporting"


class AssessmentStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    REVIEW_READY = "review_ready"
    PARTIAL_REVIEW_READY = "partial_review_ready"
    FAILED = "failed"
    DECIDED = "decided"


class HealthResponse(StrictModel):
    status: Literal["ok"]
    version: str
    data_origin: DataOrigin
    storage_backend: str
    agent_backend: str
    external_services_enabled: bool