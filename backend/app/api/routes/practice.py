"""Student-owned browser drafts and unified completed web/device history."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from backend.app.api.routes.student import DB, Student, owned
from backend.app.db.models import (
    Attempt,
    AttemptResponse,
    LibrarySelection,
    PracticeSession,
    QuestionPack,
    StudyProfile,
)
from backend.app.services.library import latest
from backend.app.services.pairing import _aware
from backend.app.services.practice import (
    fingerprint,
    history_view,
    owned_attempt_query,
    practice_view,
    questions,
    require_history,
    require_practice,
    score_practice,
)
from backend.app.services.recovery import recovery_concepts
from shared.validator import validate_pack_bytes

router = APIRouter(prefix="/api/v1/student", tags=["student practice and history"])


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Start(StrictInput):
    attempt_id: UUID
    set_id: str = Field(min_length=1, max_length=100)
    institute_assignment_id: UUID | None = None


@router.post("/profiles/{profile_id}/practice/start", status_code=201)
def start(profile_id: UUID, body: Start, request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    previous = session.get(PracticeSession, body.attempt_id)
    if previous is not None:
        if previous.student_account_id != account.id or previous.study_profile_id != profile.id:
            raise HTTPException(409, "Practice identity unavailable")
        if (previous.recovery_concept or previous.content_snapshot["set"]["id"] != body.set_id
                or previous.institute_assignment_id != body.institute_assignment_id):
            raise HTTPException(409, "Practice identity conflicts with another pack")
        return practice_view(previous)
    if session.scalar(select(Attempt.id).where(Attempt.device_attempt_id == body.attempt_id)):
        raise HTTPException(409, "Practice identity unavailable")
    selected = session.scalar(
        select(LibrarySelection).where(
            LibrarySelection.study_profile_id == profile.id,
            LibrarySelection.student_account_id == account.id,
            LibrarySelection.set_id == body.set_id,
            LibrarySelection.status == "active",
        )
    )
    pack = latest(session, body.set_id, account.id)
    if body.institute_assignment_id:
        from backend.app.services.institutes import recipient
        _, _, pack, _ = recipient(session, profile.id, body.institute_assignment_id, request.app.state.clock())
        if pack.set_id != body.set_id:
            raise HTTPException(404, "Assignment content not found")
    if profile.status != "active" or pack is None or (selected is None and body.institute_assignment_id is None):
        raise HTTPException(404, "Selected practice content not found")
    snapshot = read_practice_pack(request, pack)
    row = new_draft(profile, pack, snapshot, body.attempt_id, request.app.state.clock(),
                    assignment_id=body.institute_assignment_id)
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = require_practice(session, account, body.attempt_id)
        if (
            existing.recovery_concept
            or existing.study_profile_id != profile.id
            or existing.content_snapshot["set"]["id"] != body.set_id
            or existing.institute_assignment_id != body.institute_assignment_id
        ):
            raise HTTPException(409, "Practice identity conflict") from None
        return practice_view(existing)
    return practice_view(row)


def read_practice_pack(request, pack):
    try:
        data = request.app.state.storage.get(pack.storage_path)
        validated = validate_pack_bytes(data)
    except (ValueError, FileNotFoundError):
        raise HTTPException(503, "Practice content temporarily unavailable") from None
    if validated.sha256 != pack.sha256 or len(data) != pack.size_bytes:
        raise HTTPException(503, "Practice content temporarily unavailable")
    return json.loads(data)


def new_draft(profile, pack, snapshot, attempt_id, now, *, assignment_id=None,
              recovery_concept=None):
    order = [q["id"] for q in questions(snapshot)]
    if recovery_concept is not None:
        snapshot = {**snapshot, "recovery_concept": recovery_concept}
    return PracticeSession(
        id=attempt_id,
        student_account_id=profile.account_id,
        study_profile_id=profile.id,
        pack_id=pack.id,
        institute_assignment_id=assignment_id,
        content_snapshot=snapshot,
        question_order=order,
        progress={
            "current_index": 0,
            "phase": "question",
            "responses": [
                {
                    "question_id": qid,
                    "selected_key": None,
                    "confidence": None,
                    "marked_review": False,
                    "response_time_ms": 0,
                }
                for qid in order
            ],
        },
        status="in_progress",
        revision=0,
        started_at=now,
        updated_at=now,
    )


class StartRecovery(StrictInput):
    attempt_id: UUID


@router.post("/profiles/{profile_id}/analytics/recovery/{concept_id}/start", status_code=201)
def start_recovery(profile_id: UUID, concept_id: str, body: StartRecovery, request: Request,
                   session: DB, account: Student):
    profile = owned(session, account, profile_id)
    # Serialize recovery starts for the same profile in both PostgreSQL and SQLite.
    session.execute(update(StudyProfile).where(StudyProfile.id == profile.id)
                    .values(updated_at=StudyProfile.updated_at))
    session.refresh(profile)
    if profile.status != "active":
        raise HTTPException(409, "Restore this study profile to start a recovery check.")
    previous = session.get(PracticeSession, body.attempt_id)
    if previous is not None:
        if previous.study_profile_id == profile.id and previous.recovery_concept == concept_id:
            return practice_view(previous)
        raise HTTPException(409, "Practice identity unavailable")
    if session.scalar(select(Attempt.id).where(Attempt.device_attempt_id == body.attempt_id)):
        raise HTTPException(409, "Practice identity unavailable")

    now = request.app.state.clock()
    concept = recovery_concepts(session, account, profile, now).get(concept_id)
    if concept is None:
        raise HTTPException(404, "Recovery concept not found.")
    if concept.draft_id:
        return practice_view(require_practice(session, account, concept.draft_id))
    if not concept.candidate:
        raise HTTPException(409, "This recovery check is no longer available. Refresh Analytics.")

    pack_id, question_id = concept.candidate
    pack = session.get(QuestionPack, pack_id)
    snapshot = read_practice_pack(request, pack)
    question = next((q for q in snapshot["questions"] if q["id"] == question_id), None)
    if question is None:
        raise HTTPException(503, "Recovery question temporarily unavailable.")
    snapshot["set"]["title"] = f"Recovery check: {concept.topic}"[:200]
    snapshot["questions"] = [dict(question, position=1)]
    row = new_draft(profile, pack, snapshot, body.attempt_id, now, recovery_concept=concept_id)
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Practice identity unavailable") from None
    return practice_view(row)


class Answer(StrictInput):
    question_id: str = Field(min_length=1, max_length=255)
    selected_key: Literal["A", "B", "C", "D"] | None
    confidence: Literal["sure", "not_sure", "guessing", "unrated"] | None
    marked_review: bool
    response_time_ms: int = Field(ge=0, le=604800000)

    @model_validator(mode="after")
    def consistent(self):
        if (self.selected_key is None) != (self.confidence is None):
            raise ValueError("Skipped responses have no confidence; answers require confidence")
        return self


class Progress(StrictInput):
    current_index: int = Field(ge=0)
    phase: Literal["question", "confidence", "submit_confirm"]
    responses: list[Answer] = Field(min_length=1, max_length=10000)


class Save(StrictInput):
    revision: int = Field(ge=0)
    mutation_id: UUID
    progress: Progress


@router.get("/profiles/{profile_id}/practice")
def drafts(profile_id: UUID, session: DB, account: Student):
    owned(session, account, profile_id)
    rows = session.scalars(
        select(PracticeSession)
        .where(
            PracticeSession.study_profile_id == profile_id,
            PracticeSession.student_account_id == account.id,
            PracticeSession.status == "in_progress",
        )
        .order_by(PracticeSession.updated_at.desc())
        .limit(100)
    )
    return [
        {
            "attempt_id": row.id,
            "study_profile_id": row.study_profile_id,
            "title": row.content_snapshot["set"]["title"],
            "version": row.content_snapshot["set"]["version"],
            "current_index": row.progress["current_index"],
            "question_count": len(row.question_order),
            "updated_at": _aware(row.updated_at),
        }
        for row in rows
    ]


@router.get("/practice/{attempt_id}")
def get_practice(attempt_id: UUID, session: DB, account: Student):
    return practice_view(require_practice(session, account, attempt_id))


@router.patch("/practice/{attempt_id}")
def save(attempt_id: UUID, body: Save, request: Request, session: DB, account: Student):
    row = require_practice(session, account, attempt_id)
    require_assignment_action(session, row, request)
    digest = fingerprint(body.model_dump(mode="json"))
    if row.last_save_id == body.mutation_id:
        if row.last_save_hash != digest:
            raise HTTPException(409, "Save identity conflicts with different progress")
        return practice_view(row)
    if row.status != "in_progress":
        raise HTTPException(409, "Completed attempts cannot be edited")
    state = body.progress.model_dump()
    ids = [a["question_id"] for a in state["responses"]]
    if (
        len(ids) != len(row.question_order)
        or set(ids) != set(row.question_order)
        or state["current_index"] >= len(row.question_order)
    ):
        raise HTTPException(422, "Progress does not match the pinned question order")
    by_id = {a["question_id"]: a for a in state["responses"]}
    state["responses"] = [by_id[qid] for qid in row.question_order]
    if (
        state["phase"] == "confidence"
        and not state["responses"][state["current_index"]]["selected_key"]
    ):
        raise HTTPException(422, "Choose an answer before confidence")
    changed = session.execute(
        update(PracticeSession)
        .where(
            PracticeSession.id == row.id,
            PracticeSession.revision == body.revision,
            PracticeSession.status == "in_progress",
        )
        .values(
            progress=state,
            revision=body.revision + 1,
            last_save_id=body.mutation_id,
            last_save_hash=digest,
            updated_at=request.app.state.clock(),
        )
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        session.rollback()
        raise HTTPException(409, "Progress changed in another session. Reload confirmed progress.")
    session.commit()
    session.refresh(row)
    return practice_view(row)


class Submit(StrictInput):
    revision: int = Field(ge=0)


@router.post("/practice/{attempt_id}/submit")
def submit(attempt_id: UUID, body: Submit, request: Request, session: DB, account: Student):
    row = require_practice(session, account, attempt_id, lock=True)
    if row.status == "completed":
        if row.submitted_revision != body.revision:
            raise HTTPException(409, "Conflicting completed submission")
        return history_view(session, session.get(Attempt, row.completed_attempt_id), detail=True)
    require_assignment_action(session, row, request)
    if row.revision != body.revision or row.progress["phase"] != "submit_confirm":
        raise HTTPException(409, "Save progress and confirm submission first")
    # CAS also serializes finalization in SQLite, where FOR UPDATE is unavailable.
    won = session.execute(
        update(PracticeSession)
        .where(
            PracticeSession.id == row.id,
            PracticeSession.revision == body.revision,
            PracticeSession.status == "in_progress",
        )
        .values(revision=body.revision + 1)
        .execution_options(synchronize_session=False)
    )
    if won.rowcount != 1:
        session.rollback()
        completed = require_practice(session, account, attempt_id)
        if completed.status == "completed" and completed.submitted_revision == body.revision:
            return history_view(
                session, session.get(Attempt, completed.completed_attempt_id), detail=True
            )
        raise HTTPException(409, "Practice progress changed")
    content, by_id, answers, summary = score_practice(row)
    now = max(request.app.state.clock(), _aware(row.started_at))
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
            is_correct=a.selected_key == by_id[a.question_id].correct_key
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
        body.revision,
    )
    row.revision, row.updated_at = body.revision + 1, now
    session.commit()
    return history_view(session, attempt, detail=True)


@router.get("/profiles/{profile_id}/history")
def history(
    profile_id: UUID,
    session: DB,
    account: Student,
    source: Literal["web", "device"] | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    owned(session, account, profile_id)
    query = owned_attempt_query(account).where(Attempt.study_profile_id == profile_id)
    if source:
        query = query.where(Attempt.source == source)
    rows = session.scalars(
        query.order_by(Attempt.completed_at.desc(), Attempt.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [history_view(session, row) for row in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


@router.get("/history/{attempt_id}")
def history_detail(attempt_id: UUID, session: DB, account: Student):
    return history_view(session, require_history(session, account, attempt_id), detail=True)


def require_assignment_action(session, row, request):
    if row.institute_assignment_id:
        from backend.app.services.institutes import recipient
        recipient(session, row.study_profile_id, row.institute_assignment_id, request.app.state.clock())
