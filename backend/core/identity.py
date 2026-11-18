"""Reviewer identity types shared by the authentication modules."""

from enum import Enum

from pydantic import BaseModel

REVIEWER_ID_PATTERN = r"^[A-Za-z0-9._@-]{1,64}$"


class ReviewerRole(str, Enum):
    UNDERWRITER = "underwriter"
    VIEWER = "viewer"


class Reviewer(BaseModel):
    reviewer_id: str
    role: ReviewerRole