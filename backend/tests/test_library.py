import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select

from backend.app.db.models import (
    Assignment,
    Attempt,
    AttemptResponse,
    LibrarySelection,
    PracticeSession,
    ProfileContentDelivery,
    ProfileDeviceLink,
    ProfileLinkSession,
    StudentLibraryPublication,
)
from backend.tests.conftest import TOKEN, issue_test_credential
from backend.tests.test_student_identity import BASE, ORIGIN, create, register
from backend.tests.test_student_identity import client as student_client


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    yield from student_client.__wrapped__(request, tmp_path)


@pytest.fixture(autouse=True)
def cleanup(client):
    yield
    with client.app.state.session_factory() as session:
        for model in (PracticeSession, AttemptResponse, Attempt, ProfileContentDelivery,
                      LibrarySelection, StudentLibraryPublication, ProfileDeviceLink, ProfileLinkSession):
            session.execute(delete(model))
        session.commit()


def publish(client, version=1, visible=True, *, pack=None):
    from backend.app.db.models import AdminUser
    from backend.app.services.auth import password_hash
    with client.app.state.session_factory() as session:
        staff = session.scalar(select(AdminUser).where(AdminUser.email == "library-staff@test"))
        if not staff:
            session.add(AdminUser(email="library-staff@test", role="admin",
                                  password_hash=password_hash("staff-test-password")))
            session.commit()
    assert client.post("/api/v1/admin/auth/login", headers=ORIGIN, json={
        "email": "library-staff@test", "password": "staff-test-password"
    }).status_code == 200
    if pack is None:
        pack = json.loads(Path("content/sample_biology.json").read_text())
    pack["set"]["version"] = version
    data = json.dumps(pack).encode()
    upload = client.post("/api/v1/admin/content/upload", content=data, headers=ORIGIN)
    assert upload.status_code == 201, upload.text
    row = upload.json()
    path = "/api/v1/admin/content/versions/" + str(row["id"])
    assert client.post(path + "/validate", headers=ORIGIN).status_code == 200
    published = client.post(path + "/publish", headers=ORIGIN)
    assert published.status_code == 200, published.text
    if visible:
        assert client.put(path + "/student-library", headers=ORIGIN,
                          json={"enabled": True}).status_code == 200
    return published.json(), data


def link(client, profile, local="p1", *, token=TOKEN):
    intent = client.post(BASE + "/profiles/" + profile["id"] + "/link-sessions",
                         headers=ORIGIN).json()
    response = client.post("/api/v1/profile-links/claim",
        json={"code": intent["code"], "local_profile_id": local},
        headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200, response.text
    return response.json()


def select_pack(client, profile, set_id="biology-cell-practice-01"):
    response = client.post(BASE + "/profiles/" + profile["id"] + "/library",
                           headers=ORIGIN, json={"set_id": set_id})
    assert response.status_code == 201, response.text
    return response.json()


def test_discovery_is_explicit_and_published_only(client, auth_headers):
    published, data = publish(client, visible=False)
    assert client.get(BASE + "/library").status_code == 401
    register(client)
    assert client.get(BASE + "/library").json()["items"] == []
    path = "/api/v1/admin/content/versions/" + str(published["id"])
    assert client.put(path + "/student-library", headers=ORIGIN, json={"enabled": True}).status_code == 200
    items = client.get(BASE + "/library?subject=Biology&search=cell").json()["items"]
    assert len(items) == 1 and "storage_path" not in items[0]
    assert items[0]["set_id"] == "biology-cell-practice-01"
    assert client.get(BASE + "/library?subject=Chemistry").json()["items"] == []
    assert client.get(BASE + "/library/biology-cell-practice-01").status_code == 200
    assert client.get(BASE + "/library/biology-cell-practice-01/versions").status_code == 200
    # No device-wide assignment was created by student discovery.
    assert client.get("/api/v1/content/catalog", headers=auth_headers).json()["packs"] == []
    assert client.get("/api/v1/content/packs/biology-cell-practice-01/1",
                      headers=auth_headers).status_code == 404
    assert client.post(path + "/archive", headers=ORIGIN).status_code == 200
    assert client.get(BASE + "/library").json()["items"] == []


def test_iat_category_filters_before_pagination(client):
    pack = json.loads(Path("content/sample_biology.json").read_text())
    publish(client, pack=pack)
    general_id = pack["set"]["id"]
    pack["set"].update(id="iat-chemistry-test", subject="Chemistry")
    publish(client, pack=pack)
    pack["set"].update(id="legacy-biology-test", subject="Biology", title="IAT Biology fixture")
    publish(client, pack=pack)

    register(client)
    path = BASE + "/library"
    first = client.get(path, params={"category": "iat", "limit": 1}).json()
    assert [item["set_id"] for item in first["items"]] == ["legacy-biology-test"]
    assert first["next_offset"] == 1
    second = client.get(path, params={"category": "iat", "offset": 1, "limit": 1}).json()
    assert [item["set_id"] for item in second["items"]] == ["iat-chemistry-test"]
    assert second["next_offset"] is None
    chemistry = client.get(path, params={"category": "iat", "subject": "Chemistry"}).json()
    assert [item["set_id"] for item in chemistry["items"]] == ["iat-chemistry-test"]
    general = client.get(path, params={"category": "general"}).json()
    assert [item["set_id"] for item in general["items"]] == [general_id]


def test_selection_delivery_and_download_are_profile_scoped(client, auth_headers):
    row, data = publish(client)
    a = register(client)
    profile = create(client)
    mapping = link(client, profile)
    selected = select_pack(client, profile)
    base = BASE + "/profiles/" + profile["id"] + "/library"
    endpoint = "/api/v1/profile-content/" + mapping["link_id"]
    params = {"local_profile_id": "p1"}
    assert client.get(endpoint + "/catalog", params=params, headers=auth_headers).json()["packs"] == []
    response = client.post(base + "/" + selected["id"] + "/deliveries", headers=ORIGIN,
                           json={"link_id": mapping["link_id"]})
    assert response.status_code == 201, response.text
    catalog = client.get(endpoint + "/catalog", params=params, headers=auth_headers)
    assert catalog.status_code == 200, catalog.text
    assert catalog.json()["packs"][0]["version"] == 1
    response = client.get(endpoint + "/packs/biology-cell-practice-01/1", params=params, headers=auth_headers)
    assert response.content == data
    assert client.get(endpoint + "/catalog", params={"local_profile_id": "other"},
                      headers=auth_headers).status_code == 403
    assert client.get(endpoint + "/catalog", params=params).status_code == 401
    issue_test_credential(client.app, token="device_unrelated.secret", device_uuid=uuid4())
    assert client.get(endpoint + "/catalog", params=params,
        headers={"Authorization": "Bearer device_unrelated.secret"}).status_code == 403
    status = client.post(endpoint + "/status", headers=auth_headers, json={
        **params, "set_id": "biology-cell-practice-01", "version": 1, "status": "downloaded"})
    assert status.status_code == 200, status.text
    assert client.get(base).json()[0]["deliveries"][0]["status"] == "downloaded"
    cookie = client.cookies.get("assessment_student_session")
    client.cookies.clear()
    b = register(client, "b@example.test")
    foreign = create(client)
    foreign_base = BASE + "/profiles/" + foreign["id"] + "/library"
    assert client.get(base).status_code == 404
    assert client.get(BASE + "/library?profile_id=" + profile["id"]).status_code == 404
    assert client.post(base, headers=ORIGIN, json={"set_id": "biology-cell-practice-01"}).status_code == 404
    assert client.delete(base + "/" + selected["id"], headers=ORIGIN).status_code == 404
    assert client.post(foreign_base + "/" + selected["id"] + "/deliveries", headers=ORIGIN,
                      json={"link_id": mapping["link_id"]}).status_code == 404
    client.cookies.clear()
    client.cookies.set("assessment_student_session", cookie)
    assert client.delete(base + "/" + selected["id"], headers=ORIGIN).status_code == 200
    assert client.get(endpoint + "/catalog", params=params, headers=auth_headers).json()["packs"] == []
    assert client.get(endpoint + "/packs/biology-cell-practice-01/1", params=params,
                      headers=auth_headers).status_code == 404
    assert a["id"] != b["id"]


def test_latest_available_version_removal_and_assignment_separation(client, auth_headers):
    first, _ = publish(client)
    register(client)
    profile = create(client)
    mapping = link(client, profile)
    selected = select_pack(client, profile)
    base = BASE + "/profiles/" + profile["id"] + "/library"
    assert client.post(base + "/" + selected["id"] + "/deliveries", headers=ORIGIN,
                       json={"link_id": mapping["link_id"]}).status_code == 201
    publish(client, version=2)
    catalog = client.get("/api/v1/profile-content/" + mapping["link_id"] + "/catalog",
        params={"local_profile_id": "p1"}, headers=auth_headers).json()
    assert catalog["packs"][0]["version"] == 2
    assert len(client.get(BASE + "/library/biology-cell-practice-01/versions").json()) == 2
    assert client.get(base).json()[0]["pack"]["version"] == 2
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(Assignment.id))) == 0
        assert session.scalar(select(func.count(LibrarySelection.id))) == 1
    # Existing assignment API continues to work independently.
    assert client.post("/api/v1/admin/assignments", headers=ORIGIN,
        json={"pack_id": first["pack_id"], "all_devices": True}).status_code == 201
    assert len(client.get("/api/v1/content/catalog", headers=auth_headers).json()["packs"]) == 1
    assert client.delete(base + "/" + selected["id"], headers=ORIGIN).status_code == 200
    endpoint = "/api/v1/profile-content/" + mapping["link_id"]
    operation = client.get(endpoint + "/operations", params={"local_profile_id": "p1"}, headers=auth_headers).json()["removals"][0]
    ack = client.post(endpoint + "/operations/" + operation["id"] + "/status", headers=auth_headers,
        json={"local_profile_id": "p1", "revision": operation["revision"], "status": "removed"})
    assert ack.status_code == 200, ack.text
    again = select_pack(client, profile)
    assert again["id"] == selected["id"]
    # Re-add is the new desired intent and starts a fresh delivery generation.
    assert again["deliveries"][0]["status"] == "queued"
    assert again["deliveries"][0]["operation"] == "install"



def test_persisted_selection_prevents_destructive_downgrade_and_history_is_retained(client, payload, auth_headers):
    from alembic import command
    from alembic.config import Config

    from backend.app.db.models import Attempt, AttemptResponse
    from backend.tests.conftest import upload_headers
    publish(client)
    register(client)
    profile = create(client)
    chosen = select_pack(client, profile)
    url = "/api/v1/attempts/" + payload["attempt_id"]
    assert client.put(url, json=payload,
        headers=upload_headers(auth_headers, payload["attempt_id"])).status_code == 201
    assert client.delete(BASE + "/profiles/" + profile["id"] + "/library/" + chosen["id"],
                         headers=ORIGIN).status_code == 200
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(Attempt.id))) == 1
        assert session.scalar(select(func.count(AttemptResponse.id))) == len(payload["responses"])
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = client.app.state.settings.database_url
    if client.app.state.engine.dialect.name == "sqlite":
        command.stamp(config, "20261029_01")  # This fixture creates a disposable schema via metadata.
    with pytest.raises(RuntimeError, match="Library data exists"):
        command.downgrade(config, "20261028_02")
    with client.app.state.session_factory() as session:
        # Only test-owned attempt rows are cleaned up before the shared fixture reset.
        session.execute(delete(AttemptResponse))
        session.execute(delete(Attempt))
        session.commit()


def test_foreign_link_target_and_revoked_link_fail_closed(client, auth_headers):
    publish(client)
    register(client)
    a = create(client)
    b = create(client, "JEE")
    linked_a = link(client, a, "a-local")
    linked_b = link(client, b, "b-local")
    selected = select_pack(client, a)
    base = BASE + "/profiles/" + a["id"] + "/library/" + selected["id"]
    assert client.post(base + "/deliveries", headers=ORIGIN,
                      json={"link_id": linked_b["link_id"]}).status_code == 404
    assert client.post(base + "/deliveries", headers=ORIGIN,
                      json={"link_id": linked_a["link_id"]}).status_code == 201
    assert client.delete(BASE + "/profiles/" + a["id"] + "/links/" + linked_a["link_id"],
                         headers=ORIGIN).status_code == 200
    assert client.get("/api/v1/profile-content/" + linked_a["link_id"] + "/catalog",
        params={"local_profile_id": "a-local"}, headers=auth_headers).status_code == 403


def test_device_history_detail_is_completed_and_exact_link_scoped(client, auth_headers):
    from backend.app.db.models import StudyProfile
    from backend.tests.test_practice import confirm, start

    publish(client)
    register(client)
    a = create(client, "Biology")
    b = create(client, "JEE")
    link_a = link(client, a, "a-local")
    link_b = link(client, b, "b-local")
    assert link_b["study_profile_id"] == b["id"]
    select_pack(client, a)
    select_pack(client, b)
    draft_a = start(client, a)
    endpoint = f"/api/v1/profile-content/{link_a['link_id']}/history/{draft_a['attempt_id']}"
    params_a = {"local_profile_id": "a-local"}
    assert client.get(endpoint, params=params_a, headers=auth_headers).status_code == 404
    assert client.get(endpoint, params=params_a).status_code == 401
    assert client.get(endpoint, params={"local_profile_id": "b-local"},
                      headers=auth_headers).status_code == 403

    progress = draft_a["progress"]
    progress["responses"][0].update(
        selected_key="A", confidence="sure", response_time_ms=4321, marked_review=True
    )
    progress["current_index"] = 1
    from backend.tests.test_practice import save
    saved, _ = save(client, draft_a, progress)
    confirmed = confirm(client, saved)
    submitted = client.post(
        "/api/v1/student/practice/" + draft_a["attempt_id"] + "/submit",
        headers={"Origin": ORIGIN["Origin"]}, json={"revision": confirmed["revision"]},
    )
    assert submitted.status_code == 200, submitted.text
    detail_response = client.get(endpoint, params=params_a, headers=auth_headers)
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["status"] == "completed"
    assert detail["attempt_id"] == draft_a["attempt_id"]
    assert detail["study_profile_id"] == a["id"]
    assert detail["set_id"] == "biology-cell-practice-01" and detail["version"] == 1
    assert detail["review_available"] is True
    first = detail["review"][0]
    assert (first["selected_key"], first["correct_key"], first["is_correct"]) == ("A", "A", True)
    assert first["confidence"] == "sure" and first["marked_review"] is True
    assert "figure_url" not in first and "solution_figure_url" not in first

    # A different profile's completed UUID is not visible through link A.
    draft_b = start(client, b)
    confirmed_b = confirm(client, draft_b)
    submitted_b = client.post(
        "/api/v1/student/practice/" + draft_b["attempt_id"] + "/submit",
        headers={"Origin": ORIGIN["Origin"]}, json={"revision": confirmed_b["revision"]},
    )
    assert submitted_b.status_code == 200
    foreign = client.get(
        f"/api/v1/profile-content/{link_a['link_id']}/history/{draft_b['attempt_id']}",
        params=params_a, headers=auth_headers,
    )
    assert foreign.status_code == 404

    issue_test_credential(client.app, token="device_other_device.secret", device_uuid=uuid4())
    unrelated = client.get(endpoint, params=params_a,
        headers={"Authorization": "Bearer device_other_device.secret"})
    assert unrelated.status_code == 403
    with client.app.state.session_factory() as session:
        profile_row = session.get(StudyProfile, UUID(a["id"]))
        profile_row.status = "archived"
        session.commit()
    assert client.get(endpoint, params=params_a, headers=auth_headers).status_code == 403
    with client.app.state.session_factory() as session:
        profile_row = session.get(StudyProfile, UUID(a["id"]))
        profile_row.status = "active"
        session.commit()

    assert client.delete(
        f"{BASE}/profiles/{a['id']}/links/{link_a['link_id']}", headers=ORIGIN
    ).status_code == 200
    assert client.get(endpoint, params=params_a, headers=auth_headers).status_code == 403


def test_delivery_stages_persist_and_late_or_old_version_acks_cannot_regress(client, auth_headers):
    publish(client)
    register(client)
    profile = create(client)
    mapping = link(client, profile)
    selection = select_pack(client, profile)
    base = BASE + "/profiles/" + profile["id"] + "/library"
    send_path = base + "/" + selection["id"] + "/deliveries"
    body = {"link_id": mapping["link_id"]}
    assert client.post(send_path, headers=ORIGIN, json=body).status_code == 201
    endpoint = "/api/v1/profile-content/" + mapping["link_id"] + "/status"
    ack = {"local_profile_id": "p1", "set_id": selection["set_id"], "version": 1}
    def status():
        return client.get(base).json()[0]["deliveries"][0]
    assert status()["status"] == "queued"
    for stage in ("device_seen", "downloading", "downloaded", "installed"):
        response = client.post(endpoint, headers=auth_headers, json={**ack, "status": stage})
        assert response.status_code == 200, response.text
        assert status()["status"] == stage
    for late in ("device_seen", "downloading", "failed"):
        assert client.post(endpoint, headers=auth_headers, json={**ack, "status": late}).json()["status"] == "installed"
    assert client.post(send_path, headers=ORIGIN, json=body).json()["deliveries"][0]["status"] == "installed"
    assert client.post(endpoint, headers=auth_headers, json={**ack, "local_profile_id": "foreign", "status": "installed"}).status_code == 403
    publish(client, version=2)
    assert status()["status"] == "queued" and status()["update_available"]
    assert client.post(endpoint, headers=auth_headers, json={**ack, "status": "installed"}).status_code == 409
    assert client.post(endpoint, headers=auth_headers, json={**ack, "version": 2, "status": "device_seen"}).status_code == 200
    assert status()["status"] == "device_seen"


def test_device_question_bank_discovery_and_self_service_delivery(client, auth_headers):
    from backend.app.api.routes.uploads import save_pack

    published, content = publish(client)
    pack = json.loads(content)
    public_id = pack["set"]["id"]
    pack["set"].update(id="chemistry-test", subject="Chemistry", title="Chemistry practice")
    publish(client, pack=pack)
    pack["set"].update(id="assignment-only", title="Assigned only")
    hidden, _ = publish(client, visible=False, pack=pack)
    assert client.post("/api/v1/admin/assignments", headers=ORIGIN,
        json={"pack_id": hidden["pack_id"], "all_devices": True}).status_code == 201
    pack["set"].update(id="archived-bank", title="Archived questions")
    archived, _ = publish(client, pack=pack)
    assert client.post(f"/api/v1/admin/content/versions/{archived['id']}/archive",
                       headers=ORIGIN).status_code == 200

    account = register(client)
    profile = create(client)
    mapping = link(client, profile)
    pack["set"].update(id="private-bank", title="Private questions")
    with client.app.state.session_factory() as session:
        save_pack(session, client.app.state.storage, pack, client.app.state.clock(),
                  owner_id=UUID(account["id"]))
        session.commit()

    base = "/api/v1/profile-content/" + mapping["link_id"]
    browse, queue = base + "/question-banks", base + "/question-banks/download"
    params = {"local_profile_id": "p1"}
    body = {**params, "set_id": public_id, "version": 1}
    assert client.get(browse, params=params).status_code == 401
    assert client.get(browse, params={"local_profile_id": "other"}, headers=auth_headers).status_code == 403
    issue_test_credential(client.app, token="device_question_banks.secret", device_uuid=uuid4())
    other_headers = {"Authorization": "Bearer device_question_banks.secret"}
    assert client.get(browse, params=params, headers=other_headers).status_code == 403
    assert client.post(queue, json=body, headers=other_headers).status_code == 403

    first = client.get(browse, params={**params, "limit": 1}, headers=auth_headers).json()
    assert [p["set_id"] for p in first["packs"]] == [public_id]
    assert first["next_offset"] == 1
    assert "storage_path" not in first["packs"][0]
    second = client.get(browse, params={**params, "offset": 1, "limit": 1}, headers=auth_headers).json()
    assert [p["set_id"] for p in second["packs"]] == ["chemistry-test"]
    assert second["next_offset"] is None
    filtered = client.get(browse, params={**params, "subject": "bio", "chapter": "cell", "search": "cell"},
                          headers=auth_headers).json()
    assert [p["set_id"] for p in filtered["packs"]] == [public_id]
    assert client.get(browse, params={**params, "search": "%"}, headers=auth_headers).json()["packs"] == []
    for rejected in ("private-bank", "assignment-only", "archived-bank"):
        assert client.post(queue, json={**body, "set_id": rejected}, headers=auth_headers).status_code == 404

    download_path = f"{base}/packs/{public_id}/1"
    assert client.get(download_path, params=params, headers=auth_headers).status_code == 404
    response = client.post(queue, json=body, headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()["sha256"] == published["sha256"]
    assert client.post(queue, json=body, headers=auth_headers).json() == response.json()
    assert client.get(download_path, params=params, headers=auth_headers).content == content
    delivery_url = base + "/catalog"
    grants = client.get(delivery_url, params=params, headers=auth_headers).json()["packs"]
    assert [(p["set_id"], p["version"]) for p in grants] == [(public_id, 1)]
    assert client.post(base + "/status", headers=auth_headers, json={
        **body, "revision": grants[0]["delivery_revision"], "operation_id": grants[0]["delivery_id"],
        "status": "installed",
    }).json() == {"status": "installed"}
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(ProfileContentDelivery.id))) == 1

    # Private uploads can still be sent explicitly to this profile.
    selected = select_pack(client, profile, "private-bank")
    member_library = BASE + "/profiles/" + profile["id"] + "/library"
    assert client.post(f"{member_library}/{selected['id']}/deliveries", headers=ORIGIN,
                       json={"link_id": mapping["link_id"]}).status_code == 201
    assert client.get(base + "/packs/private-bank/1", params=params, headers=auth_headers).status_code == 200
    assert client.post(queue, json={**body, "set_id": "private-bank"}, headers=auth_headers).status_code == 404
    publish(client, version=2)
    assert client.post(queue, json=body, headers=auth_headers).status_code == 409
    assert client.get(download_path, params=params, headers=auth_headers).content == content
    assert client.delete(BASE + "/profiles/" + profile["id"] + "/links/" + mapping["link_id"],
                         headers=ORIGIN).status_code == 200
    assert client.get(browse, params=params, headers=auth_headers).status_code == 403
    assert client.post(queue, json={**body, "version": 2}, headers=auth_headers).status_code == 403


def test_device_bank_exam_and_subject_filters_apply_before_paging(client, auth_headers):
    pack = json.loads(Path("content/sample_biology.json").read_text())
    for set_id, title, subject in (
        ("jee-main-pi-mechanics", "Mechanics", "Physics"),
        ("jee-advanced-algebra", "JEE Advanced Algebra", "Mathematics"),
        ("legacy-motion", "IIT JEE Motion", "Physics"),
        ("iat-mechanics", "IAT Mechanics", "Physics"),
    ):
        pack["set"].update(id=set_id, title=title, subject=subject)
        publish(client, pack=pack)

    register(client)
    mapping = link(client, create(client))
    endpoint = f"/api/v1/profile-content/{mapping['link_id']}/question-banks"

    def browse(**filters):
        response = client.get(endpoint, params={"local_profile_id": "p1", **filters}, headers=auth_headers)
        assert response.status_code == 200, response.text
        page = response.json()
        assert page["exam"] == filters.get("exam", "")
        return [pack["set_id"] for pack in page["packs"]], page["next_offset"]

    assert browse(subject="Physics") == (["iat-mechanics", "jee-main-pi-mechanics", "legacy-motion"], None)
    assert browse(exam="jee", subject="Physics", limit=1) == (["jee-main-pi-mechanics"], 1)
    assert browse(exam="jee", subject="Physics", limit=1, offset=1) == (["legacy-motion"], None)
    assert browse(exam="jee", subject="math", search="algebra") == (["jee-advanced-algebra"], None)
    assert browse(exam="iat") == (["iat-mechanics"], None)


def test_device_redownload_leaves_other_device_removal_in_progress(client, auth_headers):
    publish(client)
    register(client)
    profile = create(client)
    token = "device_second_pi.secret"
    issue_test_credential(client.app, token=token, device_uuid=uuid4())
    other_headers = {"Authorization": f"Bearer {token}"}
    primary = "/api/v1/profile-content/" + link(client, profile)["link_id"]
    secondary = "/api/v1/profile-content/" + link(client, profile, token=token)["link_id"]
    body = {"local_profile_id": "p1", "set_id": "biology-cell-practice-01", "version": 1}
    for base, headers in ((primary, auth_headers), (secondary, other_headers)):
        assert client.post(base + "/question-banks/download", json=body, headers=headers).status_code == 200

    member_library = BASE + "/profiles/" + profile["id"] + "/library"
    selection = client.get(member_library).json()[0]
    assert client.delete(f"{member_library}/{selection['id']}", headers=ORIGIN).status_code == 200
    assert client.post(primary + "/question-banks/download", json=body, headers=auth_headers).status_code == 200
    params = {"local_profile_id": "p1"}
    operations = client.get(secondary + "/operations", params=params, headers=other_headers).json()
    assert operations["installations"] == []
    removal, = operations["removals"]
    response = client.post(f"{secondary}/operations/{removal['id']}/status", headers=other_headers,
                           json={**params, "revision": removal["revision"], "status": "removed"})
    assert response.json() == {"status": "removed"}
    assert client.get(primary + "/catalog", params=params, headers=auth_headers).json()["packs"]
    assert client.get(secondary + "/catalog", params=params, headers=other_headers).json()["packs"] == []
