import json
import secrets
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from backend.app.api.routes.practice import history, history_detail
from backend.app.api.routes.student import analytics
from backend.app.api.routes.uploads import save_pack
from backend.app.config import Settings
from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    Base,
    PracticeSession,
    ProfileContentDelivery,
    QuestionPack,
    StudentAccount,
    StudentLibraryPublication,
    StudentPasswordCredential,
    StudentSession,
    StudyProfile,
)
from backend.app.db.session import create_database_engine, create_session_factory
from backend.app.services.storage import LocalStorageBackend
from backend.app.services.student_auth import PasswordAuthentication
from backend.tools.seed_analytics_demo import (
    IST,
    Demo,
    SeedError,
    database_target,
    operation_transaction,
    published_catalog,
    run,
)
from shared.models import answers_match

AS_OF = date(2026, 11, 13)
DEMO = Demo(42)


def synthetic_question(question, subject, pack_number, position):
    value = 10 + 25 * pack_number + position
    if subject == "Biology":
        question["question_text"] += f" (practice set {pack_number + 1})"
        return
    if subject == "JEE Main Physics":
        stem, answer, topic = (
            f"A body moves at {value} m/s for 2 seconds. How far does it travel in metres?",
            2 * value, "Uniform motion",
        )
    elif subject == "JEE Main Chemistry":
        stem, answer, topic = (
            f"What mass in grams is present in {value} mol of a substance with molar mass 10 g/mol?",
            10 * value, "Molar mass",
        )
    else:
        stem, answer, topic = (
            f"Solve for x in 2x + 3 = {2 * value + 3}.", value, "Linear equations",
        )
    question.update(question_text=stem, topic=topic, explanation=f"The answer is {answer}.")
    if position % 4 == 0:
        question.update(options=[], correct_key=str(answer))
    else:
        distractors = iter((answer - 2, answer + 1, answer + 3))
        for option in question["options"]:
            option["text"] = str(answer if option["key"] == question["correct_key"]
                                 else next(distractors))


@pytest.fixture
def catalog(tmp_path):
    now = datetime(2026, 11, 13, tzinfo=UTC)
    engine = create_database_engine(f"sqlite:///{(tmp_path / 'demo.db').as_posix()}")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    storage = LocalStorageBackend(tmp_path / "content")
    template = Path("content/sample_biology.json").read_text(encoding="utf-8")
    with factory.begin() as session:
        for subject, count, prefix in (
            ("JEE Main Physics", 20, "jee-main-physics"),
            ("JEE Main Chemistry", 19, "jee-main-chemistry"),
            ("JEE Main Mathematics", 18, "jee-main-mathematics"),
            ("Biology", 12, "iat-biology"),
        ):
            for i in range(3):
                content = json.loads(template)
                content["schema_version"] = 2
                content["set"].update(
                    id=f"{prefix}-{i}", title=f"{subject} practice {i}", subject=subject,
                    chapter={
                        "JEE Main Physics": "Kinematics",
                        "JEE Main Chemistry": "Some Basic Concepts of Chemistry",
                        "JEE Main Mathematics": "Algebra",
                        "Biology": "Cell: The Unit of Life",
                    }[subject],
                )
                content["questions"] = content["questions"][:count]
                for j, question in enumerate(content["questions"]):
                    question["difficulty"] = j % 5 + 1
                    synthetic_question(question, subject, i, j)
                pack = save_pack(session, storage, content, now)
                session.add(StudentLibraryPublication(
                    pack_id=pack.id, enabled=i != 2, updated_at=now,
                ))
    try:
        yield SimpleNamespace(session_factory=factory, storage=storage, clock=lambda: now)
    finally:
        engine.dispose()


def operation(catalog, action, *, password=None, as_of=AS_OF):
    with operation_transaction(catalog.session_factory, "sqlite", action, DEMO) as session:
        return run(session, DEMO, as_of, action=action, storage=catalog.storage, password=password)


def test_dry_run_is_deterministic_and_read_only(catalog):
    with operation_transaction(catalog.session_factory, "sqlite", "dry_run", DEMO) as session:
        assert session.scalar(text("PRAGMA query_only")) == 1
        first = run(session, DEMO, AS_OF, action="dry_run", storage=catalog.storage)
    second = operation(catalog, "dry_run")
    assert second == first
    assert first["assessments"] == 60 and 800 <= first["responses"] <= 1200
    assert all(first[key] > 0 for key in ("correct", "wrong", "skipped", "not_sure"))
    assert first["subjects"] == dict.fromkeys(("Physics", "Chemistry", "Mathematics", "Biology"), 15)
    assert first["first_practice_day"] == (AS_OF - timedelta(days=90)).isoformat()
    assert first["last_practice_day"] == (AS_OF - timedelta(days=1)).isoformat()
    with catalog.session_factory() as session:
        assert session.scalar(text("PRAGMA query_only")) == 0
        for model in (StudentAccount, StudyProfile, PracticeSession, Attempt, AttemptResponse):
            assert session.scalar(select(func.count()).select_from(model)) == 0
        assert all(len(packs) == 2 for packs in published_catalog(session).values())


def test_seed_auth_history_reviews_recovery_and_removal(catalog):
    factory = catalog.session_factory
    now = catalog.clock()
    real_id, real_profile_id = uuid4(), uuid4()
    with factory.begin() as session:
        session.add(StudentAccount(id=real_id, email="unrelated@example.test", display_name="Student",
                                   created_at=now, updated_at=now))
        session.flush()
        session.add(StudyProfile(id=real_profile_id, account_id=real_id, name="Student",
                                 exam_context="IAT", created_at=now, updated_at=now))
    password = secrets.token_urlsafe(32)
    preview = operation(catalog, "dry_run")
    applied = operation(catalog, "apply", password=lambda: password)
    assert applied == {**preview, "status": "created"}
    assert operation(catalog, "apply", as_of=AS_OF + timedelta(days=2)) == {
        **applied, "status": "already_seeded",
    }
    assert operation(catalog, "dry_run") == {**applied, "status": "already_seeded"}
    with factory.begin() as session:
        credential = session.get(StudentPasswordCredential, DEMO.account_id)
        assert password not in credential.password_hash
        auth = PasswordAuthentication()
        assert auth.authenticate(session, DEMO.email, password + "wrong", "") is None
        account = auth.authenticate(session, DEMO.email, password, "")
        assert account.id == DEMO.account_id
        profiles = session.scalars(select(StudyProfile).where(StudyProfile.account_id == account.id))
        assert [profile.id for profile in profiles] == [DEMO.profile_id]
        unrelated = session.get(StudentAccount, real_id)
        for query in (
            lambda: history(DEMO.profile_id, session, unrelated, offset=0, limit=20),
            lambda: history_detail(DEMO.attempt_ids[0], session, unrelated),
            lambda: history(real_profile_id, session, account, offset=0, limit=20),
        ):
            with pytest.raises(HTTPException) as denied:
                query()
            assert denied.value.status_code == 404
        recent = history(DEMO.profile_id, session, account, offset=0, limit=20)
        assert recent["next_offset"] == 20
        all_items = history(DEMO.profile_id, session, account, offset=0, limit=100)["items"]
        assert recent["items"] == all_items[:20]
        assert len({item["attempt_id"] for item in all_items}) == 60
        assert len({item["set_id"] for item in all_items}) < 60
        assert history(DEMO.profile_id, session, account, source="device",
                       offset=0, limit=100)["items"] == []
        detail = history_detail(all_items[0]["attempt_id"], session, account)
        request = SimpleNamespace(app=SimpleNamespace(state=catalog))
        recovery_view = analytics(DEMO.profile_id, request, session, account)
        assert recovery_view["study_profile_id"] == DEMO.profile_id
        recovery = recovery_view["recovery"]
        session.add(StudentSession(token_hash="demo-session-test", account_id=account.id,
                                   expires_at=now + timedelta(hours=1)))
    totals = Counter()
    trend = Counter()
    durations = set()
    for item in all_items:
        result = item["result"]
        assert item["status"] == "completed" and item["content_origin"] == "published"
        assert item["source"] == "web" and result["scoring"] == "server"
        assert result["answered"] == result["correct"] + result["wrong"]
        assert result["accuracy"] == pytest.approx(result["correct"] / max(1, result["answered"]))
        assert result["score"] == result["correct"] * 4 - result["wrong"]
        assert sum(bucket["total"] for bucket in result["confidence"].values()) == result["answered"]
        assert sum(bucket["correct"] for bucket in result["confidence"].values()) == result["correct"]
        for key in ("correct", "wrong", "skipped"):
            totals[key] += result[key]
        started = item["started_at"]
        completed = item["completed_at"]
        assert completed - started == timedelta(milliseconds=result["duration_ms"])
        durations.add(result["duration_ms"])
        month = (started.astimezone(IST).date() - (AS_OF - timedelta(days=90))).days // 30
        trend[item["subject"], month, "correct"] += result["correct"]
        trend[item["subject"], month, "answered"] += result["answered"]
    assert all(totals[key] == applied[key] for key in totals)
    assert len(durations) > 50

    def accuracy(subject, month):
        return trend[subject, month, "correct"] / trend[subject, month, "answered"]

    assert accuracy("JEE Main Physics", 2) > accuracy("JEE Main Physics", 0) + 0.15
    assert accuracy("JEE Main Chemistry", 2) < accuracy("JEE Main Chemistry", 0) - 0.15
    assert detail["result"] == all_items[0]["result"]
    answered = [answer for answer in detail["review"] if answer["selected_key"] is not None]
    assert detail["result"]["response_time_ms"] == sum(a["response_time_ms"] for a in answered)
    assert detail["result"]["average_response_time_ms"] == round(
        detail["result"]["response_time_ms"] / len(answered)
    )
    for answer in detail["review"]:
        selected = answer["selected_key"]
        assert answer["question_text"] and answer["correct_key"]
        assert answer["response_time_ms"] > 0
        assert answer["is_correct"] == (answers_match(answer["correct_key"], selected)
                                        if selected is not None else None)
        assert (answer["confidence"] is None) == (selected is None)
    assert recovery and all(c["pi_status"] is None and not c["can_send_to_pi"] for c in recovery)
    assert any(answer.confidence == "sure" and not answer.is_correct
               for concept in recovery for answer in concept["confidence_history"])

    with factory() as session:
        attempts = session.scalars(select(Attempt).where(
            Attempt.study_profile_id == DEMO.profile_id,
        ).order_by(Attempt.started_at)).all()
        assert len(attempts) == 60
        for attempt in attempts:
            assert attempt.device_id is None and attempt.authenticated_device_id is None
            cursor = attempt.started_at
            for response in sorted(attempt.responses, key=lambda item: item.first_shown_at):
                assert response.first_shown_at == cursor
                cursor += timedelta(milliseconds=response.response_time_ms)
                assert response.answered_at == (cursor if response.selected_key else None)
            assert cursor == attempt.completed_at
        assert session.scalar(select(func.count()).select_from(ProfileContentDelivery)) == 0
        assert session.scalar(select(func.count()).select_from(StudentSession).where(
            StudentSession.account_id == DEMO.account_id,
        )) == 1

    replacement = secrets.token_urlsafe(32)
    assert operation(catalog, "rotate_password", password=lambda: replacement)["status"] == (
        "password_rotated"
    )
    with factory() as session:
        auth = PasswordAuthentication()
        assert auth.authenticate(session, DEMO.email, password, "") is None
        assert auth.authenticate(session, DEMO.email, replacement, "").id == DEMO.account_id
        assert session.get(StudentSession, "demo-session-test") is None
    assert operation(catalog, "dry_run") == {**applied, "status": "already_seeded"}

    assert operation(catalog, "remove")["status"] == "removed"
    assert operation(catalog, "remove")["status"] == "absent"
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(QuestionPack)) == 12
        assert session.scalar(select(func.count()).select_from(AttemptResponse)) == 0
        assert session.scalar(select(func.count()).select_from(PracticeSession)) == 0
        assert session.get(StudentAccount, DEMO.account_id) is None
        assert session.get(StudentSession, "demo-session-test") is None
        assert session.get(StudentAccount, real_id) is not None


def test_collision_and_missing_content_refuse_all_writes(catalog):
    factory = catalog.session_factory
    now = catalog.clock()
    with factory.begin() as session:
        collision = StudentAccount(
            id=uuid4(), email=DEMO.email, display_name="Unrelated", created_at=now, updated_at=now,
        )
        session.add(collision)
    for action in ("dry_run", "apply", "remove"):
        with pytest.raises(SeedError, match="identity collision"):
            operation(catalog, action)
    with factory.begin() as session:
        assert session.get(StudentAccount, collision.id).display_name == "Unrelated"
        session.delete(session.get(StudentAccount, collision.id))
        packs = published_catalog(session)["Biology"]
        for pack in packs:
            session.get(StudentLibraryPublication, pack.id).enabled = False
    with pytest.raises(SeedError, match="Biology"):
        operation(catalog, "apply")
    with factory.begin() as session:
        assert session.get(StudentAccount, DEMO.account_id) is None
        publication = session.scalar(select(StudentLibraryPublication).join(
            QuestionPack, QuestionPack.id == StudentLibraryPublication.pack_id,
        ).where(QuestionPack.subject == "Biology"))
        publication.enabled = True
        pack = session.get(QuestionPack, publication.pack_id)
        data = catalog.storage.get(pack.storage_path)
        catalog.storage.put(pack.storage_path, data + b" ")
    with pytest.raises(SeedError, match="unavailable or invalid"):
        operation(catalog, "apply")


def test_failed_transaction_and_cleanup_preserve_additional_activity(catalog, monkeypatch):
    from backend.tools import seed_analytics_demo

    complete = seed_analytics_demo.complete_demo_practice

    def fail_after_first_result(session, row):
        complete(session, row)
        raise RuntimeError("Test failure after scoring")

    with monkeypatch.context() as patch:
        patch.setattr(seed_analytics_demo, "complete_demo_practice", fail_after_first_result)
        with pytest.raises(RuntimeError, match="after scoring"):
            operation(catalog, "apply", password=lambda: secrets.token_urlsafe(32))
    assert operation(catalog, "dry_run")["status"] == "dry_run"
    operation(catalog, "apply", password=lambda: secrets.token_urlsafe(32))
    factory = catalog.session_factory
    with factory.begin() as session:
        now = catalog.clock()
        session.add(StudyProfile(
            id=uuid4(), account_id=DEMO.account_id, name="Later profile", exam_context="IAT",
            status="active", created_at=now, updated_at=now,
        ))
    with pytest.raises(SeedError, match="additional student activity"):
        operation(catalog, "remove")
    assert operation(catalog, "dry_run")["status"] == "already_seeded"


def test_hosted_writes_are_gated_by_database_identity(tmp_path):
    ref = "zauazasjyylluogrxkjw"
    db = tmp_path / "demo.db"
    db.touch()
    local = Settings(database_url=f"sqlite:///{db.as_posix()}")
    assert database_target(local, "apply", None) == "sqlite"
    with pytest.raises(SeedError, match="requires the project"):
        database_target(local, "apply", ref)

    for host in (f"db.{ref}.supabase.co", "aws-0-ap-south-1.pooler.supabase.com"):
        # A development label must not bypass the hosted gate.
        url = f"postgresql://postgres.{ref}@{host}/postgres?sslmode=require"
        settings = Settings(database_url=url)
        assert database_target(settings, "dry_run", None) == ref
        assert database_target(settings, "apply", ref) == ref
        for action, confirmation in (
            ("apply", None), ("remove", "wrong"), ("rotate_password", None), ("dry_run", "wrong"),
        ):
            with pytest.raises(SeedError, match="confirm-project-ref"):
                database_target(settings, action, confirmation)
        with pytest.raises(SeedError, match="unambiguous"):
            database_target(Settings(database_url=url + "&host=elsewhere"), "apply", ref)

