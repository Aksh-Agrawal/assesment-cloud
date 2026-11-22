"""Browser persistence, server scoring and account-scoped common attempt history."""

import hashlib
import json
import re
from datetime import UTC
from uuid import uuid5

from fastapi import HTTPException
from sqlalchemy import select, tuple_
from sqlalchemy.orm import selectinload

from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    ContentVersion,
    Institute,
    InstituteAssignment,
    PracticeSession,
    QuestionSet,
    StudyProfile,
)
from backend.app.services.jee_learning import annotations, enrich_snapshot
from backend.app.services.jee_scope import EXCLUDED_QUESTION_IDS
from backend.app.services.pairing import _aware
from shared.models import Confidence, Response
from shared.scoring import score_attempt
from shared.validator import validate_pack_bytes


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    ).hexdigest()


def require_practice(session, account, attempt_id, *, lock=False):
    query = (
        select(PracticeSession)
        .join(StudyProfile, StudyProfile.id == PracticeSession.study_profile_id)
        .where(
            PracticeSession.id == attempt_id,
            PracticeSession.student_account_id == account.id,
            StudyProfile.account_id == account.id,
        )
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Practice attempt not found")
    return row


def questions(snapshot):
    return sorted(snapshot["questions"], key=lambda q: (q["position"], q["id"]))


def read_practice_pack(storage, pack):
    """Load a pinned pack through the same storage path as browser practice."""
    try:
        data = storage.get(pack.storage_path)
        validated = validate_pack_bytes(data)
    except (ValueError, FileNotFoundError):
        raise HTTPException(503, "Practice content temporarily unavailable") from None
    if validated.sha256 != pack.sha256 or len(data) != pack.size_bytes:
        raise HTTPException(503, "Practice content temporarily unavailable")
    snapshot = json.loads(data)
    available = [question for question in snapshot["questions"]
                 if question["id"] not in EXCLUDED_QUESTION_IDS]
    if not available:
        raise HTTPException(409, "No questions remain available in this practice pack.")
    if len(available) != len(snapshot["questions"]):
        snapshot["questions"] = [dict(question, position=index)
                                 for index, question in enumerate(available, 1)]
    return enrich_snapshot(snapshot, annotations(storage))


def question_figure_key(question, field="media_ref"):
    ref = question.get(field) or ""
    if re.fullmatch(r"media/[0-9a-f]{64}\.png", ref):
        return "figure-" + ref.removeprefix("media/")
    return None


def question_figure_url(attempt_id, question):
    if question_figure_key(question):
        return f"/api/student/practice/{attempt_id}/questions/{question['id']}/figure"
    return None


def practice_view(row):
    by_id = {q["id"]: q for q in questions(row.content_snapshot)}
    return {
        "attempt_id": row.id,
        "study_profile_id": row.study_profile_id,
        "source": "web",
        "rich_text": bool(row.content_snapshot.get("jee_archive")),
        "institute_assignment_id": row.institute_assignment_id,
        "status": row.status,
        "revision": row.revision,
        "set_id": row.content_snapshot["set"]["id"],
        "version": row.content_snapshot["set"]["version"],
        "title": row.content_snapshot["set"]["title"],
        "subject": row.content_snapshot["set"]["subject"],
        "chapter": row.content_snapshot["set"]["chapter"],
        "started_at": _aware(row.started_at).astimezone(UTC),
        "updated_at": _aware(row.updated_at).astimezone(UTC),
        "question_order": row.question_order,
        "progress": row.progress,
        "questions": [
            {
                "id": q["id"],
                "question_text": q["question_text"],
                "options": q["options"],
                "has_media": bool(q.get("media_ref")),
                "figure_url": question_figure_url(row.id, q),
            }
            for q in (by_id[qid] for qid in row.question_order)
        ],
    }


def score_practice(row):
    snapshot = dict(row.content_snapshot)
    # Session metadata is outside the pack format.
    snapshot.pop("recovery_concept", None)
    snapshot.pop("recovery_stage", None)
    snapshot.pop("automatic_recovery", None)
    snapshot.pop("practice_configuration", None)
    snapshot.pop("jee_archive", None)
    snapshot.pop("jee_labels", None)
    validated = validate_pack_bytes(json.dumps(snapshot).encode()).question_set
    by_id = {q.id: q for q in validated.questions}
    answers = [
        Response(
            id=str(uuid5(row.id, a["question_id"])),
            attempt_id=str(row.id),
            question_id=a["question_id"],
            selected_key=a["selected_key"],
            confidence=Confidence(a["confidence"]) if a["confidence"] else None,
            marked_review=a["marked_review"],
            response_time_ms=a["response_time_ms"],
        )
        for a in row.progress["responses"]
    ]
    result = score_attempt(answers, by_id, validated.marking)
    duration = sum(a.response_time_ms for a in answers)
    summary = {
        "score": result.score,
        "maximum_score": len(by_id) * validated.marking.correct,
        "correct": result.correct,
        "wrong": result.wrong,
        "skipped": result.skipped,
        "accuracy": result.accuracy,
        "duration_ms": duration,
        "confidence": {
            c.value: {
                "total": result.confidence_totals[c],
                "correct": result.confidence_correct[c],
                "wrong": result.confidence_wrong[c],
            }
            for c in Confidence
        },
        "scoring": "server",
    }
    return validated, by_id, answers, summary


def complete_practice(session, row, submitted_revision, now):
    """Persist a confirmed web practice result in the caller's transaction."""
    content, by_id, answers, summary = score_practice(row)
    attempt = Attempt(
        device_attempt_id=row.id,
        study_profile_id=row.study_profile_id,
        source="web",
        institute_assignment_id=row.institute_assignment_id,
        ownership_state="owned",
        authenticated_device_id=None,
        device_id=None,
        profile_id="web",
        server_user_id=None,
        payload_version=1,
        question_set_id=content.id,
        question_set_version=content.version,
        marking_correct=content.marking.correct,
        marking_wrong=content.marking.wrong,
        marking_skip=content.marking.skip,
        started_at=row.started_at,
        completed_at=now,
        duration_ms=summary["duration_ms"],
        score=summary["score"],
        result_snapshot=summary,
        payload_hash=fingerprint({"content": row.content_snapshot, "progress": row.progress}),
        created_at=now,
    )
    attempt.responses = [
        AttemptResponse(
            device_response_id=a.id,
            question_id=a.question_id,
            selected_key=a.selected_key,
            confidence=a.confidence.value if a.confidence else None,
            is_correct=by_id[a.question_id].is_correct(a.selected_key)
            if a.selected_key
            else None,
            response_time_ms=a.response_time_ms,
            marked_review=a.marked_review,
            first_shown_at=row.started_at if a.response_time_ms or a.selected_key else None,
            answered_at=now if a.selected_key else None,
        )
        for a in answers
    ]
    session.add(attempt)
    session.flush()
    row.status, row.completed_attempt_id, row.submitted_revision = (
        "completed",
        attempt.id,
        submitted_revision,
    )
    row.revision, row.updated_at = submitted_revision + 1, now
    return attempt


def owned_attempt_query(account):
    return (
        select(Attempt)
        .join(StudyProfile, StudyProfile.id == Attempt.study_profile_id)
        .where(StudyProfile.account_id == account.id, Attempt.ownership_state == "owned")
        .options(selectinload(Attempt.responses))
    )


def require_history(session, account, attempt_id):
    row = session.scalar(
        owned_attempt_query(account).where(Attempt.device_attempt_id == attempt_id)
    )
    if row is None:
        raise HTTPException(404, "Attempt not found")
    return row


def retained_content(session, attempt):
    draft = session.scalar(
        select(PracticeSession).where(PracticeSession.completed_attempt_id == attempt.id)
    )
    if draft:
        return draft.content_snapshot, draft.question_order
    version = session.scalar(
        select(ContentVersion).where(
            ContentVersion.set_id == attempt.question_set_id,
            ContentVersion.version == attempt.question_set_version,
            ContentVersion.pack_id.is_not(None),
        ).join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id).where(
            QuestionSet.owner_account_id.is_(None)
            | (QuestionSet.owner_account_id == select(StudyProfile.account_id)
               .where(StudyProfile.id == attempt.study_profile_id).scalar_subquery())
        ),
    )
    if version:
        content = json.loads(version.data)
        return content, [q["id"] for q in questions(content)]
    return None, [r.question_id for r in sorted(attempt.responses, key=lambda r: r.id)]


def question_metadata(question):
    if not question:
        return {"topic": None, "difficulty": None, "question_type": None}
    options = question.get("options")
    return {
        "topic": question.get("topic"),
        "difficulty": question.get("difficulty"),
        "question_type": None if options is None else "multiple_choice" if options else "numerical",
    }


def history_views(session, account, attempts):
    """Batch one authorized History page without changing pinned evidence or results."""
    if not attempts:
        return []
    identities = {attempt.id for attempt in attempts}
    drafts = {row.completed_attempt_id: row for row in session.scalars(select(PracticeSession).where(
        PracticeSession.completed_attempt_id.in_(identities), PracticeSession.student_account_id == account.id))}
    sets = {row.set_id: row for row in session.scalars(select(QuestionSet).where(
        QuestionSet.set_id.in_({attempt.question_set_id for attempt in attempts})))}
    profiles = {row.id: row for row in session.scalars(select(StudyProfile).where(
        StudyProfile.id.in_({attempt.study_profile_id for attempt in attempts}), StudyProfile.account_id == account.id))}
    missing = {(attempt.question_set_id, attempt.question_set_version) for attempt in attempts
               if attempt.id not in drafts}
    versions = {}
    if missing:
        for row in session.scalars(select(ContentVersion).join(QuestionSet).where(
            tuple_(ContentVersion.set_id, ContentVersion.version).in_(missing),
            ContentVersion.pack_id.is_not(None),
            QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account.id))):
            content = json.loads(row.data)
            versions[row.set_id, row.version] = content, [q["id"] for q in questions(content)]
    retained = {}
    for attempt in attempts:
        if attempt.study_profile_id not in profiles:
            raise HTTPException(404, "Completed attempt not found")
        draft = drafts.get(attempt.id)
        retained[attempt.id] = (draft.content_snapshot, draft.question_order) if draft else versions.get(
            (attempt.question_set_id, attempt.question_set_version),
            (None, [r.question_id for r in sorted(attempt.responses, key=lambda r: r.id)]))
    assignment_ids = {attempt.institute_assignment_id for attempt in attempts if attempt.institute_assignment_id}
    assignments, institutes = {}, {}
    if assignment_ids:
        assignments = {row.id: row for row in session.scalars(select(InstituteAssignment).where(
            InstituteAssignment.id.in_(assignment_ids)))}
        institutes = {row.id: row for row in session.scalars(select(Institute).where(
            Institute.id.in_({row.institute_id for row in assignments.values()})))}
    context = dict(retained=retained, sets=sets, profiles=profiles, assignments=assignments, institutes=institutes)
    return [history_view(session, attempt, context=context) for attempt in attempts]


def history_view(session, attempt, *, detail=False, context=None):
    snapshot, order = context["retained"][attempt.id] if context else retained_content(session, attempt)
    by_id = {q["id"]: q for q in questions(snapshot)} if snapshot else {}
    metadata = snapshot["set"] if snapshot else {}
    if attempt.result_snapshot is not None:
        result = dict(attempt.result_snapshot)
    else:
        # Retain the uploaded score/correctness trust model for device attempts.
        answered = [r for r in attempt.responses if r.selected_key is not None]
        correct = sum(r.is_correct is True for r in answered)
        wrong = sum(r.is_correct is False for r in answered)
        count = len(by_id) if by_id else len(attempt.responses)
        result = {
            "score": attempt.score,
            "maximum_score": count * attempt.marking_correct if by_id else None,
            "correct": correct,
            "wrong": wrong,
            "skipped": max(0, count - len(answered)),
            "accuracy": correct / len(answered) if answered else 0,
            "duration_ms": attempt.duration_ms,
            "confidence": {
                c.value: {
                    "total": sum(r.confidence == c.value for r in answered),
                    "correct": sum(
                        r.confidence == c.value and r.is_correct is True for r in answered
                    ),
                    "wrong": sum(
                        r.confidence == c.value and r.is_correct is False for r in answered
                    ),
                }
                for c in Confidence
            },
            "scoring": "device_snapshot",
        }
    answered = [response for response in attempt.responses if response.selected_key is not None]
    response_time_ms = sum(response.response_time_ms for response in answered)
    result["answered"] = len(answered)
    result["response_time_ms"] = response_time_ms
    result["average_response_time_ms"] = (
        round(response_time_ms / len(answered)) if answered else None
    )
    content_owner = context["sets"].get(attempt.question_set_id) if context else session.get(QuestionSet, attempt.question_set_id)
    profile = context["profiles"][attempt.study_profile_id] if context else session.get(StudyProfile, attempt.study_profile_id)
    response = {
        "attempt_id": attempt.device_attempt_id,
        "study_profile_id": attempt.study_profile_id,
        "source": attempt.source,
        "rich_text": bool(snapshot and snapshot.get("jee_archive")),
        "content_origin": "jee_archive" if snapshot and snapshot.get("jee_archive") else
        "student_created" if content_owner and content_owner.owner_account_id is not None else "published",
        "study_profile_name": profile.name,
        "institute_assignment_id": attempt.institute_assignment_id,
        "context": "institute" if attempt.institute_assignment_id else "personal",
        "status": "completed",
        "title": metadata.get("title") or attempt.question_set_id,
        "subject": metadata.get("subject"),
        "chapter": metadata.get("chapter"),
        "set_id": attempt.question_set_id,
        "version": attempt.question_set_version,
        "evidence_version": 1,
        "marking": {"correct": attempt.marking_correct, "wrong": attempt.marking_wrong,
                    "skip": attempt.marking_skip},
        "started_at": _aware(attempt.started_at).astimezone(UTC),
        "completed_at": _aware(attempt.completed_at).astimezone(UTC),
        "result": result,
    }
    if attempt.institute_assignment_id:
        assignment = context["assignments"][attempt.institute_assignment_id] if context else session.get(InstituteAssignment, attempt.institute_assignment_id)
        institute = context["institutes"][assignment.institute_id] if context else session.get(Institute, assignment.institute_id)
        response["assignment_title"] = assignment.title
        response["institute_name"] = institute.name
    if detail:
        answers = {r.question_id: r for r in attempt.responses}
        order = list(dict.fromkeys([*order, *answers]))
        response["review"] = []
        for qid in order:
            question, answer = by_id.get(qid), answers.get(qid)
            response["review"].append(
                {
                    "question_id": qid,
                    "response_id": answer.device_response_id if answer else None,
                    **question_metadata(question),
                    "question_text": question["question_text"] if question else None,
                    "options": question["options"] if question else [],
                    "figure_url": f"/api/student/history/{attempt.device_attempt_id}/questions/{qid}/figure"
                    if question and question_figure_key(question) else None,
                    "solution_figure_url": f"/api/student/history/{attempt.device_attempt_id}/questions/{qid}/figure?solution=true"
                    if question and question_figure_key(question, "solution_ref") else None,
                    "correct_key": question["correct_key"] if question else None,
                    "explanation": question.get("explanation") if question else None,
                    "selected_key": answer.selected_key if answer else None,
                    "confidence": answer.confidence if answer else None,
                    "is_correct": answer.is_correct if answer else None,
                    "marked_review": answer.marked_review if answer else False,
                    "response_time_ms": answer.response_time_ms if answer else 0,
                }
            )
    return response
