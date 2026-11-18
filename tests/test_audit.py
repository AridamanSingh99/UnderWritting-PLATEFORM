from tests.helpers import APPROVE_BODY, REVIEWER_HEADERS, create_assessment


def test_audit_trail_records_full_lifecycle_in_order(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    response = client.get(f"/assessments/{assessment_id}/audit", headers=REVIEWER_HEADERS)
    assert response.status_code == 200
    events = response.json()["events"]
    assert [event["event_type"] for event in events] == [
        "documents_stored",
        "assessment_created",
        "processing_started",
        "report_stored",
        "processing_completed",
        "decision_recorded",
    ]


def test_audit_events_attribute_actions_to_actors(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    events = client.get(f"/assessments/{assessment_id}/audit", headers=REVIEWER_HEADERS).json()["events"]
    actors = {event["event_type"]: event["actor"] for event in events}
    assert actors["documents_stored"] == "uw-001"
    assert actors["processing_started"] == "system"
    assert actors["decision_recorded"] == "uw-001"


def test_decision_audit_details_exclude_free_text(client):
    assessment_id = create_assessment(client)
    body = {"decision": "approve", "rationale": "Confidential reasoning that must not be logged here."}
    client.post(f"/assessments/{assessment_id}/decision", json=body, headers=REVIEWER_HEADERS)
    events = client.get(f"/assessments/{assessment_id}/audit", headers=REVIEWER_HEADERS).json()["events"]
    decision_event = next(e for e in events if e["event_type"] == "decision_recorded")
    assert set(decision_event["details"]) == {"decision", "report_version", "acknowledged_limitations"}
    assert "Confidential" not in str(decision_event)


def test_audit_for_unknown_assessment_returns_404(client):
    response = client.get("/assessments/asm-missing/audit", headers=REVIEWER_HEADERS)
    assert response.status_code == 404