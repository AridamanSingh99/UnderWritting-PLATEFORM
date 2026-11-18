'''
Created on 16-Nov-2026

@author: arida
'''
import subprocess
import sys
from pathlib import Path

from tests.helpers import make_client


def test_health_reports_mock_mode_without_external_services(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["data_origin"] == "mock"
    assert body["external_services_enabled"] is False


def test_frontend_index_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Underwriting Review" in response.text


def test_unknown_route_returns_standard_error_envelope(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_mock_mode_does_not_load_external_client_libraries():
    root = Path(__file__).resolve().parent.parent
    code = (
        "import sys\n"
        "from backend.core.config import Settings\n"
        "from backend.dependencies.container import build_container\n"
        "build_container(Settings(_env_file=None))\n"
        "for name in ('boto3', 'botocore', 'minio', 'psycopg'):\n"
        "    assert name not in sys.modules, name\n"
        "print('mock-mode-clean')\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "mock-mode-clean" in result.stdout