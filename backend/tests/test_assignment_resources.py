"""Phase 4 workflows use fresh SQLite and private temporary storage only."""

import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from backend.app.api.routes import learning
from backend.app.api.routes.institutes import AssignmentInput, assignment, device_catalog
from backend.app.db.models import (
    AdminUser,
    AssignmentRecipient,
    AssignmentSubmission,
    Institute,
    InstituteAssignment,
    InstituteGroup,
    InstituteGroupMember,
    InstituteMembership,
    InstituteStaffMembership,
    LearningResource,
    SourceAsset,
    StudyProfile,
    SubmissionRevision,
)
from backend.app.services import assignment_work as work
from backend.app.services import learning_resources as resources
from backend.app.services.import_jobs import cleanup_cancelled
from backend.app.services.institute_analytics import institute_analytics
from backend.app.services.institutes import recipient
from backend.tests.test_universal_imports import ctx as ctx
from backend.tests.test_universal_imports import new, processed


@pytest.fixture
def c(ctx):
    c = ctx
    user = AdminUser(email="teacher@test", password_hash="unused", role="teacher", active=True)
    outsider = AdminUser(email="other@test", password_hash="unused", role="teacher", active=True)
    c.session.add_all([user, outsider])
    c.session.flush()
    institute = Institute(id=uuid4(), name="Institute", status="active", created_at=c.now, updated_at=c.now)
    c.session.add(institute)
    c.session.flush()
    c.session.add(InstituteStaffMembership(id=uuid4(), institute_id=institute.id,
        staff_user_id=user.id, role="teacher", status="active", created_at=c.now))
    member = InstituteMembership(id=uuid4(), institute_id=institute.id, student_account_id=c.a.id,
        study_profile_id=c.p.id, status="active", created_at=c.now, joined_at=c.now)
    c.session.add(member)
    c.session.flush()
    group = InstituteGroup(id=uuid4(), institute_id=institute.id, name="Class A", status="active", created_at=c.now)
    c.session.add(group)
    c.session.flush()
    c.session.add(InstituteGroupMember(group_id=group.id, membership_id=member.id))
    c.session.commit()
    c.user, c.outsider, c.institute, c.member, c.group = user, outsider, institute, member, group
    c.request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda:c.now, storage=c.storage)))
    return c


def source(c, *, staff=False, key=None, name="work.txt", data=b"My completed work"):
    return resources.store_source(c.session, c.storage, name, data, key or uuid4().hex, c.now,
                                 staff_id=c.user.id if staff else None, owner_id=None if staff else c.a.id)


def resource(c, **kwargs):
    body = learning.ResourceInput(title="Physics notes", profile_ids=[c.p.id],
        asset_ids=[source(c).id], metadata={"subject":"Physics"}, **kwargs)
    return resources.save_resource(c.session, c.a.id, body, c.now)


def assign(c, **kwargs):
    payload = dict(title="Worksheet", assignment_type="file_submission",
                   membership_ids=[c.member.id], group_ids=[c.group.id])
    payload.update(kwargs)
    result = assignment(c.institute.id, AssignmentInput(**payload), c.request, c.session, c.user)
    return c.session.get(InstituteAssignment, result["id"])


def save(c, a, *, revision=1, response="My solution", assets=None, resource_ids=None):
    return work.save_draft(c.session, c.a.id, c.p.id, a.id,
        learning.SaveSubmission(revision=revision, draft=learning.SubmissionDraft(
            text=response, asset_ids=assets or [], resource_ids=resource_ids or [])), c.now)


def submit(c, a, s, key="submit-request-1", now=None):
    return work.submit(c.session, c.a.id, c.p.id, a.id,
                       learning.Submit(revision=s.revision, request_key=key), now or c.now)


def test_resource_upload_retry_metadata_profiles_archive_restore_download(c):
    file = source(c, key="stable-file-key")
    assert source(c, key="stable-file-key").id == file.id
    with pytest.raises(HTTPException) as error:
        source(c, key="stable-file-key", data=b"different")
    assert error.value.status_code == 409
    created = resources.save_resource(c.session, c.a.id, learning.ResourceInput(
        title="Original", asset_ids=[file.id], profile_ids=[c.p.id, c.p2.id]), c.now)
    row = resources.resource_for(c.session, c.a.id, UUID(created["id"]))
    edited = resources.save_resource(c.session, c.a.id, learning.ResourceInput(
        title="Renamed", description="Revision materials", asset_ids=[file.id], revision=1,
        profile_ids=[c.p.id, c.p2.id], metadata={"subject":"Physics", "chapter":"Motion"}), c.now, row)
    assert edited["title"] == "Renamed" and len(edited["profile_ids"]) == 2
    assert resources.list_resources(c.session, c.a.id, profile_id=c.p2.id)["items"][0]["id"] == created["id"]
    assert resources.list_resources(c.session, c.a.id, subject="Physics")["items"]
    for status in ("archived", "active"):
        resources.save_resource(c.session, c.a.id, learning.ResourceInput(title=row.title,
            asset_ids=[file.id], profile_ids=[c.p.id], status=status, revision=row.revision), c.now, row)
        assert resources.list_resources(c.session, c.a.id, status=status)["items"]
    response = learning.resource_download(row.id, file.id, c.request, c.session, c.a)
    assert response.body == b"My completed work" and response.headers["cache-control"] == "no-store"
    with pytest.raises(HTTPException):
        learning.resource_download(row.id, file.id, c.request, c.session, c.b)
    assert c.session.scalar(select(func.count()).select_from(SourceAsset)) == 1


def test_duplicate_resource_references_and_collections(c):
    file = source(c)
    rows = [resources.save_resource(c.session, c.a.id, learning.ResourceInput(title=title,
        asset_ids=[file.id]), c.now) for title in ("Resource one", "Resource two")]
    assert c.session.scalar(select(func.count()).select_from(SourceAsset)) == 1
    coll = learning.create_collection(learning.CollectionInput(name="Revision"), c.request, c.session, c.a)
    cid, rid = UUID(coll["id"]), UUID(rows[0]["id"])
    learning.collect(cid, rid, c.session, c.a)
    learning.collect(cid, rid, c.session, c.a)
    assert len(resources.list_resources(c.session, c.a.id, collection_id=cid)["items"]) == 1
    with pytest.raises(HTTPException):
        learning.collect(cid, rid, c.session, c.b)
    learning.uncollect(cid, rid, c.session, c.a)
    assert resources.list_resources(c.session, c.a.id, collection_id=cid)["items"] == []


def test_resource_creation_key_prevents_lost_response_duplicates(c):
    body = learning.ResourceInput(title="Retry notes", notes="Retained", request_key="stable-resource-key")
    first = resources.save_resource(c.session, c.a.id, body, c.now)
    again = resources.save_resource(c.session, c.a.id, body, c.now)
    assert first["id"] == again["id"]
    with pytest.raises(HTTPException, match="different content"):
        resources.save_resource(c.session, c.a.id, body.model_copy(update={"title":"Different"}), c.now)


def test_resource_foreign_profile_and_file_denied(c):
    foreign = StudyProfile(id=uuid4(), account_id=c.b.id, name="Other", exam_context="IAT", status="active", created_at=c.now, updated_at=c.now)
    c.session.add(foreign)
    c.session.commit()
    with pytest.raises(HTTPException):
        resources.save_resource(c.session, c.a.id, learning.ResourceInput(title="No", notes="text", profile_ids=[foreign.id]), c.now)
    file = source(c, staff=True)
    with pytest.raises(HTTPException):
        resources.source_for(c.session, file.id)
    with pytest.raises(HTTPException):
        resources.save_resource(c.session, c.a.id, learning.ResourceInput(title="No", asset_ids=[file.id]), c.now)


def test_task_lifecycle_profile_scope_and_completion_time(c):
    body = learning.TaskInput(title="Revise", study_profile_id=c.p.id)
    row = learning.save_task(c.session, c.a, body, c.now)
    task_id = row["id"]
    for state in ("in_progress", "completed", "archived"):
        row = learning.save_task(c.session, c.a, learning.TaskInput(title="Revise", study_profile_id=c.p.id,
            revision=row["revision"], status=state), c.now, task_id)
        assert row["status"] == state
        if state == "completed":
            assert row["completed_at"] == c.now
    assert learning.tasks(c.session, c.a, profile_id=c.p2.id, status=None, offset=0, limit=20)["items"] == []
    with pytest.raises(HTTPException):
        learning.save_task(c.session, c.b, body, c.now, task_id)


def test_typed_assignment_group_snapshot_draft_publication_and_scope(c):
    attachment = source(c, staff=True)
    a = assign(c, asset_ids=[attachment.id], publish=False)
    assert c.session.scalar(select(func.count()).select_from(AssignmentRecipient)) == 1
    assert work.student_work(c.session, c.a.id, c.p.id, c.now)["items"] == []
    learning.publish_assignment(c.institute.id, a.id, c.session, c.user)
    detail = learning.assignment_detail(c.p.id, a.id, c.request, c.session, c.a)
    assert detail["assignment_type"] == "file_submission" and detail["files"][0]["id"] == str(attachment.id)
    with pytest.raises(HTTPException):
        work.student_assignment(c.session, c.b.id, c.p.id, a.id, c.now)
    with pytest.raises(HTTPException):
        work.staff_assignment(c.session, c.outsider, c.institute.id, a.id)
    assert not detail["pi_compatible"]
    with pytest.raises(HTTPException):
        recipient(c.session, c.p.id, a.id, c.now)
    assert institute_analytics(c.session, c.institute.id)["totals"]["assignments"] == 0


def test_file_submission_revision_feedback_and_resubmission(c):
    a = assign(c, max_score=10)
    file = source(c)
    s = save(c, a, assets=[file.id])
    first = submit(c, a, s)
    assert first.latest_number == 1
    submit(c, a, s)  # Identical retry does not create another revision.
    assert c.session.scalar(select(func.count()).select_from(SubmissionRevision)) == 1
    revision = work.submission_view(c.session, s)["revisions"][0]
    feedback = learning.Review(revision_id=UUID(revision["id"]), request_key="review-request-1", action="returned", notes="Explain the last step")
    work.review(c.session, c.user, c.institute.id, a.id, s.id, feedback, c.now)
    work.review(c.session, c.user, c.institute.id, a.id, s.id, feedback, c.now)
    s = save(c, a, revision=s.revision, response="Corrected solution", assets=[file.id])
    submit(c, a, s, key="submit-request-2")
    view = work.submission_view(c.session, s)
    assert len(view["revisions"]) == 2 and view["revisions"][1]["text"] == "My solution"
    assert view["revisions"][1]["feedback"][0]["notes"] == "Explain the last step"
    work.review(c.session, c.user, c.institute.id, a.id, s.id, learning.Review(
        revision_id=UUID(view["revisions"][0]["id"]), request_key="review-request-2", action="reviewed", notes="Good", score=9), c.now)
    assert s.status == "reviewed" and "draft" not in work.submission_view(c.session, s, staff=True)


@pytest.mark.parametrize("accept_late", [False, True])
def test_explicit_late_policy(c, accept_late):
    a = assign(c, assignment_type="written_response", accept_late=accept_late,
               available_from=c.now-timedelta(days=2), due_at=c.now-timedelta(days=1))
    s = save(c, a)
    if accept_late:
        submit(c, a, s)
        assert s.status == "late" and work.submission_view(c.session, s)["revisions"][0]["late"]
    else:
        with pytest.raises(HTTPException, match="deadline"):
            submit(c, a, s)
        assert c.session.scalar(select(func.count()).select_from(SubmissionRevision)) == 0


def test_submit_requirements_and_optional_rubric(c):
    a = assign(c)
    s = save(c, a)
    with pytest.raises(HTTPException, match="at least one file"):
        submit(c, a, s)
    s = save(c, a, revision=s.revision, assets=[source(c).id])
    submit(c, a, s)
    rev = work.submission_view(c.session, s)["revisions"][0]
    with pytest.raises(HTTPException, match="Scores require"):
        work.review(c.session, c.user, c.institute.id, a.id, s.id, learning.Review(
            revision_id=UUID(rev["id"]), request_key="review-with-score", action="reviewed", score=2), c.now)
    with pytest.raises(HTTPException):
        save(c, a, revision=s.revision, response="Change already submitted content")


def test_explicit_resource_sharing_is_snapshot_not_library_access(c):
    r = resource(c, notes="Private work to share")
    row = resources.resource_for(c.session, c.a.id, UUID(r["id"]))
    a = assign(c)
    s = save(c, a, resource_ids=[row.id])
    submit(c, a, s)
    row.title, row.data = "Changed personal title", {"questions":[],"notes":"Changed"}
    c.session.commit()
    shared = work.submission_view(c.session, s, staff=True)
    assert shared["revisions"][0]["shared_resources"][0]["title"] == "Physics notes"
    asset_id = UUID(shared["revisions"][0]["files"][0]["id"])
    assert learning.teacher_submission_file(c.institute.id, a.id, s.id, asset_id, c.request, c.session, c.user).body
    with pytest.raises(HTTPException):
        resources.source_for(c.session, asset_id, staff_id=c.user.id)
    with pytest.raises(HTTPException):
        learning.teacher_submission_file(c.institute.id, a.id, s.id, source(c).id, c.request, c.session, c.user)


def test_revocation_retains_student_evidence_but_stops_staff_and_new_work(c):
    a = assign(c)
    s = save(c, a, assets=[source(c).id])
    submit(c, a, s)
    c.member.status, c.member.left_at = "left", c.now
    c.session.commit()
    assert learning.historical_submission(s.id, c.session, c.a, revision_offset=0, revision_limit=10)["revisions"]
    with pytest.raises(HTTPException):
        work.staff_submission(c.session, c.user, c.institute.id, a.id, s.id)
    with pytest.raises(HTTPException):
        save(c, a, revision=s.revision)
    c.member.status, c.member.joined_at = "active", c.now + timedelta(seconds=1)
    c.session.commit()
    with pytest.raises(HTTPException):
        work.staff_submission(c.session, c.user, c.institute.id, a.id, s.id)


def test_storage_integrity_and_safe_uploads(c):
    with pytest.raises(HTTPException):
        source(c, name="../escape.txt")
    with pytest.raises(HTTPException):
        source(c, name="bad.pdf", data=b"%PDF-corrupt")
    with pytest.raises(HTTPException):
        source(c, name="bad.txt", data=b"a\x00b")
    r = resource(c)
    file = resources.resource_sources(c.session, resources.resource_for(c.session, c.a.id, UUID(r["id"])))[0]
    c.storage.put(file.storage_key, b"tampered")
    with pytest.raises(HTTPException) as error:
        learning.resource_download(UUID(r["id"]), file.id, c.request, c.session, c.a)
    assert error.value.status_code == 503


def test_submission_revision_history_is_paged(c):
    a = assign(c, assignment_type="written_response")
    s = save(c, a)
    submit(c, a, s)
    for number in range(2, 13):
        c.session.add(SubmissionRevision(id=uuid4(), submission_id=s.id, number=number,
            request_key=f"page-key-{number}", content_sha256="a"*64, response_text=f"Revision {number}",
            resource_snapshots=[], late=False, submitted_at=c.now))
    s.latest_number = 12
    c.session.commit()
    page = work.submission_view(c.session, s, staff=True)
    assert len(page["revisions"]) == 10 and page["next_revision_offset"] == 10
    older = work.submission_view(c.session, s, staff=True, revision_offset=10)
    assert len(older["revisions"]) == 2 and older["next_revision_offset"] is None
    assert "draft" not in page


def test_cancelled_import_cleanup_respects_resource_references(c):
    from backend.app.db.models import ResourceAsset
    job = new(c)
    asset = c.session.scalar(select(SourceAsset).where(SourceAsset.job_id == job.id))
    r = resource(c)
    c.session.add(ResourceAsset(resource_id=UUID(r["id"]), asset_id=asset.id))
    job.status, job.updated_at = "cancelled", c.now-timedelta(days=8)
    c.session.commit()
    assert cleanup_cancelled(c.session, c.storage, c.now) == 0
    assert c.storage.get(asset.storage_key)


def test_resource_conversion_reuses_review_and_requires_answer_verification(c):
    from backend.app.services.import_jobs import publish_job
    job = processed(c)
    publish_job(c.session, c.storage, job, c.now, resource=True)
    r = c.session.scalar(select(LearningResource).where(LearningResource.job_id == job.id))
    converted = resources.convert_resource(c.session, c.a.id, r, "convert-resource-key", c.now)
    assert resources.convert_resource(c.session, c.a.id, r, "convert-resource-key", c.now).id == converted.id
    assert not any(q["reviewed"] for q in converted.draft["questions"])
    with pytest.raises(HTTPException):
        publish_job(c.session, c.storage, converted, c.now)


def test_existing_online_assessment_web_and_pi_contract(c):
    from pathlib import Path

    from backend.app.api.dependencies import AuthenticatedDevice
    from backend.app.api.routes.institutes import download
    from backend.app.api.routes.practice import Start, start
    from backend.app.api.routes.uploads import save_pack
    from backend.tests.test_universal_imports import qr_context

    pack = save_pack(c.session, c.storage, json.loads(Path('content/sample_biology.json').read_text()), c.now)
    c.session.commit()
    a = assign(c, assignment_type="online_assessment", pack_id=pack.id)
    assign(c)
    qr = qr_context(c)
    actor = AuthenticatedDevice(database_id=qr.device.id, device_id=str(qr.device.device_id))
    catalog = device_catalog(qr.link.id, "test-local", c.request, c.session, actor)
    assert [entry["assignment_id"] for entry in catalog["packs"]] == [a.id]
    assert catalog["packs"][0]["sha256"] == pack.sha256
    assert download(qr.link.id, a.id, "test-local", c.request, c.session, actor).body == c.storage.get(pack.storage_path)
    response = start(c.p.id, Start(attempt_id=uuid4(), set_id=pack.set_id, institute_assignment_id=a.id), c.request, c.session, c.a)
    assert response["set_id"] == pack.set_id
    assert institute_analytics(c.session, c.institute.id)["totals"]["assignments"] == 1
    assert c.session.scalar(select(func.count()).select_from(AssignmentSubmission)) == 0


def test_resource_and_submission_list_pagination_and_query_counts(c):
    from sqlalchemy import event
    a = assign(c)
    save(c, a, assets=[source(c).id])
    calls = []
    def capture(*args):
        calls.append(args[2])
    event.listen(c.engine, "before_cursor_execute", capture)
    try:
        page = learning.teaching_assignments(c.institute.id, c.session, c.user, offset=0, limit=1)
        assert len(page["items"]) == 1 and page["items"][0]["submission_counts"]["draft"] == 1
        assert len(calls) <= 4
        calls.clear()
        queue = work.teacher_queue(c.session, c.user, c.institute.id, a.id, limit=1)
        assert queue["items"][0]["status"] == "draft" and len(calls) <= 4
        assert queue["items"][0]["submitted_at"] is None
    finally:
        event.remove(c.engine, "before_cursor_execute", capture)


def test_real_http_resource_and_submission_boundary(c):
    import asyncio
    import subprocess
    import sys

    import httpx

    from backend.app.config import Settings
    from backend.app.main import create_app
    from backend.app.services.student_auth import current_student

    try:
        subprocess.run([sys.executable, "-c", "import asyncio; asyncio.run(asyncio.sleep(0))"],
                       timeout=5, check=True, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pytest.fail("HTTP prerequisite blocked: Python event-loop initialization failed or timed out")
    app = create_app(Settings(database_url=str(c.engine.url), content_storage_path=c.tmp/'private'))
    app.dependency_overrides[current_student] = lambda:c.a
    a = assign(c, assignment_type="written_response")
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post('/api/v1/student/resources', json={"title":"Notes", "notes":"Private"})
            assert response.status_code == 201, response.text
            rid = response.json()['id']
            response = await client.put(f'/api/v1/student/profiles/{c.p.id}/work/{a.id}/submission', json={"revision":1,"draft":{"text":"My solution"}})
            assert response.status_code == 200, response.text
            response = await client.post(f'/api/v1/student/profiles/{c.p.id}/work/{a.id}/submission/submit', json={"revision":response.json()['revision'],"request_key":"http-submit-key"})
            assert response.status_code == 200, response.text
            app.dependency_overrides[current_student] = lambda:c.b
            assert (await client.get('/api/v1/student/resources/'+rid)).status_code == 404
    try:
        asyncio.run(asyncio.wait_for(scenario(), timeout=25))
    finally:
        app.state.engine.dispose()
