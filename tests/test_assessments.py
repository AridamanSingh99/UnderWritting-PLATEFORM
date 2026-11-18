from tests.helpers import APPROVE_BODY, REVIEWER_HEADERS, VIEWER_HEADERS, create_assessment, upload


def test_get_assessment_returns_status_documents_and_agent_statuses(client):
    assessment_id = create_assessment(client)
    response = client.get(f"/assessments/{assessment_id}", headers=REVIEWER_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "review_ready"
    assert body["report_available"] is True
    assert body["agent_statuses"]["synthesis"] == "succeeded"
    assert len(body["documents"]) == 1


def test_missing_assessment_returns_404(client):
    response = client.get("/assessments/asm-doesnotexist", headers=REVIEWER_HEADERS)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_malformed_assessment_id_returns_404(client):
    response = client.get("/assessments/..%2Fsecrets", headers=REVIEWER_HEADERS)
    assert response.status_code == 404


def test_history_lists_created_assessments(client):
    first = create_assessment(client)
    second = create_assessment(client)
    body = client.get("/assessments?limit=10", headers=REVIEWER_HEADERS).json()
    ids = [item["assessment_id"] for item in body["items"]]
    assert {first, second} <= set(ids)
    assert body["count"] == len(body["items"])


def test_history_limit_is_validated(client):
    response = client.get("/assessments?limit=0", headers=REVIEWER_HEADERS)
    assert response.status_code == 422


def test_report_contains_citations_linked_to_uploaded_documents(client):
    assessment_id = create_assessment(client)
    detail = client.get(f"/assessments/{assessment_id}", headers=REVIEWER_HEADERS).json()
    report = client.get(f"/assessments/{assessment_id}/report", headers=REVIEWER_HEADERS)
    assert report.status_code == 200
    body = report.json()
    assert body["data_origin"] == "mock"
    assert body["status"] == "complete"
    assert "not a binding underwriting decision" in body["disclaimer"]
    uploaded_ids = {doc["document_id"] for doc in detail["documents"]}
    assert body["evidence"], "expected at least one evidence passage"
    for passage in body["evidence"]:
        assert passage["citation"]["source_document_id"] in uploaded_ids
    passage_ids = {passage["passage_id"] for passage in body["evidence"]}
    for finding in body["findings"]:
        assert set(finding["evidence_refs"]) <= passage_ids


def test_approve_decision_is_recorded_with_reviewer(client):
    assessment_id = create_assessment(client)
    response = client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "decided"
    assert body["decision"]["decision"] == "approve"
    assert body["decision"]["reviewer_id"] == "uw-001"
    assert body["decision"]["decided_at"]


def test_modify_decision_records_replacement_text(client):
    assessment_id = create_assessment(client)
    body = {
        "decision": "modify",
        "rationale": "Adjusted for the synthetic supporting note.",
        "modified_recommendation": "Refer for additional information before proceeding.",
    }
    response = client.post(f"/assessments/{assessment_id}/decision", json=body, headers=REVIEWER_HEADERS)
    assert response.status_code == 200
    assert response.json()["decision"]["modified_recommendation"].startswith("Refer")


def test_modify_without_replacement_text_is_rejected(client):
    assessment_id = create_assessment(client)
    body = {"decision": "modify", "rationale": "Needs changing but no text supplied."}
    response = client.post(f"/assessments/{assessment_id}/decision", json=body, headers=REVIEWER_HEADERS)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_replacement_text_on_approve_is_rejected(client):
    assessment_id = create_assessment(client)
    body = {"decision": "approve", "rationale": "Fine.", "modified_recommendation": "Something else entirely."}
    response = client.post(f"/assessments/{assessment_id}/decision", json=body, headers=REVIEWER_HEADERS)
    assert response.status_code == 422


def test_reject_requires_a_rationale(client):
    assessment_id = create_assessment(client)
    response = client.post(
        f"/assessments/{assessment_id}/decision",
        json={"decision": "reject", "rationale": "no"},
        headers=REVIEWER_HEADERS,
    )
    assert response.status_code == 422


def test_invalid_decision_value_is_rejected(client):
    assessment_id = create_assessment(client)
    response = client.post(
        f"/assessments/{assessment_id}/decision",
        json={"decision": "auto-approve", "rationale": "Automatic approval."},
        headers=REVIEWER_HEADERS,
    )
    assert response.status_code == 422


def test_viewer_cannot_record_a_decision(client):
    assessment_id = create_assessment(client)
    response = client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=VIEWER_HEADERS)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_second_decision_is_a_conflict(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    response = client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ALREADY_DECIDED"


def test_decision_on_unknown_assessment_returns_404(client):
    response = client.post("/assessments/asm-missing/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    assert response.status_code == 404


def test_report_for_unknown_assessment_returns_404(client):
    response = client.get("/assessments/asm-missing/report", headers=REVIEWER_HEADERS)
    assert response.status_code == 404


def test_reads_require_reviewer_identity(client):
    assessment_id = create_assessment(client)
    response = client.get(f"/assessments/{assessment_id}", headers={})
    assert response.status_code == 401