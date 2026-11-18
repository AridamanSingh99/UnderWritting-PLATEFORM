from backend.core.errors import StorageError
from backend.storage.mock import InMemoryDocumentStore
from tests.helpers import REVIEWER_HEADERS, TXT_BYTES, VIEWER_HEADERS, make_client, make_settings


def register(
    client,
    *,
    headers=REVIEWER_HEADERS,
    file=("policy-2026.txt", TXT_BYTES, "text/plain"),
    document_type="policy",
    approval="GOV-2026-014",
    approved_by="governance.lead",
):
    data = {"document_type": document_type, "approval_reference": approval, "approved_by": approved_by}
    return client.post("/knowledge/files", files={"file": file}, data=data, headers=headers)


def test_underwriter_registers_approved_file_with_approval_record(client):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["file_id"].startswith("kb-")
    assert body["approval_reference"] == "GOV-2026-014"
    assert body["approved_by"] == "governance.lead"
    assert body["uploaded_by"] == "uw-001"
    assert body["document_type"] == "policy"
    assert "storage_ref" not in body


def test_registered_files_are_listed_for_viewers_too(client):
    register(client, document_type="historical_case")
    response = client.get("/knowledge/files", headers=VIEWER_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["items"][0]["document_type"] == "historical_case"


def test_file_is_stored_under_the_knowledge_prefix(client_and_container):
    client, container = client_and_container
    register(client)
    keys = list(container.documents._objects)
    assert any(key.startswith("knowledge/policy/kb-") for key in keys)


def test_viewer_cannot_register_knowledge(client):
    response = register(client, headers=VIEWER_HEADERS)
    assert response.status_code == 403


def test_approval_reference_is_required(client):
    data = {"document_type": "policy", "approved_by": "governance.lead"}
    response = client.post(
        "/knowledge/files",
        files={"file": ("p.txt", TXT_BYTES, "text/plain")},
        data=data,
        headers=REVIEWER_HEADERS,
    )
    assert response.status_code == 422


def test_unknown_document_type_is_rejected(client):
    response = register(client, document_type="marketing_brochure")
    assert response.status_code == 422


def test_approver_must_match_identifier_pattern(client):
    response = register(client, approved_by="Governance Lead <script>")
    assert response.status_code == 422


def test_unsupported_knowledge_file_type_is_rejected(client):
    response = register(client, file=("policy.exe", b"MZ", "application/octet-stream"))
    assert response.status_code == 415


def test_knowledge_content_must_match_extension(client):
    response = register(client, file=("policy.json", b"not json", "application/json"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_FILE_CONTENT"


class FailingStore(InMemoryDocumentStore):
    def put_document(self, key, data, content_type, metadata):
        raise StorageError("Document storage is unavailable. Try again later.")


def test_storage_failure_on_knowledge_upload_returns_503():
    client, _ = make_client(make_settings(), documents=FailingStore())
    response = register(client)
    assert response.status_code == 503
    assert client.get("/knowledge/files", headers=VIEWER_HEADERS).json()["count"] == 0