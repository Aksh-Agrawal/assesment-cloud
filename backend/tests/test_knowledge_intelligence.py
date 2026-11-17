from datetime import UTC, datetime, timedelta, timezone
from json import loads
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.api.routes.practice import knowledge, knowledge_history
from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    Base,
    LibrarySelection,
    StudentAccount,
    StudentLibraryPublication,
    StudyProfile,
)
from backend.app.services.exam_strategy import CalibrationPolicy, break_even, simulate
from backend.app.services.knowledge import trend_points
from backend.app.services.recovery import ConfidenceAnswer, RecoveryPolicy, Signals
from backend.app.services.retention import Retention
from backend.app.services.storage import LocalStorageBackend
from shared.reliability import ReliabilityPolicy, summarize, topic_breakdowns

START = datetime(2026, 11, 5, 21, 30, tzinfo=UTC)


def row(attempt, question, level, outcome, *, set_id="pack", version=1, topic="Cells", time=1000):
    return {
        "attempt_id": str(attempt), "question_id": str(question), "response_id": f"{attempt}/{question}",
        "completed_at": (START + timedelta(minutes=attempt)).isoformat(), "source": "web",
        "version": version, "set_id": set_id, "subject": "Biology", "chapter": "Cell structure",
        "topic": topic, "confidence": level, "outcome": outcome, "difficulty": 1,
        "question_type": "multiple_choice", "response_time_ms": time, "marked_review": False,
    }


def test_knowledge_denominators_deduplication_and_pinned_questions():
    repeated = row(2, 2, "sure", "wrong", version=2)
    output = summarize([
        row(1, 1, "sure", "wrong"), repeated, repeated,
        row(2, 3, "sure", "correct"), row(2, 4, "guessing", "wrong"),
        row(2, 5, "not_sure", "correct"), row(2, 6, None, "correct", topic=None),
        row(2, 7, "sure", "skipped"), row(2, 8, "guessing", "ungraded"),
    ])
    overall = output["overall"]
    assert overall["quadrants"] == {
        "confident_correct": 1, "confident_wrong": 2, "uncertain_correct": 1, "uncertain_wrong": 1,
    }
    assert overall["graded"] == 6
    assert overall["rated"] == 5
    assert overall["unrated"] == overall["skipped"] == overall["ungraded"] == 1
    assert overall["coverage"] == 5 / 6
    assert overall["high_confidence_error_rate"] == 2 / 3
    assert overall["percentages"]["confident_wrong"] == 2 / 5
    assert overall["confidence"]["guessing"]["accuracy"] == 0
    assert overall["confidence"]["not_sure"]["accuracy"] == 1
    assert [item["rated"] for item in output["trend"]] == [1, 4]
    [topic] = output["topics"]
    assert topic["gap"] == "repeated" and topic["graded"] == 5
    assert topic["evidence"][0] == repeated
    assert sum(item["response_id"] == repeated["response_id"] for item in topic["evidence"]) == 1


def test_repeated_same_question_version_is_possible_gap_only():
    rows = [row(1, 1, "sure", "wrong"), row(2, 1, "sure", "wrong", version=2)]
    output = summarize(rows, ReliabilityPolicy(minimum_graded=2))
    assert output["overall"]["gap"] == "possible"
    assert output["overall"]["confident_mistake_attempts"] == 2
    assert summarize([])["overall"]["percentages"]["confident_wrong"] is None


def test_catalog_and_fallback_topic_identity():
    result = topic_breakdowns([
        row(1, 1, "sure", "wrong", topic=" CELLs "),
        row(2, 1, None, "correct"),
        row(2, 2, None, "skipped", topic=None),
    ], [
        {"subject": "Biology", "chapter": "Cell structure", "topic": "Cells"},
        {"subject": "Biology", "chapter": "Cell structure", "topic": "Organelles"},
    ])
    cells = result["biology", "cell structure", "cells"]
    assert cells["attempt_count"] == 2 and cells["accuracy"] == 0.5 and cells["unrated"] == 1
    assert result["biology", "cell structure", ""]["skipped"] == 1
    unassessed = result["biology", "cell structure", "organelles"]
    assert unassessed["attempt_count"] == 0 and unassessed["accuracy"] is None


def test_sparse_trend_uses_utc_observation_dates_and_the_right_denominators():
    late = {**row(1, 1, "sure", "wrong"), "completed_at": "2026-11-06T03:00:00+05:30"}
    recent = {**row(2, 1, None, "correct"), "completed_at": "2026-11-09T23:00:00Z"}
    skipped = {**row(3, 1, "sure", "skipped"), "completed_at": "2026-11-12T00:00:00Z"}
    view = trend_points([[late, late], [recent, skipped]], "7", subject="biology")
    assert view["timezone"] == "UTC"
    assert view["points"] == [
        {"date": "2026-11-05", "graded": 1, "sure": 1, "accuracy": 0, "high_confidence_error_rate": 1},
        {"date": "2026-11-09", "graded": 1, "sure": 0, "accuracy": 1, "high_confidence_error_rate": None},
    ]
    [month] = trend_points([[late, recent, skipped]], "all")["points"]
    assert (month["date"], month["graded"], month["accuracy"]) == ("2026-11-01", 2, 0.5)
    assert trend_points([[late]], "30", subject="other")["points"] == []


def test_knowledge_queries_use_published_topics_and_exact_profile_scope(tmp_path):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        learner, stranger = [
            StudentAccount(id=uuid4(), email=f"{name}@example.test", display_name=name,
                           created_at=START, updated_at=START)
            for name in ("Learner", "Stranger")
        ]
        active, other = [
            StudyProfile(id=uuid4(), account_id=learner.id, name=name, exam_context="IAT",
                         created_at=START, updated_at=START)
            for name in ("Active", "Other")
        ]
        session.add_all([learner, stranger, active, other])
        content = loads((Path(__file__).resolve().parents[2] / "content/sample_biology.json").read_text())
        pack = save_pack(session, LocalStorageBackend(tmp_path), content, START)
        session.add_all([
            StudentLibraryPublication(pack_id=pack.id, enabled=True, updated_at=START),
            LibrarySelection(id=uuid4(), student_account_id=learner.id, study_profile_id=active.id,
                             set_id=pack.set_id, status="active", created_at=START, updated_at=START),
        ])
        # Distinct repeat attempts are observations. The same question ID in each
        # one must survive aggregation across the query's 32-attempt boundaries.
        for index in range(34):
            owner = active if index < 33 else other
            completed = START - timedelta(days=index)
            attempt = Attempt(
                device_attempt_id=uuid4(), profile_id=str(owner.id), study_profile_id=owner.id,
                source="device", ownership_state="owned", payload_version=1,
                question_set_id=pack.set_id, question_set_version=pack.version,
                marking_correct=4, marking_wrong=-1, marking_skip=0,
                started_at=completed, completed_at=completed, duration_ms=0, score=-1,
                payload_hash="b" * 64, created_at=completed,
            )
            attempt.responses = [AttemptResponse(
                device_response_id=f"r-{index}", question_id=content["questions"][0]["id"],
                selected_key="B", confidence="sure", is_correct=False, response_time_ms=0, marked_review=False,
            )]
            session.add(attempt)
        session.commit()
        params = dict(window=5, offset=0, limit=12, view="map", subject=None, chapter=None, topic_id=None)
        view = knowledge(active.id, session, learner, **params)
        assert view["attempt_count"] == 5 and view["overall"]["rated"] == 5
        weak, *unassessed = view["topics"]
        assert weak["accuracy"] == 0 and weak["topic"] == "Cell Theory"
        assert unassessed and all(topic["accuracy"] is None for topic in unassessed)
        params.update(subject="biology", quadrant="confident_wrong")
        assert knowledge(active.id, session, learner, **params)["topics"] == [weak]
        assert knowledge(other.id, session, learner, **params)["overall"]["rated"] == 1
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda: START)))
        for period, count in (("7", 7), ("30", 30), ("all", 33)):
            trend = knowledge_history(active.id, request, session, learner, period, "biology", None, weak["id"])
            assert sum(point["graded"] for point in trend["points"]) == count
        assert trend == knowledge_history(active.id, request, session, learner, "all", None, None, None)
        for endpoint in (
            lambda: knowledge(active.id, session, stranger, **params),
            lambda: knowledge_history(active.id, request, session, stranger, "all", None, None, None),
        ):
            with pytest.raises(HTTPException) as error:
                endpoint()
            assert error.value.status_code == 404
    engine.dispose()


def test_recovery_ranking_and_minimum_evidence():
    low, high = Signals(), Signals()
    policy = RecoveryPolicy()
    for index in range(3):
        low.add(ConfidenceAnswer(uuid4(), str(index), START, "guessing", False, "web"),
                {"question_text": str(index)})
    assert low.reason(policy) == "foundational_practice"
    for index in range(2):
        high.add(ConfidenceAnswer(uuid4(), str(index), START, "sure", False, "device"),
                 {"question_text": str(index)})
    assert high.reason(policy) == "repeated_confident_mistakes"
    assert high.priority(1, 7, policy) > low.priority(0, 0, policy)
    assert Signals().reason(policy) is None


def test_retention_timezones_stages_replay_and_failure():
    state = Retention()
    state.begin(uuid4(), START)
    india = timezone(timedelta(hours=5, minutes=30))
    due = (START + timedelta(days=3)).astimezone(india)
    day_three = ConfidenceAnswer(uuid4(), "q3", due, "sure", True, "device")
    assert state.view(due - timedelta(seconds=1))["status"] == "upcoming"
    assert state.view(due)["status"] == "due"
    state.record("concept", day_three, due - timedelta(seconds=1), True)
    assert not state.history
    state.record("concept", day_three, due, True)
    assert state.day == 7
    state.record("concept", day_three, START + timedelta(days=7), True)
    assert len(state.history) == 1
    day_seven = ConfidenceAnswer(uuid4(), "q7", START + timedelta(days=7), "guessing", False, "web")
    state.record("concept", day_seven, day_seven.completed_at, False)
    assert state.view(day_seven.completed_at)["status"] == "reinforcement"
    assert [item["passed"] for item in state.history] == [True, False]
    state.begin(uuid4(), START + timedelta(days=10))
    assert state.day == 3 and len(state.history) == 2


def test_retained_only_after_all_three_delayed_checks():
    state = Retention()
    state.begin(uuid4(), START)
    for day in (3, 7, 21):
        assert state.day == day
        now = START + timedelta(days=day)
        answer = ConfidenceAnswer(uuid4(), str(day), now, "not_sure", True, "web")
        state.record("concept", answer, now, True)
    assert state.view(START + timedelta(days=28))["status"] == "retained"


def test_exam_strategy_held_out_calibration_marks_and_unknown_outcomes():
    scheme = {"correct": 4, "wrong": -1, "skip": 0}
    attempts = [{"attempt_id": str(index), "completed_at": row(index, 1, "sure", "correct")["completed_at"],
                 "marking": scheme} for index in (2, 1)]
    earlier = [row(1, index, "sure", "correct") for index in range(6)]
    target = [row(2, 0, "sure", "wrong", time=None), row(2, 1, "guessing", "correct"),
              row(2, 2, None, "skipped"), row(2, 3, None, "correct")]
    result = simulate(
        earlier + target, attempts[0], attempts,
        by_type={"multiple_choice": {"correct": 2, "wrong": 0, "skip": 0}},
        exceptions={"0": {"correct": 3, "wrong": -3, "skip": -1}}, budget_ms=60_000,
    )
    assert result["break_even"]["threshold"] == pytest.approx(0.2)
    assert break_even({"correct": 1, "wrong": 0, "skip": 0})["threshold"] == 0
    assert break_even({"correct": 4, "wrong": -1, "skip": -2})["rule"] == "always_attempt"
    assert break_even({"correct": 4, "wrong": -2, "skip": -1})["threshold"] == pytest.approx(1 / 6)
    assert result["modelled_questions"] == 1
    assert result["excluded"] == {"sparse": 1, "skipped": 1, "unrated": 1}
    assert result["calibration"]["sure"]["probability"] == 7 / 8
    assert result["comparisons"][0]["expected_marks"] == 2.25
    assert result["comparisons"][0]["missing_time"] == 1
    assert result["comparisons"][-1]["expected_marks"] == -1
    sparse = simulate(earlier + target, attempts[0], attempts, policy=CalibrationPolicy(minimum=7))
    assert sparse["comparisons"][0]["expected_marks"] is None
