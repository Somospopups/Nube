import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="nube-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["ALLOWED_ORIGINS"] = "*"


import pytest

from helpers import register


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def register(client, email, name, password="password123"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": name},
    )


def _unique_email(prefix, request):
    safe = "".join(ch if ch.isalnum() else "-" for ch in request.node.name)[:40]
    return f"{prefix}-{safe}@example.com"


@pytest.fixture()
def alice(client, request):
    response = register(client, _unique_email("alice", request), "Alina Prueba")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture()
def bob(client, request):
    response = register(client, _unique_email("bob", request), "Bruno Prueba")
    assert response.status_code == 200, response.text
    return response.json()
