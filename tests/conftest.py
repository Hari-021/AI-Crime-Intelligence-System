"""Test fixtures: an isolated SQLite database and upload folder per test session."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = Path(tempfile.mkdtemp(prefix="cis-tests-"))
os.environ["CIS_DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["CIS_UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["CIS_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ.pop("CIS_GEMINI_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client, email: str, password: str) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin_headers(client):
    return login(client, "admin@cis.demo", "Admin@12345")


@pytest.fixture(scope="session")
def officer_headers(client):
    return login(client, "officer@cis.demo", "Officer@12345")


@pytest.fixture(scope="session")
def citizen_headers(client):
    return login(client, "citizen@cis.demo", "Citizen@12345")
