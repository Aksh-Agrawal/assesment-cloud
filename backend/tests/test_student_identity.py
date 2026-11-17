import os
from datetime import timedelta
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect, select, update
from sqlalchemy.engine import make_url

from backend.app.config import Settings
from backend.app.db.models import (
    Attempt,
    QuestionSet,
    StudentAccount,
    StudentPasswordCredential,
    StudentSession,
    StudyProfile,
)
from backend.app.main import create_app
from backend.tests.conftest import issue_test_credential, upload_headers


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    url = f"sqlite:///{(tmp_path / 'student.db').as_posix()}"
    if request.param == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if not parsed.drivername.startswith("postgresql") or "test" not in (parsed.database or "").lower():
            pytest.fail("Only a disposable PostgreSQL test database may be reset")
        config = Config("backend/alembic.ini")
        config.attributes["database_url"] = url
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    app = create_app(Settings(database_url=url, content_storage_path=tmp_path / "content"))
    with TestClient(app) as connection:
        issue_test_credential(app)
        yield connection
        with app.state.session_factory() as session:
            if request.param == "postgres":
                # Migration tests can leave the test database at a revision without pack ownership.
                columns = inspect(session.connection()).get_columns(QuestionSet.__tablename__)
                if any(column["name"] == "owner_account_id" for column in columns):
                    session.execute(update(QuestionSet).where(QuestionSet.owner_account_id.is_not(None))
                                    .values(owner_account_id=None))
            for model in (StudentSession, StudentPasswordCredential, StudyProfile, StudentAccount):
                session.execute(delete(model))
            session.commit()


BASE = "/api/v1/student"
ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = " student-password-123 "


def register(client, email="a@example.com"):
    response = client.post(BASE + "/auth/register", json={
        "email": email, "password": PASSWORD, "display_name": "Student"
    }, headers=ORIGIN)
    assert response.status_code == 201, response.text
    return response.json()


def create(client, name="NEET"):
    response = client.post(BASE + "/profiles", json={"name": name, "exam_context": name},
                           headers=ORIGIN)
    assert response.status_code == 201, response.text
    return response.json()


def test_registration_login_logout_current_and_secret_storage(client):
    account = register(client, "A@Example.com")
    assert account["email"] == "a@example.com"
    assert "password" not in str(account)
    assert client.get(BASE + "/me").json()["id"] == account["id"]
    with client.app.state.session_factory() as session:
        credential = session.get(StudentPasswordCredential, UUID(account["id"]))
        assert credential.password_hash != PASSWORD
        row = session.scalar(select(StudentSession))
        assert row.token_hash != client.cookies.get("assessment_student_session")
    token = client.cookies.get("assessment_student_session")
    assert client.post(BASE + "/auth/logout", headers=ORIGIN).status_code == 200
    client.cookies.set("assessment_student_session", token)
    assert client.get(BASE + "/me").status_code == 401
    client.cookies.clear()
    assert client.post(BASE + "/auth/login", json={
        "email": account["email"], "password": PASSWORD.strip()
    }, headers=ORIGIN).status_code == 401
    response = client.post(BASE + "/auth/login", json={
        "email": account["email"], "password": PASSWORD
    }, headers=ORIGIN)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get(BASE + "/me").headers["cache-control"] == "no-store"
    assert client.get("/api/v1/admin/auth/me").status_code == 401


def test_profiles_require_student_and_reject_owner_injection(client, auth_headers):
    assert client.get(BASE + "/profiles", headers=auth_headers).status_code == 401
    assert client.post(BASE + "/profiles", json={"name": "N", "exam_context": "NEET"},
                       headers=auth_headers).status_code == 401
    account = register(client)
    assert client.post(BASE + "/profiles", json={
        "name": "N", "exam_context": "N", "account_id": account["id"]
    }, headers=ORIGIN).status_code == 422
    assert client.post(BASE + "/profiles", json={
        "name": "   ", "exam_context": "N"
    }, headers=ORIGIN).status_code == 422


def test_two_accounts_cannot_read_write_or_archive_each_others_profiles(client):
    a = register(client)
    a1 = create(client)
    a2 = create(client, "JEE")
    cookie_a = client.cookies.get("assessment_student_session")
    client.cookies.clear()
    b = register(client, "b@example.com")
    b1 = create(client, "UPSC")
    cookie_b = client.cookies.get("assessment_student_session")
    for cookie, own, foreign, count in [(cookie_a, a1, b1, 2), (cookie_b, b1, a1, 1)]:
        client.cookies.clear()
        client.cookies.set("assessment_student_session", cookie)
        rows = client.get(BASE + "/profiles").json()
        assert len(rows) == count
        assert foreign["id"] not in [p["id"] for p in rows]
        assert client.get(BASE + "/profiles/" + own["id"]).status_code == 200
        assert client.patch(BASE + "/profiles/" + own["id"], json={"name": "Updated"},
                            headers=ORIGIN).status_code == 200
        for method, suffix, kwargs in [
            ("GET", "", {}), ("PATCH", "", {"json": {"name": "Stolen"}}),
            ("POST", "/archive", {})
        ]:
            response = client.request(method, BASE + "/profiles/" + foreign["id"] + suffix,
                                      headers=ORIGIN, **kwargs)
            assert response.status_code == 404
        assert client.post(BASE + "/profiles/" + own["id"] + "/archive",
                           headers=ORIGIN).json()["status"] == "archived"
        assert client.post(BASE + "/profiles/" + own["id"] + "/archive",
                           headers=ORIGIN).status_code == 200
        assert client.patch(BASE + "/profiles/" + own["id"], json={"name": "No"},
                            headers=ORIGIN).status_code == 409
    assert a1["account_id"] == a["id"] and a2["account_id"] == a["id"]
    assert b1["account_id"] == b["id"]


def test_session_expiry_and_csrf(client):
    register(client)
    assert client.post(BASE + "/profiles", json={"name": "N", "exam_context": "N"}).status_code == 403
    assert client.post(BASE + "/auth/logout",
                       headers={"Origin": "https://attacker.invalid"}).status_code == 403
    with client.app.state.session_factory() as session:
        row = session.scalar(select(StudentSession))
        row.expires_at = client.app.state.clock() - timedelta(seconds=1)
        session.commit()
    assert client.get(BASE + "/me").status_code == 401


def test_legacy_upload_stays_unclaimed_even_when_student_is_logged_in(client, payload, auth_headers):
    register(client)
    create(client)
    payload["profile"]["server_user_id"] = "unverified-owner"
    headers = upload_headers(auth_headers, payload["attempt_id"])
    url = "/api/v1/attempts/" + payload["attempt_id"]
    assert client.put(url, json=payload, headers=headers).status_code == 201
    assert client.put(url, json=payload, headers=headers).json()["code"] == "already_uploaded"
    with client.app.state.session_factory() as session:
        row = session.scalar(select(Attempt))
        assert row.study_profile_id is None
        assert row.ownership_state == "legacy_unclaimed"
        assert row.source == "device"
        assert row.server_user_id == "unverified-owner"
        assert row.profile_id == payload["profile"]["local_profile_id"]


@pytest.mark.parametrize("endpoint", ["/auth/register", "/auth/login"])
def test_student_auth_rate_limited(client, endpoint):
    for _ in range(20):
        client.post(BASE + endpoint, json={}, headers=ORIGIN)
    assert client.post(BASE + endpoint, json={}, headers=ORIGIN).status_code == 429


def test_rejected_password_is_never_echoed_by_validation(client):
    raw = "p@ss1"
    response = client.post(BASE + "/auth/register", json={
        "email": "a@example.com", "display_name": "Student", "password": raw
    }, headers=ORIGIN)
    assert response.status_code == 422
    assert raw not in response.text


def test_staff_session_is_not_a_student_session(client):
    from backend.app.db.models import AdminUser
    from backend.app.services.auth import password_hash
    with client.app.state.session_factory() as session:
        session.add(AdminUser(email="staff@test", role="admin", password_hash=password_hash(PASSWORD)))
        session.commit()
    assert client.post("/api/v1/admin/auth/login", json={
        "email": "staff@test", "password": PASSWORD
    }, headers=ORIGIN).status_code == 200
    assert client.get(BASE + "/me").status_code == 401
    assert client.get(BASE + "/profiles").status_code == 401


def test_safe_profile_delete_without_history(client):
    register(client)
    profile = create(client, "Temp Profile")
    p_id = profile["id"]
    # Deleting profile without history succeeds
    res = client.delete(f"{BASE}/profiles/{p_id}", headers=ORIGIN)
    assert res.status_code == 200
    assert res.json()["status"] == "deleted"
    # Profile no longer in list
    profiles = client.get(f"{BASE}/profiles").json()
    assert not any(p["id"] == p_id for p in profiles)


def test_delete_profile_with_history_rejected_preferring_archive(client):
    register(client)
    profile = create(client, "History Profile")
    p_id = profile["id"]
    import uuid
    from datetime import datetime, timezone
    with client.app.state.session_factory() as session:
        att = Attempt(
            study_profile_id=UUID(p_id),
            source="web",
            ownership_state="owned",
            device_attempt_id=uuid.uuid4(),
            payload_version=1,
            profile_id="profile-test",
            question_set_id="cell",
            question_set_version=1,
            marking_correct=4.0,
            marking_wrong=-1.0,
            marking_skip=0.0,
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            duration_ms=60000,
            score=4.0,
            payload_hash="test-hash",
            created_at=datetime.now(timezone.utc),
        )
        session.add(att)
        session.commit()
    res = client.delete(f"{BASE}/profiles/{p_id}", headers=ORIGIN)
    assert res.status_code == 409
    assert "This profile has assessment history. Archive it instead of permanently deleting it." in res.json()["detail"]
    archive_res = client.post(f"{BASE}/profiles/{p_id}/archive", headers=ORIGIN)
    assert archive_res.status_code == 200
    assert archive_res.json()["status"] == "archived"
    with client.app.state.session_factory() as session:
        session.execute(delete(Attempt).where(Attempt.study_profile_id == UUID(p_id)))
        session.commit()


def test_web_profiles_can_choose_only_published_streams(client, request):
    import json
    from pathlib import Path

    from backend.app.db.models import ContentVersion, StudentLibraryPublication
    from backend.app.services.library import JEE_MAIN_INDEX_KEY
    from backend.tests.test_library import publish

    assert client.get(BASE + "/profile-streams").status_code == 401
    register(client)
    assert client.get(BASE + "/profile-streams").json() == {"streams": []}
    legacy = create(client, "NEET")
    restricted = BASE + "/profiles?published_stream=true"

    unavailable = client.post(restricted, headers=ORIGIN, json={
        "name": "Unavailable", "exam_context": "NEET",
    })
    assert unavailable.status_code == 422

    pack = json.loads(Path("content/sample_biology.json").read_bytes())
    pack["set"].update(id="iat-stream-fixture", title="IAT Biology")
    published, _ = publish(client, pack=pack, visible=False)

    def remove_publication():
        with client.app.state.session_factory() as session:
            pack_id = select(ContentVersion.pack_id).where(ContentVersion.id == published["id"])
            session.execute(delete(StudentLibraryPublication).where(
                StudentLibraryPublication.pack_id.in_(pack_id),
            ))
            session.commit()

    request.addfinalizer(remove_publication)
    assert client.get(BASE + "/profile-streams").json() == {"streams": []}
    client.app.state.storage.put(JEE_MAIN_INDEX_KEY, b'{"total":1,"chapters":[{"id":"chapter"}]}')
    assert client.get(BASE + "/profile-streams").json() == {"streams": ["JEE Main"]}

    path = f"/api/v1/admin/content/versions/{published['id']}/student-library"
    assert client.put(path, headers=ORIGIN, json={"enabled": True}).status_code == 200
    assert client.get(BASE + "/profile-streams").json() == {"streams": ["IAT", "JEE Main"]}
    assert client.post(restricted, headers=ORIGIN, json={
        "name": "IAT prep", "exam_context": "IAT",
    }).status_code == 201

    legacy_url = BASE + "/profiles/" + legacy["id"] + "?published_stream=true"
    renamed = client.patch(legacy_url, headers=ORIGIN, json={"name": "Keep earlier profile"})
    assert renamed.status_code == 200 and renamed.json()["exam_context"] == "NEET"
    assert client.patch(legacy_url, headers=ORIGIN, json={"exam_context": "JEE Advanced"}).status_code == 422
    moved = client.patch(legacy_url, headers=ORIGIN, json={"exam_context": "JEE Main"})
    assert moved.status_code == 200 and moved.json()["exam_context"] == "JEE Main"
