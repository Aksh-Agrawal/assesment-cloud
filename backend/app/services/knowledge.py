"""Project completed, profile-owned attempts into answer evidence for analytics."""

import json
from datetime import UTC

from sqlalchemy import select, tuple_

from backend.app.db.models import Attempt, ContentVersion, PracticeSession, QuestionSet
from backend.app.services.pairing import _aware
from backend.app.services.practice import owned_attempt_query, question_metadata
from shared.reliability import summarize

RECENT_WINDOWS = (5, 10, 20)


def outcome(selected, correct):
    if selected is None:
        return "skipped"
    if correct is True:
        return "correct"
    return "wrong" if correct is False else "ungraded"


def recent_evidence(session, account, profile_id, window):
    attempts = session.scalars(owned_attempt_query(account)
        .where(Attempt.study_profile_id == profile_id)
        .order_by(Attempt.completed_at.desc(), Attempt.device_attempt_id.desc()).limit(window)).all()
    if not attempts:
        return [], []

    draft_snapshots = dict(session.execute(
        select(PracticeSession.completed_attempt_id, PracticeSession.content_snapshot)
        .where(PracticeSession.completed_attempt_id.in_([attempt.id for attempt in attempts]))
    ).all())
    versions = {(attempt.question_set_id, attempt.question_set_version)
                for attempt in attempts if attempt.id not in draft_snapshots}
    version_snapshots = {}
    if versions:
        for set_id, version, data in session.execute(
            select(ContentVersion.set_id, ContentVersion.version, ContentVersion.data)
            .join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id)
            .where(tuple_(ContentVersion.set_id, ContentVersion.version).in_(versions),
                   ContentVersion.pack_id.is_not(None),
                   QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account.id))
        ):
            version_snapshots[(set_id, version)] = json.loads(data)

    rows, history = [], []
    for attempt in attempts:
        version_id = (attempt.question_set_id, attempt.question_set_version)
        snapshot = draft_snapshots.get(attempt.id) or version_snapshots.get(version_id) or {}
        meta = snapshot.get("set", {})
        questions = {question["id"]: question for question in snapshot.get("questions", [])}
        identity = {
            "attempt_id": str(attempt.device_attempt_id),
            "completed_at": _aware(attempt.completed_at).astimezone(UTC).isoformat(),
            "source": attempt.source,
            "set_id": version_id[0],
            "version": version_id[1],
            "subject": meta.get("subject"),
            "chapter": meta.get("chapter"),
        }
        marking = {"correct": attempt.marking_correct, "wrong": attempt.marking_wrong,
                   "skip": attempt.marking_skip}
        history.append({**identity, "title": meta.get("title") or "Assessment", "marking": marking})
        for answer in attempt.responses:
            # Score browser responses on submission and use the same persisted
            # verdict for Pi as History. No re-grading against newer versions.
            rows.append({
                **identity, **question_metadata(questions.get(answer.question_id)),
                "question_id": answer.question_id,
                "response_id": answer.device_response_id,
                "outcome": outcome(answer.selected_key, answer.is_correct),
                "confidence": answer.confidence,
                "response_time_ms": answer.response_time_ms or None,
                "marked_review": answer.marked_review,
            })
    return rows, history


def knowledge_view(session, account, profile_id, window, offset, limit):
    rows, attempts = recent_evidence(session, account, profile_id, window)
    result = summarize(rows)
    topics = result["topics"]
    result["topics"] = topics[offset:offset + limit]
    return {**result, "study_profile_id": str(profile_id), "window": window,
            "attempt_count": len(attempts),
            "missing_metadata": sum(not row.get("topic") or not row.get("subject")
                                    or not row.get("chapter") for row in rows),
            "next_offset": offset + limit if len(topics) > offset + limit else None}
