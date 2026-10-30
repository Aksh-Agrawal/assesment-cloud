"""Consolidated workflow security through real HTTP routes."""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from backend.app.config import Settings
from backend.app.main import create_app
from backend.tests.conftest import client as sqlite_client
from backend.tests.conftest import issue_test_credential
from backend.tests.test_student_identity import BASE, ORIGIN, create, register
from backend.tools.seed_demo_library import seed


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    if request.param == "sqlite":
        yield from sqlite_client.__wrapped__(tmp_path)
        return
    raw = os.environ.get("WORKFLOW_TEST_ADMIN_URL")
    if not raw:
        pytest.skip("Disposable WORKFLOW_TEST_ADMIN_URL required for isolated workflow databases")
    url = make_url(raw)
    assert url.drivername.startswith("postgresql") and "test" in (url.database or "").lower()
    name = "workflow_test_" + uuid4().hex[:12]
    control = create_engine(url, isolation_level="AUTOCOMMIT")
    with control.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    target = url.set(database=name).render_as_string(hide_password=False)
    app = None
    try:
        config = Config("backend/alembic.ini")
        config.attributes["database_url"] = target
        command.upgrade(config, "head")
        app = create_app(Settings(database_url=target, content_storage_path=tmp_path / "objects"))
        with TestClient(app) as test_client:
            issue_test_credential(app)
            yield test_client
    finally:
        if app:
            app.state.engine.dispose()
        with control.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        control.dispose()


def pack():
    return json.loads((Path(__file__).parents[2] / "content/sample_set_1.json").read_text())


def test_limit_and_archived_policy(client):
    register(client)
    profiles = [create(client, name) for name in ("NEET", "JEE", "UPSC")]
    response = client.post(BASE + "/profiles", headers=ORIGIN,
                           json={"name": "fourth", "exam_context": "test"})
    assert response.status_code == 409
    archived = BASE + "/profiles/" + profiles[0]["id"]
    assert client.post(archived + "/archive", headers=ORIGIN).status_code == 200
    replacement = create(client, "Replacement")
    assert replacement["status"] == "active"
    assert client.post(archived + "/restore", headers=ORIGIN).status_code == 409
    assert client.post(BASE + "/profiles/" + replacement["id"] + "/archive", headers=ORIGIN).status_code == 200
    restored = client.post(archived + "/restore", headers=ORIGIN)
    assert restored.status_code == 200 and restored.json()["id"] == profiles[0]["id"]
    assert len(client.get(BASE + "/profiles").json()) == 4


def test_concurrent_profile_creation_never_exceeds_three(client):
    from concurrent.futures import ThreadPoolExecutor

    register(client)

    def attempt(index):
        return client.post(
            BASE + "/profiles", headers=ORIGIN, json={"name": str(index), "exam_context": "NEET"}
        ).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(attempt, range(6)))
    assert statuses.count(201) == 3
    assert statuses.count(409) == 3
    assert len(client.get(BASE + "/profiles").json()) == 3


def test_pairing_expiry_consumption_and_one_primary(client):
    from datetime import timedelta
    from uuid import UUID

    from backend.app.db.models import PairingSession

    register(client)

    def request():
        return client.post("/api/v1/pairing/request", json={"device_id": str(uuid4())}).json()

    expired = request()
    with client.app.state.session_factory() as session:
        session.get(PairingSession, UUID(expired["session_id"])).expires_at = (
            client.app.state.clock() - timedelta(seconds=1)
        )
        session.commit()
    response = client.post(
        BASE + "/devices/connect", headers=ORIGIN, json={"code": expired["pairing_code"]}
    )
    assert response.status_code == 410 and "expired" in response.text
    first = request()
    assert (
        client.post(
            BASE + "/devices/connect", headers=ORIGIN, json={"code": first["pairing_code"]}
        ).status_code
        == 200
    )
    reused = client.post(
        BASE + "/devices/connect", headers=ORIGIN, json={"code": first["pairing_code"]}
    )
    assert reused.status_code == 409 and "already been used" in reused.text
    second = request()
    assert (
        client.post(
            BASE + "/devices/connect", headers=ORIGIN, json={"code": second["pairing_code"]}
        ).status_code
        == 409
    )
    assert len(client.get(BASE + "/devices").json()) == 1


def test_student_pairing_and_sync(client):
    a = register(client)
    p = create(client)
    device_id = str(uuid4())
    intent = client.post("/api/v1/pairing/request", json={"device_id": device_id}).json()
    for path in ("preview", "connect"):
        response = client.post(
            BASE + "/devices/" + path, headers=ORIGIN, json={"code": intent["pairing_code"]}
        )
        assert response.status_code == 200, response.text
    claim = client.post(
        "/api/v1/pairing/" + intent["session_id"] + "/claim",
        headers={"X-Pairing-Claim": intent["claim_secret"]},
    )
    assert claim.status_code == 200, claim.text
    headers = {"Authorization": "Bearer " + claim.json()["credential"]}
    state = client.get("/api/v1/device-account", headers=headers)
    assert state.status_code == 200, state.text
    assert state.json()["account_id"] == a["id"]
    assert state.json()["profiles"][0]["id"] == p["id"]
    from backend.tests.conftest import TOKEN

    linked = state.json()["profiles"][0]
    assert (
        client.get(
            "/api/v1/profile-content/" + linked["link_id"] + "/catalog",
            params={"local_profile_id": linked["local_profile_id"]},
            headers={"Authorization": "Bearer " + TOKEN},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/device-account", headers=headers).json() == state.json()
    for name in ("JEE", "UPSC"):
        assert (
            client.post(
                "/api/v1/device-account/profiles",
                headers=headers,
                json={"name": name, "exam_context": name},
            ).status_code
            == 201
        )
    assert (
        client.post(
            "/api/v1/device-account/profiles",
            headers=headers,
            json={"name": "4", "exam_context": "4"},
        ).status_code
        == 409
    )
    client.cookies.clear()
    register(client, "b@example.com")
    assert client.get(BASE + "/devices").json() == []
    other = client.post("/api/v1/pairing/request", json={"device_id": device_id}).json()
    assert (
        client.post(
            BASE + "/devices/connect", headers=ORIGIN, json={"code": other["pairing_code"]}
        ).status_code
        == 409
    )
    assert client.post("/api/v1/device-account/disconnect", headers=headers).status_code == 200
    assert client.get("/api/v1/device-account", headers=headers).status_code == 401


def test_private_upload_practice_and_cross_account(client, auth_headers):
    register(client)
    p = create(client)
    content = pack()
    response = client.post(BASE + "/uploads", headers=ORIGIN, json=content)
    assert response.status_code == 201, response.text
    sid = response.json()["set_id"]
    assert client.get(BASE + "/uploads").json()[0]["visibility"] == "private"
    assert (
        client.post(
            BASE + "/profiles/" + p["id"] + "/library", headers=ORIGIN, json={"set_id": sid}
        ).status_code
        == 201
    )
    aid = str(uuid4())
    draft = client.post(
        BASE + "/profiles/" + p["id"] + "/practice/start",
        headers=ORIGIN,
        json={"attempt_id": aid, "set_id": sid},
    )
    assert draft.status_code == 201, draft.text
    assert client.get(BASE + "/profiles/" + p["id"] + "/history").json()["items"] == []
    progress = draft.json()["progress"]
    progress["phase"] = "submit_confirm"
    saved = client.patch(
        BASE + "/practice/" + aid,
        headers=ORIGIN,
        json={"revision": 0, "mutation_id": str(uuid4()), "progress": progress},
    )
    assert saved.status_code == 200, saved.text
    assert (
        client.post(
            BASE + "/practice/" + aid + "/submit",
            headers=ORIGIN,
            json={"revision": saved.json()["revision"]},
        ).status_code
        == 200
    )
    assert len(client.get(BASE + "/profiles/" + p["id"] + "/history").json()["items"]) == 1
    assert client.put(BASE + "/uploads/" + sid, headers=ORIGIN, json=content).json()["version"] == 2
    client.cookies.clear()
    register(client, "b@example.com")
    assert client.get(BASE + "/uploads").json() == []
    assert client.get(BASE + "/library").json()["items"] == []
    assert client.get(BASE + "/uploads/" + sid).status_code == 404
    assert client.put(BASE + "/uploads/" + sid, headers=ORIGIN, json=content).status_code == 404
    assert client.delete(BASE + "/uploads/" + sid, headers=ORIGIN).status_code == 404
    assert client.get(BASE + "/library/" + sid + "/versions").status_code == 404
    assert (
        client.get("/api/v1/content/packs/" + sid + "/1", headers=auth_headers).status_code == 404
    )


def test_invalid_uploads_and_idempotent_demo(client):
    register(client)
    assert (
        client.post(
            BASE + "/uploads",
            headers={**ORIGIN, "Content-Type": "application/json"},
            content=b"{bad",
        ).status_code
        == 422
    )
    assert (
        client.post(
            BASE + "/uploads", headers={**ORIGIN, "Content-Type": "text/plain"}, content=b"{}"
        ).status_code
        == 415
    )
    for field, value in (("correct_key", "Z"), ("question_type", "numeric")):
        content = pack()
        content["questions"][0][field] = value
        assert client.post(BASE + "/uploads", headers=ORIGIN, json=content).status_code == 422
    maximum = client.app.state.settings.max_upload_bytes
    assert (
        client.post(
            BASE + "/uploads", headers={**ORIGIN, "Content-Length": str(maximum + 1)}, content=b"{}"
        ).status_code
        == 413
    )
    with client.app.state.session_factory() as session:
        seed(session, client.app.state.storage)
        seed(session, client.app.state.storage)
    assert len(client.get(BASE + "/library").json()["items"]) == 4
