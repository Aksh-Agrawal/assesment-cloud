"""Privacy-scoped aggregate metrics for active institute assignments."""

from collections import defaultdict

from sqlalchemy import and_, distinct, func, select

from backend.app.db.models import (
    AssignmentRecipient,
    Attempt,
    AttemptResponse,
    InstituteAssignment,
    InstituteMembership,
    QuestionPack,
    StudyProfile,
)

CONFIDENCE_LEVELS = ("sure", "not_sure", "guessing", "unrated")


def _empty_metrics():
    return {
        "assigned_students": set(),
        "completed_students": set(),
        "attempts": 0,
        "web_attempts": 0,
        "device_attempts": 0,
        "answered": 0,
        "correct": 0,
        "incorrect": 0,
        "skipped": 0,
        "practice_time_ms": 0,
        "response_time_ms": 0,
        "confidence": {
            level: {"correct": 0, "incorrect": 0} for level in CONFIDENCE_LEVELS
        },
    }


def _accuracy(correct, incorrect):
    graded = correct + incorrect
    return correct / graded if graded else None


def _public_metrics(values):
    return {
        "assigned_students": len(values["assigned_students"]),
        "completed_students": len(values["completed_students"]),
        "completion_rate": (
            len(values["completed_students"]) / len(values["assigned_students"])
            if values["assigned_students"] else None
        ),
        "attempts": values["attempts"],
        "web_attempts": values["web_attempts"],
        "device_attempts": values["device_attempts"],
        "answered": values["answered"],
        "correct": values["correct"],
        "incorrect": values["incorrect"],
        "skipped": values["skipped"],
        "accuracy": _accuracy(values["correct"], values["incorrect"]),
        "practice_time_ms": values["practice_time_ms"],
        "response_time_ms": values["response_time_ms"],
        "average_response_time_ms": (
            values["response_time_ms"] // values["answered"] if values["answered"] else None
        ),
        "confidence": values["confidence"],
    }


def institute_analytics(session, institute_id):
    """Aggregate assigned-work evidence for currently active, consenting members.

    Personal practice is excluded: every attempt must belong to an institute
    assignment and an active recipient/profile relationship. No student-level
    identifiers or response details are returned.
    """
    active_students = session.scalar(
        select(func.count(distinct(InstituteMembership.study_profile_id)))
        .join(StudyProfile, StudyProfile.id == InstituteMembership.study_profile_id)
        .where(
            InstituteMembership.institute_id == institute_id,
            InstituteMembership.status == "active",
            StudyProfile.status == "active",
        )
    ) or 0

    assignments = session.scalars(
        select(InstituteAssignment)
        .where(
            InstituteAssignment.institute_id == institute_id,
            InstituteAssignment.status == "active",
            InstituteAssignment.assignment_type == "online_assessment",
        )
        .order_by(InstituteAssignment.created_at.desc(), InstituteAssignment.id)
    ).all()
    by_assignment = {row.id: _empty_metrics() for row in assignments}

    recipients = session.execute(
        select(AssignmentRecipient.assignment_id, AssignmentRecipient.study_profile_id)
        .join(InstituteAssignment, InstituteAssignment.id == AssignmentRecipient.assignment_id)
        .join(InstituteMembership, InstituteMembership.id == AssignmentRecipient.membership_id)
        .join(StudyProfile, StudyProfile.id == AssignmentRecipient.study_profile_id)
        .where(
            InstituteAssignment.institute_id == institute_id,
            InstituteAssignment.status == "active",
            InstituteAssignment.assignment_type == "online_assessment",
            InstituteMembership.status == "active",
            InstituteMembership.study_profile_id == AssignmentRecipient.study_profile_id,
            StudyProfile.status == "active",
            AssignmentRecipient.created_at >= InstituteMembership.joined_at,
        )
    ).all()
    eligible_pairs = set()
    for assignment_id, profile_id in recipients:
        eligible_pairs.add((assignment_id, profile_id))
        by_assignment[assignment_id]["assigned_students"].add(profile_id)

    attempt_rows = session.execute(
        select(
            Attempt,
            InstituteAssignment.id,
            QuestionPack.question_count,
            AttemptResponse,
        )
        .join(InstituteAssignment, InstituteAssignment.id == Attempt.institute_assignment_id)
        .join(QuestionPack, QuestionPack.id == InstituteAssignment.pack_id)
        .join(
            AssignmentRecipient,
            and_(
                AssignmentRecipient.assignment_id == InstituteAssignment.id,
                AssignmentRecipient.study_profile_id == Attempt.study_profile_id,
            ),
        )
        .join(InstituteMembership, InstituteMembership.id == AssignmentRecipient.membership_id)
        .join(StudyProfile, StudyProfile.id == AssignmentRecipient.study_profile_id)
        .outerjoin(AttemptResponse, AttemptResponse.attempt_id == Attempt.id)
        .where(
            InstituteAssignment.institute_id == institute_id,
            InstituteAssignment.status == "active",
            Attempt.ownership_state == "owned",
            Attempt.question_set_id == QuestionPack.set_id,
            Attempt.question_set_version == QuestionPack.version,
            InstituteMembership.status == "active",
            InstituteMembership.study_profile_id == Attempt.study_profile_id,
            StudyProfile.status == "active",
            AssignmentRecipient.created_at >= InstituteMembership.joined_at,
        )
        .order_by(Attempt.completed_at, Attempt.id)
    ).all()

    attempts = {}
    for attempt, assignment_id, question_count, response in attempt_rows:
        metrics = attempts.setdefault(attempt.id, {
            "assignment_id": assignment_id,
            "profile_id": attempt.study_profile_id,
            "question_count": question_count,
            "duration_ms": attempt.duration_ms,
            "source": attempt.source,
            "answered": 0,
            "response_time_ms": 0,
            "correct": 0,
            "incorrect": 0,
            "confidence": defaultdict(lambda: {"correct": 0, "incorrect": 0}),
        })
        if response is None or response.selected_key is None:
            continue
        metrics["answered"] += 1
        metrics["response_time_ms"] += response.response_time_ms
        if response.is_correct is True:
            metrics["correct"] += 1
            outcome = "correct"
        elif response.is_correct is False:
            metrics["incorrect"] += 1
            outcome = "incorrect"
        else:
            continue
        if response.confidence in CONFIDENCE_LEVELS:
            metrics["confidence"][response.confidence][outcome] += 1

    for attempt in attempts.values():
        assignment_metrics = by_assignment[attempt["assignment_id"]]
        profile_id = attempt["profile_id"]
        assignment_metrics["completed_students"].add(profile_id)
        assignment_metrics["attempts"] += 1
        assignment_metrics["web_attempts"] += int(attempt["source"] == "web")
        assignment_metrics["device_attempts"] += int(attempt["source"] == "device")
        assignment_metrics["answered"] += attempt["answered"]
        assignment_metrics["correct"] += attempt["correct"]
        assignment_metrics["incorrect"] += attempt["incorrect"]
        assignment_metrics["skipped"] += max(0, attempt["question_count"] - attempt["answered"])
        assignment_metrics["practice_time_ms"] += attempt["duration_ms"]
        assignment_metrics["response_time_ms"] += attempt["response_time_ms"]
        for level in CONFIDENCE_LEVELS:
            for outcome in ("correct", "incorrect"):
                assignment_metrics["confidence"][level][outcome] += attempt["confidence"][level][outcome]

    totals = _empty_metrics()
    for assignment_id, metrics in by_assignment.items():
        for key in (
            "attempts", "web_attempts", "device_attempts", "answered", "correct", "incorrect",
            "skipped", "practice_time_ms", "response_time_ms",
        ):
            totals[key] += metrics[key]
        for level in CONFIDENCE_LEVELS:
            for outcome in ("correct", "incorrect"):
                totals["confidence"][level][outcome] += metrics["confidence"][level][outcome]

    # Count assignment/profile slots, not unique students, so multi-assignment
    # completion rates have an unambiguous denominator.
    totals["assigned_students"] = eligible_pairs
    totals["completed_students"] = {
        (assignment_id, profile_id)
        for assignment_id, metrics in by_assignment.items()
        for profile_id in metrics["completed_students"]
    }

    return {
        "schema_version": 1,
        "status": "available",
        "institute_id": institute_id,
        "scope": "assigned_work_only",
        "period": "all_time",
        "totals": {
            "active_students": active_students,
            "assignments": len(assignments),
            "assigned_work": len(totals["assigned_students"]),
            "completed_work": len(totals["completed_students"]),
            "completion_rate": (
                len(totals["completed_students"]) / len(totals["assigned_students"])
                if totals["assigned_students"] else None
            ),
            "attempts": totals["attempts"],
            "web_attempts": totals["web_attempts"],
            "device_attempts": totals["device_attempts"],
            "answered": totals["answered"],
            "correct": totals["correct"],
            "incorrect": totals["incorrect"],
            "skipped": totals["skipped"],
            "accuracy": _accuracy(totals["correct"], totals["incorrect"]),
            "practice_time_ms": totals["practice_time_ms"],
            "response_time_ms": totals["response_time_ms"],
            "average_response_time_ms": (
                totals["response_time_ms"] // totals["answered"] if totals["answered"] else None
            ),
            "confidence": totals["confidence"],
        },
        "assignments": [
            {
                "id": row.id,
                "title": row.title,
                "due_at": row.due_at,
                **_public_metrics(by_assignment[row.id]),
            }
            for row in assignments
        ],
    }
