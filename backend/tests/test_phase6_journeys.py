"""Connected service journeys; real HTTP/browser gates remain independently required."""

import json
from copy import deepcopy
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import event, func, select

from backend.app.api.routes import library, practice
from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import Attempt, AttemptResponse, ContentVersion, QuestionSet
from backend.app.services import import_jobs, knowledge
from backend.app.services.practice import history_view, history_views, owned_attempt_query
from backend.tests.test_universal_imports import ctx as ctx
from backend.tests.test_universal_imports import processed, reviewed


def test_private_import_practice_history_analytics_replay_and_saved_independence(ctx):
    c = ctx
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda: c.now, storage=c.storage)))
    job = processed(c)
    # The source explicitly records answer B. Unverified/invalid candidates cannot publish.
    assert job.draft["questions"][0]["correct_key"] == "B"
    with pytest.raises(HTTPException) as error:
        import_jobs.publish_job(c.session, c.storage, job, c.now)
    assert error.value.status_code == 422
    reviewed(c, job)
    import_jobs.publish_job(c.session, c.storage, job, c.now)
    set_id = job.result_set_id
    version = c.session.scalar(select(ContentVersion).where(ContentVersion.set_id == set_id))
    original = bytes(version.data)
    assert import_jobs.publish_job(c.session, c.storage, job, c.now).result_set_id == set_id
    library.save_to_collection(set_id, request, c.session, c.a)
    selection = library.add(c.p.id, library.SelectInput(set_id=set_id), request, c.session, c.a)
    assert library.detail(set_id, c.session, c.a, c.p2.id)["selection_id"] is None
    identity = uuid4()
    draft = practice.start(c.p.id, practice.Start(attempt_id=identity, set_id=set_id), request, c.session, c.a)
    progress = deepcopy(draft["progress"])
    progress["responses"][0].update(selected_key="B", confidence="sure", response_time_ms=1234)
    progress["phase"] = "submit_confirm"
    saved = practice.save(identity, practice.Save(revision=draft["revision"], mutation_id=uuid4(), progress=progress),
                          request, c.session, c.a)
    submit = practice.Submit(revision=saved["revision"])
    first = practice.submit(identity, submit, request, c.session, c.a)
    repeated = practice.submit(identity, submit, request, c.session, c.a)
    assert first == repeated
    assert first["result"]["score"] == 4 and first["result"]["correct"] == 1
    assert first["review"][0]["confidence"] == "sure"
    assert first["review"][0]["response_time_ms"] == 1234
    assert c.session.scalar(select(func.count()).select_from(Attempt)) == 1
    assert c.session.scalar(select(func.count()).select_from(AttemptResponse)) == 1
    history = practice.history(c.p.id, c.session, c.a, source=None, offset=0, limit=50)
    assert [str(item["attempt_id"]) for item in history["items"]] == [str(identity)]
    assert practice.history(c.p2.id, c.session, c.a, source=None, offset=0, limit=50)["items"] == []
    evidence = knowledge.knowledge_view(c.session, c.a, c.p.id, 20, 0, 12)
    assert evidence["overall"]["graded"] == 1
    assert evidence["overall"]["quadrants"]["confident_correct"] == 1
    library.remove(c.p.id, UUID(str(selection["id"])), request, c.session, c.a)
    assert library.detail(set_id, c.session, c.a, c.p.id)["saved"]
    assert practice.history_detail(identity, c.session, c.a)["result"] == first["result"]
    c.session.refresh(version)
    assert bytes(version.data) == original
    for action in (
        lambda: library.detail(set_id, c.session, c.b),
        lambda: practice.history_detail(identity, c.session, c.b),
        lambda: practice.history(c.p.id, c.session, c.b, source=None, offset=0, limit=50),
        lambda: import_jobs.job_for(c.session, c.b.id, job.id),
    ):
        with pytest.raises(HTTPException) as denied:
            action()
        assert denied.value.status_code == 404


def test_history_page_batches_pinned_private_content_and_preserves_summary_parity(ctx):
    c = ctx
    job = processed(c)
    reviewed(c, job)
    import_jobs.publish_job(c.session, c.storage, job, c.now)
    version = c.session.scalar(select(ContentVersion).where(ContentVersion.set_id == job.result_set_id))
    original = json.loads(version.data)
    question = original["questions"][0]
    for index in range(40):
        attempt = Attempt(device_attempt_id=uuid4(), study_profile_id=c.p.id, ownership_state="owned",
            source="device", payload_version=1, profile_id="synthetic-local",
            question_set_id=job.result_set_id, question_set_version=1,
            marking_correct=4, marking_wrong=-1, marking_skip=0, started_at=c.now,
            completed_at=c.now, duration_ms=100, score=4, payload_hash=f"{index:064x}", created_at=c.now)
        c.session.add(attempt)
        c.session.flush()
        c.session.add(AttemptResponse(attempt_id=attempt.id, device_response_id=f"synthetic-{index}",
            question_id=question["id"], selected_key="B", confidence="sure", is_correct=True,
            response_time_ms=100, marked_review=False))
    c.session.commit()
    newer = deepcopy(original)
    newer["set"].update(version=2, title="Changed latest title")
    newer["questions"][0]["correct_key"] = "A"
    save_pack(c.session, c.storage, newer, c.now, owner_id=c.a.id,
              existing=c.session.get(QuestionSet, job.result_set_id))
    c.session.commit()
    rows = c.session.scalars(owned_attempt_query(c.a).order_by(Attempt.id)).all()
    expected = [history_view(c.session, row) for row in rows]
    c.session.expunge_all()
    statements = []
    def record(_connection, _cursor, statement, _parameters, _context, _many):
        statements.append(statement)
    event.listen(c.engine, "before_cursor_execute", record)
    try:
        rows = c.session.scalars(owned_attempt_query(c.a).order_by(Attempt.id)).all()
        actual = history_views(c.session, c.a, rows)
    finally:
        event.remove(c.engine, "before_cursor_execute", record)
    assert actual == expected
    assert len(actual) == 40 and all(item["version"] == 1 for item in actual)
    assert all(item["title"] == original["set"]["title"] for item in actual)
    assert len(statements) <= 8, statements
    assert sum("content_versions.data" in statement for statement in statements) == 1
    assert history_views(c.session, c.b, []) == []
    with pytest.raises(HTTPException) as denied:
        history_views(c.session, c.b, rows)
    assert denied.value.status_code == 404
