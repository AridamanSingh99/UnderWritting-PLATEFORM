'''
Created on 16-Nov-2026

@author: arida
'''
from backend.core.errors import StorageError
from backend.storage.mock import InMemoryDocumentStore
from tests.helpers import (
    JSON_BYTES,
    PDF_BYTES,
    REVIEWER_HEADERS,
    TXT_BYTES,
    VIEWER_HEADERS,
    make_client,
    make_settings,
    upload,
)


def test_valid_pdf_upload_is_accepted_with_assessment_id(client):
    response = upload(client)
    assert response.status_code == 202
    body = response.json()
    assert body["assessment_id"].startswith("asm-")
    assert body["data_origin"] == "mock"
    assert [doc["role"] for doc in body["documents"]] == ["application"]


def test_upload_with_supporting_documents_stores_all_files(client):
    response = upload(
        client,
        supporting=[("note.txt", TXT_BYTES, "text/plain"), ("history.json", JSON_BYTES, "application/json")],
    )
    assert response.status_code == 202
    roles = [doc["role"] for doc in response.json()["documents"]]
    assert roles == ["application", "supporting", "supporting"]


def test_document_views_do_not_expose_storage_references(client):
    body = upload(client).json()
    for document in body["documents"]:
        assert "storage_ref" not in document
        assert "url" not in document
        assert len(document["sha256"]) == 64


def test_upload_is_processed_in_mock_mode(client):
    assessment_id = upload(client).json()["assessment_id"]
    detail = client.get(f"/assessments/{assessment_id}", headers=REVIEWER_HEADERS).json()
    assert detail["status"] == "review_ready"


def test_unsupported_file_type_is_rejected(client):
    response = upload(client, application=("payload.exe", b"MZ\x90\x00", "application/octet-stream"))
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_missing_application_file_returns_422(client):
    response = upload(client, application=None, supporting=[("note.txt", TXT_BYTES, "text/plain")])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_empty_file_is_rejected(client):
    response = upload(client, application=("empty.pdf", b"", "application/pdf"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EMPTY_FILE"


def test_oversized_file_is_rejected_with_413():
    client, _ = make_client(make_settings(max_upload_bytes=100))
    response = upload(client, application=("big.txt", b"x" * 101, "text/plain"))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_file_at_size_limit_is_accepted():
    client, _ = make_client(make_settings(max_upload_bytes=100))
    response = upload(client, application=("ok.txt", b"x" * 100, "text/plain"))
    assert response.status_code == 202


def test_content_must_match_declared_extension(client):
    response = upload(client, application=("fake.pdf", b"plain text, not a pdf", "application/pdf"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_FILE_CONTENT"


def test_invalid_json_content_is_rejected(client):
    response = upload(client, application=("broken.json", b"{not json", "application/json"))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_FILE_CONTENT"


def test_too_many_supporting_documents_are_rejected(client):
    supporting = [(f"n{i}.txt", TXT_BYTES, "text/plain") for i in range(3)]
    response = upload(client, supporting=supporting)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "TOO_MANY_DOCUMENTS"


def test_path_traversal_in_filename_is_neutralised(client):
    response = upload(client, application=("../../secret/../application form.pdf", PDF_BYTES, "application/pdf"))
    assert response.status_code == 202
    assert response.json()["documents"][0]["original_filename"] == "application_form.pdf"


def test_upload_requires_reviewer_identity(client):
    response = upload(client, headers={})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_unknown_reviewer_role_is_forbidden(client):
    response = upload(client, headers={"X-Reviewer-Id": "uw-001", "X-Reviewer-Role": "admin"})
    assert response.status_code == 403


def test_viewers_may_upload(client):
    response = upload(client, headers=VIEWER_HEADERS)
    assert response.status_code == 202


class FailingDocumentStore(InMemoryDocumentStore):
    def put_document(self, key, data, content_type, metadata):
        raise StorageError("Document storage is unavailable. Try again later.")


def test_storage_failure_on_upload_returns_503_and_creates_nothing():
    client, _ = make_client(documents=FailingDocumentStore())
    response = upload(client)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    history = client.get("/assessments", headers=REVIEWER_HEADERS).json()
    assert history["count"] == 0