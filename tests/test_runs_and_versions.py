from backend.core.config import MockScenario
from backend.services.mock_agents import MockAgentGateway
from tests.helpers import APPROVE_BODY, REVIEWER_HEADERS, VIEWER_HEADERS, create_assessment, make_client, make_settings


def test_run_endpoint_returns_accepted_and_creates_version_two(client):
    assessment_id = create_assessment(client)
    response = client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    assert response.status_code == 202
    assert response.json()["status"] == "processing"

    detail = client.get(f"/assessments/{assessment_id}", headers=REVIEWER_HEADERS).json()
    assert detail["status"] == "review_ready"
    assert detail["report_version"] == 2
    assert [v["version"] for v in detail["report_versions"]] == [1, 2]


def test_latest_report_is_default_and_older_versions_remain_retrievable(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    latest = client.get(f"/assessments/{assessment_id}/report", headers=REVIEWER_HEADERS).json()
    first = client.get(f"/assessments/{assessment_id}/report?version=1", headers=REVIEWER_HEADERS).json()
    assert latest["report_version"] == 2
    assert first["report_version"] == 1


def test_unknown_report_version_returns_404(client):
    assessment_id = create_assessment(client)
    response = client.get(f"/assessments/{assessment_id}/report?version=9", headers=REVIEWER_HEADERS)
    assert response.status_code == 404


def test_report_version_query_must_be_positive(client):
    assessment_id = create_assessment(client)
    response = client.get(f"/assessments/{assessment_id}/report?version=0", headers=REVIEWER_HEADERS)
    assert response.status_code == 422


def test_viewer_cannot_start_a_run(client):
    assessment_id = create_assessment(client)
    response = client.post(f"/assessments/{assessment_id}/runs", headers=VIEWER_HEADERS)
    assert response.status_code == 403


def test_run_after_decision_is_refused(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    response = client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ALREADY_DECIDED"


def test_run_while_processing_is_refused(client_and_container):
    client, container = client_and_container
    assessment_id = create_assessment(client)
    record = container.repository.get(assessment_id)
    container.repository.save(record.model_copy(update={"status": "processing"}))
    response = client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ALREADY_PROCESSING"


def test_decision_records_the_latest_report_version(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    decided = client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS).json()
    assert decided["decision"]["report_version"] == 2


def test_failed_run_keeps_earlier_report_versions_and_blocks_decisions():
    class FailSecondRun(MockAgentGateway):
        calls = 0

        async def run(self, context):
            FailSecondRun.calls += 1
            if FailSecondRun.calls == 2:
                return {"malformed": True}
            return await super().run(context)

    client, _ = make_client(make_settings(), gateway=FailSecondRun())
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)

    detail = client.get(f"/assessments/{assessment_id}", headers=REVIEWER_HEADERS).json()
    assert detail["status"] == "failed"
    assert detail["failure_code"] == "AGENT_OUTPUT_MALFORMED"
    assert [v["version"] for v in detail["report_versions"]] == [1]

    report = client.get(f"/assessments/{assessment_id}/report", headers=REVIEWER_HEADERS)
    assert report.status_code == 200
    assert report.json()["report_version"] == 1

    decision = client.post(f"/assessments/{assessment_id}/decision", json=APPROVE_BODY, headers=REVIEWER_HEADERS)
    assert decision.status_code == 409


def test_run_request_is_audited_with_the_reviewer(client):
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    events = client.get(f"/assessments/{assessment_id}/audit", headers=REVIEWER_HEADERS).json()["events"]
    run_events = [e for e in events if e["event_type"] == "run_requested"]
    assert len(run_events) == 1
    assert run_events[0]["actor"] == "uw-001"


def test_mock_scenario_partial_report_is_versioned_too():
    client, _ = make_client(make_settings(mock_agent_scenario=MockScenario.PARTIAL_FAILURE))
    assessment_id = create_assessment(client)
    client.post(f"/assessments/{assessment_id}/runs", headers=REVIEWER_HEADERS)
    detail = client.get(f"/assessments/{assessment_id}", headers=REVIEWER_HEADERS).json()
    assert detail["status"] == "partial_review_ready"
    assert [v["report_status"] for v in detail["report_versions"]] == ["partial", "partial"]