"""Mandatory real HTTP/CSRF tests. Never substitute direct calls for this gate."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app

BASE = "/api/v1/student"
ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = " existing-http-password "
NEW = "new-http-recovery-password"


@pytest.fixture
def recovery_http(tmp_path):
    sent, clock = [], [datetime(2026, 11, 22, tzinfo=UTC)]
    app = create_app(Settings(database_url="sqlite:///" + (tmp_path / "http.db").as_posix(),
                              content_storage_path=tmp_path / "content"), clock=lambda: clock[0],
                     password_reset_delivery=lambda email, url: sent.append((email, url)))
    with TestClient(app) as client:
        yield client, sent, clock


def test_http_reset_login_session_revocation_and_validation_redaction(recovery_http):
    client, sent, _clock = recovery_http
    account = client.post(BASE + "/auth/register", headers=ORIGIN, json={
        "email": "existing@example.test", "password": PASSWORD, "display_name": "Synthetic"})
    assert account.status_code == 201
    old_cookie = client.cookies.get("assessment_student_session")
    assert client.get(BASE + "/auth/recovery").json() == {"available": True}
    for email in ("existing@example.test", "unknown@example.test"):
        response = client.post(BASE + "/auth/forgot-password", headers=ORIGIN, json={"email": email})
        assert response.status_code == 202
        if email.startswith("existing"):
            generic = response.json()
        else:
            assert response.json() == generic
    assert len(sent) == 1
    token = parse_qs(urlsplit(sent[0][1]).fragment)["token"][0]
    body = {"token": token, "password": NEW, "confirmation": NEW}
    assert client.post(BASE + "/auth/reset-password", headers={"Origin": "https://evil.test"}, json=body).status_code == 403
    invalid = client.post(BASE + "/auth/reset-password", headers=ORIGIN, json={**body, "account_id": account.json()["id"]})
    assert invalid.status_code == 422
    assert token not in invalid.text and NEW not in invalid.text
    assert client.post(BASE + "/auth/reset-password", headers=ORIGIN, json=body).status_code == 200
    assert client.post(BASE + "/auth/reset-password", headers=ORIGIN, json=body).status_code == 400
    client.cookies.set("assessment_student_session", old_cookie)
    assert client.get(BASE + "/me").status_code == 401
    client.cookies.clear()
    for password, status in ((PASSWORD, 401), (NEW, 200)):
        assert client.post(BASE + "/auth/login", headers=ORIGIN,
                           json={"email": "existing@example.test", "password": password}).status_code == status
    assert client.get(BASE + "/me").json()["id"] == account.json()["id"]


@pytest.mark.parametrize("path,body", [
    ("forgot-password", {"email": "missing@example.test"}),
    ("reset-password", {"token": "a" * 43, "password": NEW, "confirmation": NEW}),
])
def test_http_recovery_rate_limits_and_csrf(recovery_http, path, body):
    client, _sent, _clock = recovery_http
    url = BASE + "/auth/" + path
    assert client.post(url, headers={"Origin": "https://evil.test"}, json=body).status_code == 403
    responses = [client.post(url, headers=ORIGIN, json=body) for _ in range(21)]
    assert responses[-1].status_code == 429
    assert responses[-1].headers["Retry-After"] == "60"


def test_http_expired_reset_is_rejected(recovery_http):
    client, sent, clock = recovery_http
    client.post(BASE + "/auth/register", headers=ORIGIN, json={
        "email": "existing@example.test", "password": PASSWORD, "display_name": "Synthetic"})
    client.post(BASE + "/auth/forgot-password", headers=ORIGIN, json={"email": "existing@example.test"})
    token = parse_qs(urlsplit(sent[0][1]).fragment)["token"][0]
    clock[0] += timedelta(minutes=15)
    assert client.post(BASE + "/auth/reset-password", headers=ORIGIN,
                       json={"token": token, "password": NEW, "confirmation": NEW}).status_code == 400
