"""Fixtures. Tests run in mock mode and need no external service."""

import pytest
from fastapi.testclient import TestClient

from tests.helpers import make_client


@pytest.fixture
def client_and_container():
    return make_client()


@pytest.fixture
def client(client_and_container) -> TestClient:
    return client_and_container[0]