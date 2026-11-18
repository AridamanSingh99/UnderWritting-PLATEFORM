"""Keycloak access-token verification, using locally generated RSA keys. No Keycloak server is contacted."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError

from backend.core.config import AuthMode, Settings
from backend.dependencies.keycloak import KeycloakTokenVerifier
from tests.helpers import make_client, make_settings

BASE = "http://keycloak.test:8080"
REALM = "underwriting"
CLIENT = "underwriting-web"
ISSUER = f"{BASE}/realms/{REALM}"
SUB = "11111111-2222-3333-4444-555555555555"


def _pem_pair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private_pem, public_pem


@pytest.fixture(scope="module")
def keys():
    return _pem_pair()


@pytest.fixture(scope="module")
def other_keys():
    return _pem_pair()


def make_token(
    private_pem,
    *,
    roles=("underwriter",),
    client_id=CLIENT,
    typ="Bearer",
    issuer=ISSUER,
    expires_in=600,
    username="uw.lead@example.test",
):
    now = int(time.time())
    payload = {
        "sub": SUB,
        "iss": issuer,
        "azp": client_id,
        "typ": typ,
        "preferred_username": username,
        "realm_access": {"roles": list(roles)},
        "iat": now,
        "exp": now + expires_in,
    }
    return jwt.encode(payload, private_pem, algorithm="RS256")


def keycloak_client(public_pem):
    settings = make_settings(
        auth_mode=AuthMode.KEYCLOAK,
        keycloak_url=BASE,
        keycloak_realm=REALM,
        keycloak_client_id=CLIENT,
        keycloak_redirect_uri="http://localhost:8000/",
        keycloak_logout_uri="http://localhost:8000/",
    )
    verifier = KeycloakTokenVerifier(
        base_url=BASE, realm=REALM, client_id=CLIENT, key_resolver=lambda token: public_pem
    )
    return make_client(settings, token_verifier=verifier)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_config_exposes_only_public_keycloak_values(keys):
    client, _ = keycloak_client(keys[1])
    body = client.get("/config").json()
    assert body["auth_mode"] == "keycloak"
    assert set(body["keycloak"]) == {"base_url", "realm", "client_id", "redirect_uri", "logout_uri"}


def test_request_without_bearer_token_is_rejected(keys):
    client, _ = keycloak_client(keys[1])
    response = client.get("/assessments")
    assert response.status_code == 401


def test_valid_underwriter_token_identifies_the_reviewer(keys):
    client, _ = keycloak_client(keys[1])
    response = client.get("/me", headers=bearer(make_token(keys[0])))
    assert response.status_code == 200
    assert response.json() == {"reviewer_id": "uw.lead@example.test", "role": "underwriter"}


def test_members_without_underwriter_role_are_viewers(keys):
    client, _ = keycloak_client(keys[1])
    token = make_token(keys[0], roles=("viewer",))
    assert client.get("/me", headers=bearer(token)).json()["role"] == "viewer"
    response = client.post(
        "/assessments/asm-missing/decision",
        json={"decision": "approve", "rationale": "Attempted by a viewer."},
        headers=bearer(token),
    )
    assert response.status_code == 403


def test_expired_token_is_rejected(keys):
    client, _ = keycloak_client(keys[1])
    response = client.get("/me", headers=bearer(make_token(keys[0], expires_in=-30)))
    assert response.status_code == 401


def test_token_for_another_client_is_rejected(keys):
    client, _ = keycloak_client(keys[1])
    response = client.get("/me", headers=bearer(make_token(keys[0], client_id="someone-else")))
    assert response.status_code == 401


def test_id_token_is_not_accepted_as_an_access_token(keys):
    client, _ = keycloak_client(keys[1])
    response = client.get("/me", headers=bearer(make_token(keys[0], typ="ID")))
    assert response.status_code == 401


def test_token_from_another_realm_is_rejected(keys):
    client, _ = keycloak_client(keys[1])
    token = make_token(keys[0], issuer=f"{BASE}/realms/other-realm")
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_token_signed_with_an_unknown_key_is_rejected(keys, other_keys):
    client, _ = keycloak_client(keys[1])
    forged = make_token(other_keys[0])
    assert client.get("/me", headers=bearer(forged)).status_code == 401


def test_dev_headers_are_ignored_in_keycloak_mode(keys):
    client, _ = keycloak_client(keys[1])
    response = client.get("/me", headers={"X-Reviewer-Id": "uw-001", "X-Reviewer-Role": "underwriter"})
    assert response.status_code == 401


def test_underwriter_can_upload_and_record_a_decision_with_a_token(keys):
    client, _ = keycloak_client(keys[1])
    headers = bearer(make_token(keys[0]))
    upload = client.post(
        "/applications/upload",
        files=[("application", ("app.pdf", b"%PDF-1.4 synthetic", "application/pdf"))],
        headers=headers,
    )
    assert upload.status_code == 202
    decision = client.post(
        f"/assessments/{upload.json()['assessment_id']}/decision",
        json={"decision": "approve", "rationale": "Reviewed against the synthetic evidence."},
        headers=headers,
    )
    assert decision.status_code == 200
    assert decision.json()["decision"]["reviewer_id"] == "uw.lead@example.test"


def test_keycloak_settings_are_required_in_keycloak_mode():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, auth_mode="keycloak", keycloak_url=BASE)


def test_production_refuses_dev_header_authentication():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", auth_mode="dev_headers")


def test_self_hosted_storage_requires_minio_and_database_settings():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, storage_backend="self_hosted", minio_endpoint="localhost:9000")