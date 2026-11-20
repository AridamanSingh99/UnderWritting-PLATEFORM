
from backend.core.config import AgentBackend, MockScenario
from backend.core.errors import StorageError
from backend.services.agent_gateway import (
    AgentUnavailableError,
    CoordinatorAdapter,
)
from backend.services.mock_agents import MockAgentGateway
from backend.storage.mock import InMemoryDocumentStore
from tests.helpers import (
    APPROVE_BODY,
    REVIEWER_HEADERS,
    make_client,
    make_settings,
    upload,
)


def _client_for(scenario: MockScenario, timeout: float = 5.0):
    return make_client(
        make_settings(
            mock_agent_scenario=scenario,
            agent_timeout_seconds=timeout,
        )
    )


def test_agent_timeout_is_recorded_as_failure_not_success():
    client, _ = _client_for(MockScenario.TIMEOUT, timeout=0.2)
    assessment_id = upload(client).json()["assessment_id"]

    body = client.get(
        f"/assessments/{assessment_id}",
        headers=REVIEWER_HEADERS,
    ).json()

    assert body["status"] == "failed"
    assert body["failure_code"] == "AGENT_TIMEOUT"
    assert body["report_available"] is False


def test_report_is_unavailable_after_timeout():
    client, _ = _client_for(MockScenario.TIMEOUT, timeout=0.2)
    assessment_id = upload(client).json()["assessment_id"]

    response = client.get(
        f"/assessments/{assessment_id}/report",
        headers=REVIEWER_HEADERS,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "REPORT_UNAVAILABLE"


def test_decision_is_refused_for_failed_assessment():
    client, _ = _client_for(MockScenario.TIMEOUT, timeout=0.2)
    assessment_id = upload(client).json()["assessment_id"]

    response = client.post(
        f"/assessments/{assessment_id}/decision",
        json=APPROVE_BODY,
        headers=REVIEWER_HEADERS,
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NOT_AWAITING_REVIEW"


def test_malformed_agent_output_is_rejected_not_accepted():
    client, _ = _client_for(MockScenario.MALFORMED)
    assessment_id = upload(client).json()["assessment_id"]

    body = client.get(
        f"/assessments/{assessment_id}",
        headers=REVIEWER_HEADERS,
    ).json()

    assert body["status"] == "failed"
    assert body["failure_code"] == "AGENT_OUTPUT_MALFORMED"
    assert body["report_available"] is False


def test_partial_agent_failure_produces_partial_report_with_unresolved_issue():
    client, _ = _client_for(MockScenario.PARTIAL_FAILURE)
    assessment_id = upload(client).json()["assessment_id"]

    body = client.get(
        f"/assessments/{assessment_id}",
        headers=REVIEWER_HEADERS,
    ).json()

    assert body["status"] == "partial_review_ready"
    assert body["agent_statuses"]["risk"] == "failed"

    report = client.get(
        f"/assessments/{assessment_id}/report",
        headers=REVIEWER_HEADERS,
    ).json()

    assert report["status"] == "partial"
    assert report["risk"] is None
    assert any(
        issue["source"] == "risk"
        for issue in report["unresolved_issues"]
    )
    assert report["agent_statuses"]["risk"] == "failed"


def test_partial_report_requires_acknowledgement_before_decision():
    client, _ = _client_for(MockScenario.PARTIAL_FAILURE)
    assessment_id = upload(client).json()["assessment_id"]

    refused = client.post(
        f"/assessments/{assessment_id}/decision",
        json=APPROVE_BODY,
        headers=REVIEWER_HEADERS,
    )

    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "LIMITATIONS_NOT_ACKNOWLEDGED"

    accepted_body = {
        **APPROVE_BODY,
        "acknowledge_limitations": True,
    }

    accepted = client.post(
        f"/assessments/{assessment_id}/decision",
        json=accepted_body,
        headers=REVIEWER_HEADERS,
    )

    assert accepted.status_code == 200
    assert accepted.json()["decision"]["acknowledged_limitations"] is True


def test_missing_documents_are_surfaced_in_compliance_findings():
    client, _ = _client_for(MockScenario.MISSING_DOCUMENTS)
    assessment_id = upload(client).json()["assessment_id"]

    report = client.get(
        f"/assessments/{assessment_id}/report",
        headers=REVIEWER_HEADERS,
    ).json()

    assert report["compliance"]["outcome"] == "incomplete"
    assert report["compliance"]["missing_documents"]
    assert report["compliance"]["missing_fields"]


def test_high_risk_scenario_surfaces_high_score_and_severity():
    client, _ = _client_for(MockScenario.HIGH_RISK)
    assessment_id = upload(client).json()["assessment_id"]

    report = client.get(
        f"/assessments/{assessment_id}/report",
        headers=REVIEWER_HEADERS,
    ).json()

    assert report["risk"]["category"] == "high"
    assert report["risk"]["score"] >= 80
    assert report["compliance"]["violations"][0]["severity"] == "high"


def test_unmatched_citation_is_removed_and_reported_not_presented_as_evidence():
    class BadCitationGateway(MockAgentGateway):
        async def run(self, context):
            raw = await super().run(context)
            raw["synthesis"]["payload"]["findings"][0]["evidence_refs"] = [
                "passage-that-does-not-exist"
            ]
            return raw

    client, _ = make_client(
        make_settings(),
        gateway=BadCitationGateway(),
    )

    assessment_id = upload(client).json()["assessment_id"]

    report = client.get(
        f"/assessments/{assessment_id}/report",
        headers=REVIEWER_HEADERS,
    ).json()

    assert report["status"] == "partial"
    assert report["findings"][0]["evidence_refs"] == []
    assert any(
        issue["source"] == "citation_check"
        for issue in report["unresolved_issues"]
    )


def test_unintegrated_coordinator_reports_agent_unavailable_without_inventing_results(
    monkeypatch,
):
    async def unavailable(self, context):
        raise AgentUnavailableError("Coordinator is unavailable.")

    monkeypatch.setattr(
        CoordinatorAdapter,
        "run",
        unavailable,
    )

    client, _ = make_client(
        make_settings(agent_backend=AgentBackend.COORDINATOR)
    )

    assessment_id = upload(client).json()["assessment_id"]

    body = client.get(
        f"/assessments/{assessment_id}",
        headers=REVIEWER_HEADERS,
    ).json()

    assert body["status"] == "failed"
    assert body["failure_code"] == "AGENT_UNAVAILABLE"
    assert body["report_available"] is False


class FailReportStore(InMemoryDocumentStore):
    def put_document(self, key, data, content_type, metadata):
        if key.startswith("reports/"):
            raise StorageError(
                "Document storage is unavailable. Try again later."
            )

        return super().put_document(
            key,
            data,
            content_type,
            metadata,
        )


def test_storage_failure_while_saving_report_marks_assessment_failed():
    client, _ = make_client(
        make_settings(),
        documents=FailReportStore(),
    )

    assessment_id = upload(client).json()["assessment_id"]

    body = client.get(
        f"/assessments/{assessment_id}",
        headers=REVIEWER_HEADERS,
    ).json()

    assert body["status"] == "failed"
    assert body["failure_code"] == "STORAGE_UNAVAILABLE"
