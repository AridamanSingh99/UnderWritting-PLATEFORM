"""End-to-end checks of the real frontend in headless Chromium.

Skipped automatically when Playwright or its Chromium build is not installed:
    python -m pip install -r requirements-dev.txt
    python -m playwright install chromium
"""

import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_APP = ROOT / "sample_data" / "synthetic_application.json"
SAMPLE_NOTE = ROOT / "sample_data" / "synthetic_supporting_note.txt"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def fill_applicant_details(page):
    """Fill the six applicant fields the upload form requires."""
    page.locator("#policy-start-date").fill("2026-01-01")
    page.locator("#treatment-date").fill("2026-11-22")
    page.locator("#coverage-months").fill("5")
    page.locator("#is-accident").select_option("false")
    page.locator("#hospitalization-days").fill("9")
    page.locator("#recovery-benefit").select_option("true")


@pytest.fixture(scope="module")
def server():
    port = _free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.2)
    yield base
    process.terminate()
    process.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            instance = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Chromium is not available: {type(exc).__name__}")
        yield instance
        instance.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context()
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.goto(server)
    page.evaluate("sessionStorage.setItem('uw.reviewerId', 'uw-001'); sessionStorage.setItem('uw.role', 'underwriter')")
    page.reload()
    yield page
    context.close()
    assert page.errors == [], f"JavaScript errors: {page.errors}"


def test_mock_banner_is_visible(page):
    expect(page.locator("#mock-banner")).to_be_visible()


def test_upload_then_review_then_record_decision(page, server):
    page.goto(f"{server}/#/new")
    page.set_input_files("#application", str(SAMPLE_APP))
    fill_applicant_details(page)
    page.set_input_files("#supporting", str(SAMPLE_NOTE))
    page.get_by_role("button", name="Submit for analysis").click()

    expect(page.get_by_role("heading", name="Summary and findings")).to_be_visible(timeout=20000)
    expect(page.get_by_role("heading", name="Risk analysis")).to_be_visible()
    expect(page.get_by_role("heading", name="Evidence and citations")).to_be_visible()
    expect(page.get_by_text("Mock report").first).to_be_visible()

    page.get_by_role("radio", name="Approve").check()
    page.get_by_label("Rationale").fill("Reviewed the synthetic evidence in the browser test.")
    page.get_by_role("button", name="Record decision").click()

    expect(page.get_by_text("Decision recorded in the audit trail.")).to_be_visible(timeout=10000)
    expect(page.get_by_text("Approve recorded")).to_be_visible()


def test_run_again_creates_a_second_report_version(page, server):
    page.goto(f"{server}/#/new")
    page.set_input_files("#application", str(SAMPLE_APP))
    fill_applicant_details(page)
    page.get_by_role("button", name="Submit for analysis").click()
    expect(page.get_by_role("heading", name="Summary and findings")).to_be_visible(timeout=20000)

    page.get_by_role("button", name="Run analysis again").click()
    expect(page.get_by_role("button", name="v2 · complete")).to_be_visible(timeout=20000)
    page.get_by_role("button", name="v1 · complete").click()
    expect(page.get_by_role("button", name="v1 · complete")).to_have_attribute("aria-pressed", "true")


def test_knowledge_page_registers_an_approved_file(page, server):
    page.goto(f"{server}/#/knowledge")
    expect(page.get_by_role("heading", name="Approved knowledge files")).to_be_visible()
    page.set_input_files("#kb-file", str(SAMPLE_NOTE))
    page.get_by_label("Approval reference").fill("GOV-2026-TEST-1")
    page.get_by_label("Approved by").fill("governance.lead")
    page.get_by_role("button", name="Register approved file").click()
    expect(page.get_by_role("cell", name="GOV-2026-TEST-1")).to_be_visible(timeout=10000)


def test_history_page_lists_assessments(page, server):
    page.goto(f"{server}/#/new")
    page.set_input_files("#application", str(SAMPLE_APP))
    fill_applicant_details(page)
    page.get_by_role("button", name="Submit for analysis").click()
    expect(page.get_by_role("heading", name="Summary and findings")).to_be_visible(timeout=20000)

    page.goto(f"{server}/#/assessments")
    expect(page.get_by_role("heading", name="Assessments")).to_be_visible()
    expect(page.get_by_role("columnheader", name="Report versions")).to_be_visible(timeout=10000)