from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.models import (
    AdminUser,
    AssignmentRecipient,
    Attempt,
    AttemptResponse,
    Base,
    Institute,
    InstituteAssignment,
    InstituteMembership,
    QuestionPack,
    StudentAccount,
    StudyProfile,
)
from backend.app.services.institute_analytics import institute_analytics
from backend.app.services.practice import history_view


def test_analytics_aggregates_assigned_device_evidence_and_excludes_personal_work():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    account_id, profile_id, institute_id = uuid4(), uuid4(), uuid4()
    membership_id, assignment_id = uuid4(), uuid4()
    with Session(engine) as session:
        session.add_all([
            StudentAccount(
                id=account_id, email="learner@example.test", display_name="Learner",
                status="active", created_at=now, updated_at=now,
            ),
            AdminUser(email="teacher@example.test", role="teacher", active=True,
                      password_hash="test"),
            Institute(id=institute_id, name="Academy", status="active",
                      created_at=now, updated_at=now),
            StudyProfile(id=profile_id, account_id=account_id, name="NEET",
                         exam_context="NEET", status="active", created_at=now, updated_at=now),
            QuestionPack(
                id=1, set_id="biology-cells", version=3, title="Cell Biology",
                subject="Biology", chapter="Cells", schema_version=1, question_count=4,
                sha256="a" * 64, size_bytes=1024, storage_path="packs/cells.json",
                is_active=True, published_at=now, created_at=now,
            ),
        ])
        session.flush()
        staff_id = session.query(AdminUser.id).filter_by(email="teacher@example.test").scalar()
        session.add_all([
            InstituteMembership(
                id=membership_id, institute_id=institute_id, student_account_id=account_id,
                study_profile_id=profile_id, status="active", created_at=now,
                joined_at=now - timedelta(days=1),
            ),
            InstituteAssignment(
                id=assignment_id, institute_id=institute_id, created_by_staff_id=staff_id,
                pack_id=1, title="Cells Quiz", instructions="Complete offline",
                available_from=now - timedelta(days=1), due_at=None, status="active",
                created_at=now - timedelta(days=1),
            ),
        ])
        session.flush()
        session.add(AssignmentRecipient(
            assignment_id=assignment_id, membership_id=membership_id,
            study_profile_id=profile_id, created_at=now - timedelta(days=1),
        ))
        assigned_attempt = Attempt(
            device_attempt_id=uuid4(), payload_version=1, source="device",
            ownership_state="owned", profile_id="pi-profile", server_user_id=None,
            question_set_id="biology-cells", question_set_version=3,
            marking_correct=4, marking_wrong=-1, marking_skip=0,
            started_at=now - timedelta(minutes=3), completed_at=now,
            duration_ms=180_000, score=3, institute_assignment_id=assignment_id,
            result_snapshot=None, payload_hash="b" * 64, created_at=now,
            study_profile_id=profile_id,
        )
        personal_attempt = Attempt(
            device_attempt_id=uuid4(), payload_version=1, source="device",
            ownership_state="owned", profile_id="pi-profile", server_user_id=None,
            question_set_id="biology-cells", question_set_version=3,
            marking_correct=4, marking_wrong=-1, marking_skip=0,
            started_at=now - timedelta(minutes=1), completed_at=now,
            duration_ms=60_000, score=4, institute_assignment_id=None,
            result_snapshot=None, payload_hash="c" * 64, created_at=now,
            study_profile_id=profile_id,
        )
        session.add_all([assigned_attempt, personal_attempt])
        session.flush()
        session.add_all([
            AttemptResponse(
                attempt_id=assigned_attempt.id, device_response_id="r1", question_id="q1",
                selected_key="A", confidence="sure", is_correct=True, response_time_ms=60_000,
                marked_review=False, first_shown_at=now - timedelta(minutes=3), answered_at=now,
            ),
            AttemptResponse(
                attempt_id=assigned_attempt.id, device_response_id="r2", question_id="q2",
                selected_key="B", confidence="guessing", is_correct=False, response_time_ms=30_000,
                marked_review=False, first_shown_at=now - timedelta(minutes=2), answered_at=now,
            ),
        ])
        session.flush()

        result = institute_analytics(session, institute_id)
        device_history = history_view(session, assigned_attempt)

    assert result["status"] == "available"
    assert result["scope"] == "assigned_work_only"
    assert result["totals"]["active_students"] == 1
    assert result["totals"]["assigned_work"] == 1
    assert result["totals"]["completed_work"] == 1
    assert result["totals"]["attempts"] == 1
    assert result["totals"]["device_attempts"] == 1
    assert result["totals"]["correct"] == 1
    assert result["totals"]["incorrect"] == 1
    assert result["totals"]["skipped"] == 2
    assert result["totals"]["accuracy"] == 0.5
    assert result["totals"]["practice_time_ms"] == 180_000
    assert result["totals"]["response_time_ms"] == 90_000
    assert result["totals"]["average_response_time_ms"] == 45_000
    assert result["totals"]["confidence"]["sure"]["correct"] == 1
    assert result["totals"]["confidence"]["guessing"]["incorrect"] == 1
    assert device_history["result"]["answered"] == 2
    assert device_history["result"]["response_time_ms"] == 90_000
    assert device_history["result"]["average_response_time_ms"] == 45_000
    assert "study_profile_id" not in str(result)
    assert "profile_name" not in str(result)
    engine.dispose()
