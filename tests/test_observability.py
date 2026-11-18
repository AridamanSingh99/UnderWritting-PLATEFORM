import json
import logging

from backend.core.logging_utils import METRICS_LOGGER, JsonFormatter
from tests.helpers import REVIEWER_HEADERS, TXT_BYTES, create_assessment, make_client, make_settings


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def test_response_echoes_a_safe_request_id(client):
    response = client.get("/health", headers={"X-Request-Id": "req-abc-123"})
    assert response.headers["X-Request-Id"] == "req-abc-123"


def test_unsafe_request_id_is_replaced_with_a_generated_one(client):
    response = client.get("/health", headers={"X-Request-Id": "bad<script>"})
    generated = response.headers["X-Request-Id"]
    assert generated != "bad<script>"
    assert len(generated) == 32


def test_access_log_records_status_and_request_id(client, caplog):
    caplog.set_level(logging.INFO)
    client.get("/health", headers={"X-Request-Id": "req-log-check"})
    matches = [
        r
        for r in caplog.records
        if getattr(r, "event", "") == "http_request" and getattr(r, "request_id", "") == "req-log-check"
    ]
    assert matches, "expected an access log record for the request"
    assert matches[0].status == 200
    assert matches[0].path == "/health"


def test_application_logs_never_contain_document_or_rationale_text(client, caplog):
    caplog.set_level(logging.DEBUG)
    marker_document = "CONFIDENTIAL-DOC-MARKER-7731"
    marker_rationale = "CONFIDENTIAL-RATIONALE-MARKER-4420"
    response = client.post(
        "/applications/upload",
        files=[("application", ("note.txt", marker_document.encode(), "text/plain"))],
        headers=REVIEWER_HEADERS,
    )
    assessment_id = response.json()["assessment_id"]
    client.post(
        f"/assessments/{assessment_id}/decision",
        json={"decision": "approve", "rationale": marker_rationale},
        headers=REVIEWER_HEADERS,
    )
    assert marker_document not in caplog.text
    assert marker_rationale not in caplog.text


def test_processing_emits_an_embedded_metric_document():
    capture = _Capture()
    metrics = logging.getLogger(METRICS_LOGGER)
    metrics.addHandler(capture)
    try:
        client, _ = make_client(make_settings())
        create_assessment(client)
    finally:
        metrics.removeHandler(capture)

    documents = [json.loads(line) for line in capture.lines]
    processed = [d for d in documents if "AssessmentProcessed" in d]
    assert processed, "expected an AssessmentProcessed EMF record"
    doc = processed[0]
    assert doc["Outcome"] == "review_ready"
    cloudwatch = doc["_aws"]["CloudWatchMetrics"][0]
    assert cloudwatch["Namespace"] == "UnderwritingPlatform"
    assert cloudwatch["Dimensions"] == [["Outcome"]]
    assert any("ProcessingDuration" in d for d in documents)


def test_json_formatter_emits_parseable_structured_lines():
    record = logging.makeLogRecord(
        {
            "name": "underwriting.test",
            "levelname": "INFO",
            "msg": "hello %s",
            "args": ("world",),
            "event": "unit",
            "request_id": "abc",
        }
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "hello world"
    assert payload["event"] == "unit"
    assert payload["request_id"] == "abc"
    assert payload["level"] == "INFO"