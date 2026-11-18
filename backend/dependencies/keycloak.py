"""Keycloak access-token verification.

Keycloak issues OpenID Connect tokens. The backend accepts only access tokens (typ=Bearer) from the
configured realm, whose authorised party (azp) is the configured client. The signature is checked
against the realm's published keys (JWKS). The reviewer role comes from the realm role 'underwriter'.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import jwt

from backend.core.errors import UnauthenticatedError
from backend.core.identity import REVIEWER_ID_PATTERN, Reviewer, ReviewerRole

_REVIEWER_ID = re.compile(REVIEWER_ID_PATTERN)
UNDERWRITER_ROLE = "underwriter"


class KeycloakTokenVerifier:
    def __init__(
        self,
        *,
        base_url: str,
        realm: str,
        client_id: str,
        key_resolver: Callable[[str], Any] | None = None,
    ) -> None:
        self.issuer = f"{base_url.rstrip('/')}/realms/{realm}"
        self._client_id = client_id
        if key_resolver is None:
            jwks_client = jwt.PyJWKClient(f"{self.issuer}/protocol/openid-connect/certs", cache_keys=True)

            def key_resolver(token: str) -> Any:
                return jwks_client.get_signing_key_from_jwt(token).key

        self._resolve_key = key_resolver

    def verify(self, token: str) -> Reviewer:
        try:
            key = self._resolve_key(token)
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={"require": ["exp", "iat", "iss", "sub", "typ"], "verify_aud": False},
            )
        except (jwt.PyJWTError, ValueError, KeyError):
            raise UnauthenticatedError("Invalid or expired token.") from None
        if claims.get("typ") != "Bearer" or claims.get("azp") != self._client_id:
            raise UnauthenticatedError("Invalid or expired token.")
        roles = (claims.get("realm_access") or {}).get("roles", [])
        role = ReviewerRole.UNDERWRITER if UNDERWRITER_ROLE in roles else ReviewerRole.VIEWER
        username = str(claims.get("preferred_username", ""))
        reviewer_id = username if _REVIEWER_ID.fullmatch(username) else str(claims["sub"])[:64]
        return Reviewer(reviewer_id=reviewer_id, role=role)