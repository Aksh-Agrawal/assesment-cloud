from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from backend.app.db.models import Attempt, AttemptResponse, ProfileDeviceLink, ProfileLinkSession
from backend.tests.conftest import TOKEN, issue_test_credential, upload_headers
from backend.tests.test_student_identity import BASE, ORIGIN, create, register
from backend.tests.test_student_identity import client as student_client


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    yield from student_client.__wrapped__(request, tmp_path)


@pytest.fixture(autouse=True)
def clean_links(client):
    yield
    with client.app.state.session_factory() as session:
        for model in (AttemptResponse, Attempt, ProfileDeviceLink, ProfileLinkSession):
            session.execute(delete(model))
        session.commit()


def intent(client, profile):
    response = client.post(BASE + "/profiles/" + profile["id"] + "/link-sessions", headers=ORIGIN)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["expires_at"].endswith(("+00:00", "Z"))
    return result


def claim(client, code, local="p1", token=TOKEN):
    return client.post("/api/v1/profile-links/claim",
        json={"code": code, "local_profile_id": local}, headers={"Authorization": "Bearer " + token})


def setup(client):
    register(client)
    profile = create(client)
    return profile, intent(client, profile)


def test_security_lifecycle_and_scope(client):
    profile, code = setup(client)
    base = BASE + "/profiles/" + profile["id"]
    with client.app.state.session_factory() as session:
        row = session.get(ProfileLinkSession, UUID(code["id"]))
        assert code["code"] != row.code_hash and code["code"] not in row.code_hash
    assert client.post("/api/v1/profile-links/claim", json={
        "code": code["code"], "local_profile_id": "p1"
    }).status_code == 401
    a_cookie = client.cookies.get("assessment_student_session")
    client.cookies.clear()
    register(client, "b@example.com")
    for method, path in [("POST", "/link-sessions"), ("GET", "/links"),
                         ("GET", "/link-sessions/" + code["id"]),
                         ("POST", "/link-sessions/" + code["id"] + "/cancel")]:
        assert client.request(method, base + path, headers=ORIGIN).status_code == 404
    client.cookies.clear()
    client.cookies.set("assessment_student_session", a_cookie)
    linked = claim(client, code["code"], "selected-local").json()
    assert linked["study_profile_id"] == profile["id"]
    assert linked["local_profile_id"] == "selected-local"
    assert claim(client, code["code"], "another").json()["detail"]["code"] == "LINK_CONSUMED"
    assert client.get(base + "/links").json()[0]["link_id"] == linked["link_id"]
    assert client.delete(base + "/links/" + linked["link_id"], headers=ORIGIN).json()["status"] == "revoked"
    assert client.get("/api/v1/profile-links/current", params={"local_profile_id": "selected-local"},
        headers={"Authorization": "Bearer " + TOKEN}).json()["status"] == "revoked"


def test_invalid_cancelled_expired_and_conflict(client):
    profile, first = setup(client)
    assert claim(client, "AAAAAAAAAA").json()["detail"]["code"] == "LINK_INVALID"
    base = BASE + "/profiles/" + profile["id"]
    assert client.post(base + "/link-sessions/" + first["id"] + "/cancel",
                       headers=ORIGIN).status_code == 200
    assert claim(client, first["code"]).json()["detail"]["code"] == "LINK_CANCELLED"
    expired = intent(client, profile)
    clock = client.app.state.clock()
    client.app.state.clock = lambda: clock + timedelta(seconds=601)
    assert claim(client, expired["code"]).json()["detail"]["code"] == "LINK_EXPIRED"
    client.app.state.clock = lambda: clock
    good = intent(client, profile)
    assert claim(client, good["code"]).status_code == 200
    other = create(client, "JEE")
    conflict = intent(client, other)
    assert claim(client, conflict["code"]).json()["detail"]["code"] == "LINK_PROFILE_CONFLICT"
    assert client.post("/api/v1/profile-links/claim", json={
        "code": conflict["code"], "local_profile_id": "p1", "student_account_id": str(uuid4())
    }, headers={"Authorization": "Bearer " + TOKEN}).status_code == 422


def test_concurrent_claim_one_winner(client):
    profile, code = setup(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda local: claim(client, code["code"], local), ["one", "two"]))
    assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(ProfileDeviceLink.id))) == 1


def test_new_owned_attempt_old_legacy_and_revocation(client, payload, auth_headers):
    profile, code = setup(client)
    link = claim(client, code["code"], payload["profile"]["local_profile_id"]).json()
    now = client.app.state.clock()
    payload["started_at"] = (now + timedelta(seconds=1)).isoformat()
    payload["completed_at"] = (now + timedelta(seconds=2)).isoformat()
    payload["ownership"] = {"study_profile_id": profile["id"], "link_id": link["link_id"]}
    url = "/api/v1/attempts/" + payload["attempt_id"]
    headers = upload_headers(auth_headers, payload["attempt_id"])
    assert client.put(url, json=payload, headers=headers).status_code == 201
    with client.app.state.session_factory() as session:
        row = session.scalar(select(Attempt))
        assert str(row.study_profile_id) == profile["id"]
        assert row.ownership_state == "owned" and row.source == "device"
    assert client.delete(BASE + "/profiles/" + profile["id"] + "/links/" + link["link_id"],
                         headers=ORIGIN).status_code == 200
    assert client.put(url, json=payload, headers=headers).json()["code"] == "already_uploaded"
    payload["attempt_id"] = str(uuid4())
    assert client.put("/api/v1/attempts/" + payload["attempt_id"], json=payload,
                      headers=upload_headers(auth_headers, payload["attempt_id"])).status_code == 403
    # Legacy payloads never infer ownership from today's linked local profile.
    payload.pop("ownership")
    assert client.put("/api/v1/attempts/" + payload["attempt_id"], json=payload,
                      headers=upload_headers(auth_headers, payload["attempt_id"])).status_code == 201
    with client.app.state.session_factory() as session:
        rows = list(session.scalars(select(Attempt).order_by(Attempt.id)))
        assert rows[0].study_profile_id is not None and rows[1].study_profile_id is None


def test_device_mismatch_cannot_use_or_revoke_another_link(client, payload, auth_headers):
    profile, code = setup(client)
    link = claim(client, code["code"]).json()
    other_id = uuid4()
    issue_test_credential(client.app, token="device_other.secret", device_uuid=other_id)
    response = client.post("/api/v1/profile-links/unlink", json={
        "local_profile_id": "p1", "link_id": link["link_id"]
    }, headers={"Authorization": "Bearer device_other.secret"})
    assert response.status_code == 403
    assert client.get("/api/v1/profile-links/current", params={"local_profile_id": "p1"},
        headers={"Authorization": "Bearer device_other.secret"}).json()["status"] == "unlinked"


def test_foreign_revoke_and_transfer_are_rejected(client):
    profile, code = setup(client)
    link = claim(client, code["code"]).json()
    cookie_a = client.cookies.get("assessment_student_session")
    client.cookies.clear()
    register(client, "b@example.com")
    other = create(client, "JEE")
    path = BASE + "/profiles/" + profile["id"] + "/links/" + link["link_id"]
    assert client.delete(path, headers=ORIGIN).status_code == 404
    client.cookies.clear()
    client.cookies.set("assessment_student_session", cookie_a)
    assert client.delete(path, headers=ORIGIN).status_code == 200
    client.cookies.clear()
    client.post(BASE + "/auth/login", json={
        "email": "b@example.com", "password": " student-password-123 "
    }, headers=ORIGIN)
    other_code = intent(client, other)
    assert claim(client, other_code["code"]).json()["detail"]["code"] == "LINK_PROFILE_CONFLICT"


def test_different_codes_cannot_compete_for_one_local_profile(client):
    profile, first = setup(client)
    second_profile = create(client, "JEE")
    second = intent(client, second_profile)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda code: claim(client, code, "same-local"),
                                  [first["code"], second["code"]]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(ProfileDeviceLink.id))) == 1


def test_upload_rejects_spoofed_local_profile_and_study_target(client, payload, auth_headers):
    profile, code = setup(client)
    linked = claim(client, code["code"], "p1").json()
    payload["ownership"] = {"study_profile_id": profile["id"], "link_id": linked["link_id"]}
    # Authenticated device alone cannot authorize a different local identity.
    response = client.put("/api/v1/attempts/" + payload["attempt_id"], json=payload,
                          headers=upload_headers(auth_headers, payload["attempt_id"]))
    assert response.status_code == 403
    payload["profile"]["local_profile_id"] = "p1"
    payload["ownership"]["study_profile_id"] = str(uuid4())
    response = client.put("/api/v1/attempts/" + payload["attempt_id"], json=payload,
                          headers=upload_headers(auth_headers, payload["attempt_id"]))
    assert response.status_code == 403


def test_claim_rate_limit_and_link_data_blocks_downgrade(client):
    from alembic import command
    from alembic.config import Config
    profile, code = setup(client)
    assert claim(client, code["code"]).status_code == 200
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = client.app.state.settings.database_url
    if client.app.state.engine.dialect.name == "postgresql":
        with pytest.raises(RuntimeError, match="Link data exists"):
            command.downgrade(config, "20261028_01")
    for _ in range(19):
        claim(client, "AAAAAAAAAA")
    assert claim(client, "AAAAAAAAAA").status_code == 429


def test_two_devices_cannot_consume_one_code(client):
    profile, code = setup(client)
    issue_test_credential(client.app, token="device_concurrent.secret", device_uuid=uuid4())
    tokens = [TOKEN, "device_concurrent.secret"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda token: claim(client, code["code"], token=token), tokens))
    assert sorted(r.status_code for r in responses) == [200, 409]
