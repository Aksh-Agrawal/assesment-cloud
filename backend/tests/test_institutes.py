"""Consent, scope, assigned scoring, removal and personal-data privacy on both databases."""

from copy import deepcopy
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select

from backend.app.db.models import (
    AdminUser,
    AssignmentRecipient,
    Attempt,
    AttemptResponse,
    Institute,
    InstituteAssignment,
    InstituteGroup,
    InstituteGroupMember,
    InstituteInvitation,
    InstituteMembership,
    InstituteStaffMembership,
    LibrarySelection,
    PracticeSession,
    QuestionPack,
    StudentLibraryPublication,
)
from backend.app.services.auth import password_hash
from backend.tests.test_library import publish
from backend.tests.test_student_identity import (
    BASE,
    ORIGIN,
    create,
    register,
)
from backend.tests.test_student_identity import (
    client as student_client,
)

S = "/api/v1/admin/institutes"


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    yield from student_client.__wrapped__(request, tmp_path)


@pytest.fixture(autouse=True)
def cleanup(client):
    yield
    with client.app.state.session_factory() as s:
        for model in (
            PracticeSession,
            AttemptResponse,
            Attempt,
            AssignmentRecipient,
            InstituteGroupMember,
            InstituteInvitation,
            InstituteAssignment,
            InstituteGroup,
            InstituteMembership,
            InstituteStaffMembership,
            Institute,
            LibrarySelection,
            StudentLibraryPublication,
        ):
            s.execute(delete(model))
        s.commit()


def post(c, path, body=None, expected=200):
    r = c.post(path, headers=ORIGIN, json=body)
    assert r.status_code == expected, r.text
    return r.json()


def setup(c):
    publish(c)
    a = register(c)
    p = create(c)
    other = create(c, "JEE")
    institute = post(c, S, {"name": "Academy X"}, 201)
    with c.app.state.session_factory() as s:
        s.add_all(
            [
                AdminUser(
                    email=email,
                    role="teacher",
                    active=True,
                    password_hash=password_hash("teacher-password"),
                )
                for email in ("x@teacher.test", "y@teacher.test")
            ]
        )
        s.commit()
        pack = s.scalar(select(QuestionPack))
        pack_id = pack.id
    post(
        c, S + "/" + institute["id"] + "/staff", {"email": "x@teacher.test", "role": "teacher"}, 201
    )
    y = post(c, S, {"name": "Academy Y"}, 201)
    post(c, S + "/" + y["id"] + "/staff", {"email": "y@teacher.test", "role": "teacher"}, 201)
    teacher(c, "x")
    return a, p, other, institute, y, pack_id


def teacher(c, name):
    post(
        c,
        "/api/v1/admin/auth/login",
        {"email": name + "@teacher.test", "password": "teacher-password"},
    )


def invite(c, i):
    return post(
        c,
        S + "/" + i["id"] + "/invitations",
        {"email": "a@example.com", "profile_name": "NEET"},
        201,
    )


def join(c, i):
    code = invite(c, i)["code"]
    preview = post(c, BASE + "/institute-invitations/preview", {"code": code})
    assert preview["profile_name"] == "NEET"
    return post(c, BASE + "/institute-invitations/accept", {"code": code})


def assigned(c, i, m, pack, group=False):
    body = {"pack_id": pack, "title": "Mock Test", "membership_ids": [m["membership_id"]]}
    if group:
        g = post(c, S + "/" + i["id"] + "/groups", {"name": "NEET Batch A"}, 201)
        post(
            c,
            S + "/" + i["id"] + "/groups/" + g["id"] + "/members",
            {"membership_id": m["membership_id"]},
        )
        body["group_ids"] = [g["id"]]  # also direct recipient; resolves once
    return post(c, S + "/" + i["id"] + "/assignments", body, 201)


def complete(c, p, assignment=None):
    body = {"attempt_id": str(uuid4()), "set_id": "biology-cell-practice-01"}
    if assignment:
        body["institute_assignment_id"] = assignment["id"]
    draft = post(c, BASE + "/profiles/" + p["id"] + "/practice/start", body, 201)
    progress = deepcopy(draft["progress"])
    progress["phase"] = "submit_confirm"
    progress["responses"][0].update(selected_key="A", confidence="sure")
    saved = c.patch(
        BASE + "/practice/" + draft["attempt_id"],
        headers=ORIGIN,
        json={"revision": 0, "mutation_id": str(uuid4()), "progress": progress},
    )
    assert saved.status_code == 200, saved.text
    path = BASE + "/practice/" + draft["attempt_id"] + "/submit"
    result = post(c, path, {"revision": 1})
    assert post(c, path, {"revision": 1}) == result
    return result


def test_explicit_consent_wrong_account_replay_and_expiry(client):
    _, p, _, i, _, _ = setup(client)
    invitation = invite(client, i)
    with client.app.state.session_factory() as s:
        row = s.scalar(select(InstituteInvitation))
        assert row.code_hash != invitation["code"]
        assert s.scalar(select(InstituteMembership)).status == "invited"
    assert client.get(BASE + "/profiles/" + p["id"] + "/institute-work").json() == []
    student_cookie = client.cookies.get("assessment_student_session")
    register(client, "b@example.com")
    assert (
        client.post(
            BASE + "/institute-invitations/accept",
            headers=ORIGIN,
            json={"code": invitation["code"]},
        ).status_code
        == 404
    )
    client.cookies.set("assessment_student_session", student_cookie)
    post(client, BASE + "/institute-invitations/preview", {"code": invitation["code"]})
    post(client, BASE + "/institute-invitations/accept", {"code": invitation["code"]})
    assert (
        client.post(
            BASE + "/institute-invitations/accept",
            headers=ORIGIN,
            json={"code": invitation["code"]},
        ).status_code
        == 404
    )
    assert client.get(S + "/" + i["id"] + "/members").json()[0]["profile_name"] == "NEET"


def test_reject_expired_cancelled_invitation(client):
    _, _, _, i, _, _ = setup(client)
    code = invite(client, i)["code"]
    post(
        client, BASE + "/institute-invitations/preview", {"code": code}
    )  # preview/cancel never enrolls
    assert client.get(S + "/" + i["id"] + "/members").json() == []
    post(client, BASE + "/institute-invitations/reject", {"code": code})
    assert (
        client.post(
            BASE + "/institute-invitations/accept", headers=ORIGIN, json={"code": code}
        ).status_code
        == 404
    )
    code = invite(client, i)["code"]
    with client.app.state.session_factory() as s:
        row = s.scalar(select(InstituteInvitation).where(InstituteInvitation.status == "pending"))
        row.expires_at = client.app.state.clock() - timedelta(seconds=1)
        s.commit()
    assert (
        client.post(
            BASE + "/institute-invitations/accept", headers=ORIGIN, json={"code": code}
        ).status_code
        == 404
    )


def test_group_assignment_server_scoring_and_personal_privacy(client):
    _, p, other, i, _, pack = setup(client)
    m = join(client, i)
    a = assigned(client, i, m, pack, True)
    assert a["recipients"] == 1
    work = client.get(BASE + "/profiles/" + p["id"] + "/institute-work").json()
    assert len(work) == 1 and work[0]["version"] == 1
    assert client.get(BASE + "/profiles/" + other["id"] + "/institute-work").json() == []
    assert (
        client.post(
            BASE + "/profiles/" + other["id"] + "/practice/start",
            headers=ORIGIN,
            json={
                "attempt_id": str(uuid4()),
                "set_id": "biology-cell-practice-01",
                "institute_assignment_id": a["id"],
            },
        ).status_code
        == 404
    )
    result = complete(client, p, a)
    assert result["context"] == "institute" and result["institute_assignment_id"] == a["id"]
    post(
        client,
        BASE + "/profiles/" + p["id"] + "/library",
        {"set_id": "biology-cell-practice-01"},
        201,
    )
    personal = complete(client, p)
    assert personal["institute_assignment_id"] is None
    path = S + "/" + i["id"] + "/assignments/" + a["id"] + "/results"
    rows = client.get(path).json()
    assert len(rows) == 1 and len(rows[0]["attempts"]) == 1
    assert client.get(path + "/" + result["attempt_id"]).status_code == 200
    assert client.get(path + "/" + personal["attempt_id"]).status_code == 404
    assert client.get("/api/v1/admin/results").status_code == 403
    assert len(client.get(BASE + "/profiles/" + p["id"] + "/history").json()["items"]) == 2


def test_cross_institute_reads_writes_and_role_denial(client):
    _, p, _, i, y, pack = setup(client)
    m = join(client, i)
    a = assigned(client, i, m, pack, True)
    g = client.get(S + "/" + i["id"] + "/groups").json()[0]
    teacher(client, "y")
    for suffix in ("members", "groups", "assignments", "assignments/" + a["id"] + "/results"):
        assert client.get(S + "/" + i["id"] + "/" + suffix).status_code == 404
    assert (
        client.post(
            S + "/" + i["id"] + "/groups", headers=ORIGIN, json={"name": "Tamper"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            S + "/" + y["id"] + "/assignments",
            headers=ORIGIN,
            json={"title": "Bad", "pack_id": pack, "group_ids": [g["id"]]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            S + "/" + y["id"] + "/assignments",
            headers=ORIGIN,
            json={"title": "Bad", "pack_id": pack, "membership_ids": [m["membership_id"]]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            S + "/" + y["id"] + "/staff", headers=ORIGIN, json={"email": "x@teacher.test"}
        ).status_code
        == 404
    )
    assert client.post(S, headers=ORIGIN, json={"name": "Unauthorized"}).status_code == 403
    teacher(client, "x")
    assert client.get(S + "/" + y["id"] + "/members").status_code == 404
    with client.app.state.session_factory() as s:
        row = s.scalar(
            select(InstituteStaffMembership)
            .join(AdminUser)
            .where(AdminUser.email == "x@teacher.test")
        )
        row.status = "revoked"
        s.commit()
    assert client.get(S + "/" + i["id"] + "/members").status_code == 404


def test_removal_preserves_history_library_and_blocks_new_actions(client):
    _, p, _, i, _, pack = setup(client)
    m = join(client, i)
    a = assigned(client, i, m, pack)
    result = complete(client, p, a)
    post(
        client,
        BASE + "/profiles/" + p["id"] + "/library",
        {"set_id": "biology-cell-practice-01"},
        201,
    )
    draft = post(
        client,
        BASE + "/profiles/" + p["id"] + "/practice/start",
        {
            "attempt_id": str(uuid4()),
            "set_id": "biology-cell-practice-01",
            "institute_assignment_id": a["id"],
        },
        201,
    )
    assert (
        client.delete(BASE + "/institutes/" + m["membership_id"], headers=ORIGIN).status_code == 200
    )
    assert client.get(BASE + "/profiles/" + p["id"] + "/institute-work").json() == []
    assert client.get(BASE + "/history/" + result["attempt_id"]).status_code == 200
    assert client.get(BASE + "/practice/" + draft["attempt_id"]).status_code == 200
    assert (
        client.post(
            BASE + "/practice/" + draft["attempt_id"] + "/submit",
            headers=ORIGIN,
            json={"revision": 0},
        ).status_code
        == 404
    )
    assert client.get(S + "/" + i["id"] + "/assignments/" + a["id"] + "/results").json() == []
    assert (
        client.get(
            S + "/" + i["id"] + "/assignments/" + a["id"] + "/results/" + result["attempt_id"]
        ).status_code
        == 404
    )
    assert client.get(BASE + "/profiles/" + p["id"] + "/library").status_code == 200
    assert complete(client, p)["context"] == "personal"


def test_assignment_fixed_version_after_new_publication(client):
    _, p, _, i, _, pack = setup(client)
    m = join(client, i)
    a = assigned(client, i, m, pack)
    publish(client, version=2)
    base = BASE + "/profiles/" + p["id"] + "/practice"
    params = {"set_id": "biology-cell-practice-01", "institute_assignment_id": a["id"]}
    setup_info = client.get(base + "/setup", params=params).json()
    assert setup_info["version"] == 1
    assert setup_info["question_count"] == 20 and setup_info["facets"] == []
    assert client.post(base + "/start", headers=ORIGIN, json={
        **params, "attempt_id": str(uuid4()),
        "configuration": {"pack_version": 1, "question_count": 5},
    }).status_code == 422
    result = complete(client, p, a)
    assert result["version"] == 1
    assert client.get(BASE + "/profiles/" + p["id"] + "/institute-work").json()[0]["version"] == 1


def test_staff_revoke_and_multiple_institute_relationships(client):
    _, p, _, i, y, pack = setup(client)
    m = join(client, i)
    teacher(client, "y")
    second = join(client, y)
    assert len([m for m in client.get(BASE + "/institutes").json() if m["status"] == "active"]) == 2
    teacher(client, "x")
    assigned(client, i, m, pack)
    assert (
        client.delete(
            S + "/" + i["id"] + "/members/" + m["membership_id"], headers=ORIGIN
        ).status_code
        == 200
    )
    assert client.get(BASE + "/profiles/" + p["id"] + "/institute-work").json() == []
    with client.app.state.session_factory() as s:
        assert s.get(InstituteMembership, UUID(second["membership_id"])).status == "active"


def test_reenrollment_does_not_restore_old_recipients_or_teacher_history(client):
    _, p, _, i, _, pack = setup(client)
    m = join(client, i)
    a = assigned(client, i, m, pack)
    result = complete(client, p, a)
    assert client.delete(BASE + "/institutes/" + m["membership_id"], headers=ORIGIN).status_code == 200
    join(client, i)
    assert client.get(BASE + "/profiles/" + p["id"] + "/institute-work").json() == []
    path = S + "/" + i["id"] + "/assignments/" + a["id"] + "/results"
    assert client.get(path).json() == []
    assert client.get(path + "/" + result["attempt_id"]).status_code == 404
    assert client.get(BASE + "/history/" + result["attempt_id"]).status_code == 200


def test_populated_institute_migration_refuses_destructive_downgrade(client):
    from alembic import command
    from alembic.config import Config
    setup(client)
    cfg = Config("backend/alembic.ini")
    cfg.attributes["database_url"] = client.app.state.settings.database_url
    if client.app.state.engine.dialect.name == "sqlite":
        command.stamp(cfg, "20261029_03")
    with pytest.raises(RuntimeError, match="Institute data"):
        command.downgrade(cfg, "20261029_02")
    assert len(client.get(S).json()) == 1


def test_analytics_enforces_owner_and_institute_scope(client):
    _, profile, other, institute, foreign, _ = setup(client)
    for p in (profile, other):
        response = client.get(BASE + "/profiles/" + p["id"] + "/analytics")
        assert response.status_code == 200
        assert response.json()["study_profile_id"] == p["id"]
        assert response.json()["recovery"] == []
    response = client.get(S + "/" + institute["id"] + "/analytics")
    assert response.status_code == 200
    assert response.json()["institute_id"] == institute["id"]
    assert response.json()["status"] == "available"
    assert response.json()["scope"] == "assigned_work_only"
    assert response.json()["totals"]["active_students"] == 0
    assert response.json()["totals"]["attempts"] == 0
    assert response.json()["totals"]["accuracy"] is None
    assert client.get(S + "/" + foreign["id"] + "/analytics").status_code == 404
    # No per-student/profile staff analytics surface exists, even within an institute.
    for p in (profile, other):
        assert client.get(S + "/" + institute["id"] + "/analytics/" + p["id"]).status_code == 404
    register(client, "b@example.com")
    for p in (profile, other):
        assert client.get(BASE + "/profiles/" + p["id"] + "/analytics").status_code == 404
    client.cookies.clear()
    assert client.get(BASE + "/profiles/" + profile["id"] + "/analytics").status_code == 401
    assert client.get(S + "/" + institute["id"] + "/analytics").status_code == 401


def test_institute_analytics_aggregates_assigned_web_and_device_attempts_only(client):
    from datetime import timedelta
    from uuid import UUID

    _, profile, _, institute, _, pack_id = setup(client)
    membership = join(client, institute)
    assignment = assigned(client, institute, membership, pack_id)

    complete(client, profile, assignment)
    post(client, BASE + "/profiles/" + profile["id"] + "/library",
         {"set_id": "biology-cell-practice-01"}, 201)
    complete(client, profile)  # Personal practice must not enter institute totals.

    now = client.app.state.clock()
    with client.app.state.session_factory() as session:
        pack = session.get(QuestionPack, pack_id)
        question_count = pack.question_count
        attempt = Attempt(
            device_attempt_id=uuid4(),
            payload_version=1,
            source="device",
            ownership_state="owned",
            profile_id="pi-local-profile",
            question_set_id=pack.set_id,
            question_set_version=pack.version,
            marking_correct=4,
            marking_wrong=-1,
            marking_skip=0,
            started_at=now - timedelta(minutes=2),
            completed_at=now,
            duration_ms=120_000,
            score=3,
            institute_assignment_id=UUID(assignment["id"]),
            study_profile_id=UUID(profile["id"]),
            payload_hash="a" * 64,
            created_at=now,
        )
        session.add(attempt)
        session.flush()
        session.add_all([
            AttemptResponse(
                attempt_id=attempt.id, device_response_id="response-correct",
                question_id="device-question-correct", selected_key="A", confidence="sure",
                is_correct=True, response_time_ms=60_000, marked_review=False,
                first_shown_at=now - timedelta(minutes=2), answered_at=now - timedelta(minutes=1),
            ),
            AttemptResponse(
                attempt_id=attempt.id, device_response_id="response-incorrect",
                question_id="device-question-incorrect", selected_key="B", confidence="guessing",
                is_correct=False, response_time_ms=60_000, marked_review=False,
                first_shown_at=now - timedelta(minutes=1), answered_at=now,
            ),
        ])
        session.commit()

    response = client.get(S + "/" + institute["id"] + "/analytics")
    assert response.status_code == 200, response.text
    analytics = response.json()
    assert analytics["totals"]["active_students"] == 1
    assert analytics["totals"]["assignments"] == 1
    assert analytics["totals"]["assigned_work"] == 1
    assert analytics["totals"]["completed_work"] == 1
    assert analytics["totals"]["attempts"] == 2
    assert analytics["totals"]["web_attempts"] == 1
    assert analytics["totals"]["device_attempts"] == 1
    assert analytics["totals"]["correct"] == 2
    assert analytics["totals"]["incorrect"] == 1
    assert analytics["totals"]["skipped"] == question_count * 2 - 3
    assert analytics["totals"]["accuracy"] == pytest.approx(2 / 3)
    assert analytics["totals"]["practice_time_ms"] >= 120_000
    assert analytics["totals"]["response_time_ms"] >= 120_000
    assert analytics["totals"]["average_response_time_ms"] > 0
    assert analytics["totals"]["confidence"]["sure"]["correct"] == 2
    assert analytics["totals"]["confidence"]["guessing"]["incorrect"] == 1
    [assignment_metrics] = analytics["assignments"]
    assert assignment_metrics["id"] == assignment["id"]
    assert assignment_metrics["completed_students"] == 1
    assert "study_profile_id" not in str(analytics)
    assert "profile_name" not in str(analytics)
