"""Reviewer identity and authorisation.

* dev_headers (local development only): trusts X-Reviewer-Id and X-Reviewer-Role. Refused when
  APP_ENV=production.
* keycloak: requires 'Authorization: Bearer <access token>' and verifies it with KeycloakTokenVerifier.
"""

from __future__ import annotations

import re

from fastapi import Depends, Header, Request

from backend.core.config import AuthMode
from backend.core.errors import ForbiddenError, NotConfiguredError, UnauthenticatedError
from backend.core.identity import REVIEWER_ID_PATTERN, Reviewer, ReviewerRole
from backend.dependencies.container import get_container

_REVIEWER_ID = re.compile(REVIEWER_ID_PATTERN)


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) < 16:
        raise UnauthenticatedError("Missing bearer token.")
    return authorization[len("Bearer "):].strip()


def get_reviewer(
    request: Request,
    x_reviewer_id: str | None = Header(default=None),
    x_reviewer_role: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> Reviewer:
    container = get_container(request)
    settings = container.settings
    if settings.auth_mode is AuthMode.KEYCLOAK:
        if container.token_verifier is None:
            raise NotConfiguredError("Keycloak verification is not configured.", code="AUTH_NOT_CONFIGURED")
        return container.token_verifier.verify(_bearer_token(authorization))
    if not x_reviewer_id or not _REVIEWER_ID.fullmatch(x_reviewer_id):
        raise UnauthenticatedError("Missing or invalid X-Reviewer-Id header.")
    try:
        role = ReviewerRole(x_reviewer_role or ReviewerRole.VIEWER.value)
    except ValueError as exc:
        raise ForbiddenError("Unknown reviewer role.") from exc
    return Reviewer(reviewer_id=x_reviewer_id, role=role)


def require_underwriter(reviewer: Reviewer = Depends(get_reviewer)) -> Reviewer:
    if reviewer.role is not ReviewerRole.UNDERWRITER:
        raise ForbiddenError("Only underwriters may perform this action.")
    return reviewer