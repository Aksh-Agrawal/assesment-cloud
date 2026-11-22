"""Account-authenticated JEE archive practice with profile-owned learning evidence."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from backend.app.api.routes.student import DB, Student, owned
from backend.app.db.models import (
    Attempt,
    PracticeSession,
    QuestionPack,
    SavedLibraryItem,
    StudyProfile,
)
from backend.app.services.jee_learning import archive_question, pinned_archive_pack
from backend.app.services.jee_scope import (
    ANNOTATIONS_KEY,
    EXCLUDED_BY_CHAPTER,
    EXCLUDED_QUESTION_IDS,
    chapter_branch,
)
from backend.app.services.library import (
    JEE_MAIN_INDEX_KEY,
    jee_main_catalog,
    latest_packs,
    pack_view,
)
from backend.app.services.practice import complete_practice
from backend.app.services.recovery import concept_key, question_keys, recovery_evidence

router = APIRouter(prefix="/api/v1/student/jee-main", tags=["JEE Main"])
INDEX_KEY = JEE_MAIN_INDEX_KEY
MIN_JEE_YEAR = 2018
VERIFIED_COUNTS_KEY = "jee-main-verified-counts.json"
ChapterId = Annotated[str, Path(pattern=r"^[a-f0-9]{24}$")]
DECIMAL_INPUT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    answer: str = Field(min_length=1, max_length=64)
    profile_id: UUID
    attempt_id: UUID
    confidence: Literal["sure", "not_sure", "guessing"]
    response_time_ms: int = Field(default=0, ge=0, le=604800000)


@router.get("")
def catalog(request: Request, session: DB, account: Student):
    archive = jee_main_catalog(request.app.state.storage)
    storage = request.app.state.storage
    source_fingerprint = hashlib.sha256(json.dumps(
        archive.get("chapters", []), sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    count_fingerprint = source_fingerprint + hashlib.sha256("".join(sorted(EXCLUDED_QUESTION_IDS)).encode()).hexdigest()
    state = request.app.state
    count_lock = getattr(state, "jee_main_count_lock", None)
    if count_lock is None:
        count_lock = Lock()
        state.jee_main_count_lock = count_lock
    count_cache = getattr(state, "jee_main_count_cache", None)

    def eligible_count(chapter_id):
        try:
            rows = json.loads(storage.get(f"jee-main-{chapter_id}.json"))
        except (FileNotFoundError, TypeError, ValueError, httpx.HTTPError):
            return None
        if not isinstance(rows, list) or any(
            not isinstance(row, dict) or type(row.get("year")) is not int for row in rows
        ):
            return None
        return sum(row["year"] >= MIN_JEE_YEAR and row.get("id") not in EXCLUDED_QUESTION_IDS for row in rows)

    def indexed_count(chapter):
        if chapter["id"] in EXCLUDED_BY_CHAPTER:
            return None  # Archive counts may still include the removed questions.
        by_year = chapter.get("year_counts")
        if isinstance(by_year, dict):
            return sum(int(count) for year, count in by_year.items() if int(year) >= MIN_JEE_YEAR)
        years = chapter.get("years", [])
        if years and all(year >= MIN_JEE_YEAR for year in years):
            return chapter.get("count")
        return None

    def verified_counts():
        try:
            data = json.loads(storage.get(VERIFIED_COUNTS_KEY))
        except (FileNotFoundError, TypeError, ValueError, httpx.HTTPError):
            return {}
        if not isinstance(data, dict) or data.get("source_chapters_sha256") != source_fingerprint:
            return {}
        counts = data.get("chapters")
        if not isinstance(counts, dict):
            return {}
        return {
            key: sum(count for year, count in years.items() if int(year) >= MIN_JEE_YEAR)
            for key, years in counts.items()
            if key not in EXCLUDED_BY_CHAPTER and isinstance(years, dict) and all(
                year.isdecimal() and type(count) is int and count >= 0
                for year, count in years.items()
            )
        }

    chapters_missing_counts = [
        chapter["id"] for chapter in archive.get("chapters", [])
        if indexed_count(chapter) is None
        and (not chapter.get("years") or any(year >= MIN_JEE_YEAR for year in chapter["years"]))
    ]
    if chapters_missing_counts and (
        not count_cache or count_cache.get("fingerprint") != count_fingerprint
        or any(chapter_id not in count_cache.get("counts", {}) for chapter_id in chapters_missing_counts)
    ):
        with count_lock:
            count_cache = getattr(state, "jee_main_count_cache", None)
            cached_counts = (
                count_cache.get("counts", {})
                if count_cache and count_cache.get("fingerprint") == count_fingerprint
                else verified_counts()
            )
            missing = [chapter_id for chapter_id in chapters_missing_counts if chapter_id not in cached_counts]
            if missing:
                with ThreadPoolExecutor(max_workers=8) as executor:
                    cached_counts.update(zip(missing, executor.map(eligible_count, missing)))
            state.jee_main_count_cache = {
                "fingerprint": count_fingerprint,
                "counts": cached_counts,
            }
            count_cache = state.jee_main_count_cache
    derived_counts = count_cache.get("counts", {}) if count_cache else {}

    published = list(session.scalars(
        latest_packs(account.id).where(QuestionPack.set_id.like('jee-main-pi-%'))
    ))
    saved_set_ids = set(session.scalars(select(SavedLibraryItem.set_id).where(
        SavedLibraryItem.account_id == account.id, SavedLibraryItem.status == "saved"
    )))
    by_chapter = {}
    for pack in published:
        chapter_key = pack.set_id.removeprefix('jee-main-pi-')[:24]
        if not re.fullmatch(r'[a-f0-9]{24}', chapter_key):
            continue
        by_chapter.setdefault(chapter_key, []).append({
            **pack_view(pack), "saved": pack.set_id in saved_set_ids,
        })
    chapters = []
    for chapter in archive.get("chapters", []):
        original_years = chapter.get("years", [])
        years = [year for year in original_years if year >= MIN_JEE_YEAR]
        if original_years and not years:
            continue
        count = indexed_count(chapter)
        if count is None:
            count = derived_counts.get(chapter["id"])
        chapters.append({**chapter, "available": bool(chapter_branch(chapter)),
                         "branch": chapter_branch(chapter), "years": years, "count": count,
                         "library_packs": sorted(by_chapter.get(chapter["id"], []),
                                                 key=lambda item: item["set_id"])})
    # Older archives may have only aggregate counts, without per-year counts.
    # Return unknown instead of falsely reporting zero questions.
    total = (sum(chapter["count"] for chapter in chapters)
             if all(isinstance(chapter.get("count"), int) for chapter in chapters)
             else None)
    available = [chapter for chapter in chapters if chapter["available"]]
    available_total = (sum(chapter["count"] for chapter in available)
                       if all(isinstance(chapter.get("count"), int) for chapter in available) else None)
    return {**archive, "chapters": chapters, "total": total, "min_year": MIN_JEE_YEAR,
            "available_total": available_total, "available_chapters": len(available)}


def chapter_questions(request, chapter_id):
    archive = jee_main_catalog(request.app.state.storage)
    chapter = next((item for item in archive.get("chapters", []) if item["id"] == chapter_id), None)
    if chapter is None:
        raise HTTPException(404, "JEE Main chapter not found")
    if not chapter_branch(chapter):
        raise HTTPException(403, "Currently available: JEE Main organic and inorganic chemistry.")
    try:
        rows = json.loads(request.app.state.storage.get(f"jee-main-{chapter_id}.json"))
        return [row for row in rows if row["year"] >= MIN_JEE_YEAR
                and row["id"] not in EXCLUDED_QUESTION_IDS]
    except FileNotFoundError:
        raise HTTPException(404, "JEE Main chapter not found") from None


@router.get("/chapters/{chapter_id}/question")
def question(chapter_id: ChapterId, request: Request, _account: Student,
             year: int | None = Query(default=None, ge=MIN_JEE_YEAR, le=2100),
             index: int = Query(default=0, ge=0)):
    rows = chapter_questions(request, chapter_id)
    if year is not None:
        rows = [row for row in rows if row["year"] == year]
    if index >= len(rows):
        raise HTTPException(404, "JEE Main question not found")
    row = rows[index]
    try:
        annotations = json.loads(request.app.state.storage.get(ANNOTATIONS_KEY)).get("questions", {})
    except FileNotFoundError:
        annotations = {}
    metadata = annotations.get(row["id"], {})
    return {
        "index": index,
        "total": len(rows),
        "question": {**{key: row[key] for key in ("id", "paper", "year", "kind", "prompt", "options")},
                     "difficulty": metadata.get("difficulty", row.get("difficulty")),
                     "subtopic": metadata.get("subtopic", row.get("subtopic")),
                     "annotation_status": metadata.get("status")},
    }


def saved_check(draft, body, account, chapter_id):
    if (draft.student_account_id != account.id or draft.study_profile_id != body.profile_id
            or draft.content_snapshot.get("jee_archive", {}).get("chapter_id") != chapter_id
            or draft.question_order != [body.question_id] or draft.status != "completed"):
        raise HTTPException(409, "Answer identity conflicts with another practice attempt.")
    answer = draft.progress["responses"][0]
    if answer["selected_key"] != body.answer.strip() or answer["confidence"] != body.confidence:
        raise HTTPException(409, "This answer was already saved with different details.")
    question = draft.content_snapshot["questions"][0]
    correct = (Decimal(answer["selected_key"]) == Decimal(question["correct_key"])
               if not question["options"] else answer["selected_key"] == question["correct_key"])
    return {"correct": correct, "answer": question["correct_key"],
            "solution": question.get("explanation", ""), "attempt_id": str(draft.id),
            "study_profile_id": str(draft.study_profile_id), "topic": question["topic"],
            "difficulty": question["difficulty"]}


@router.post("/chapters/{chapter_id}/check")
def check(chapter_id: ChapterId, body: AnswerInput, request: Request, session: DB, account: Student):
    from backend.app.api.routes.practice import new_draft

    profile = owned(session, account, body.profile_id)
    session.execute(update(StudyProfile).where(StudyProfile.id == profile.id)
                    .values(updated_at=StudyProfile.updated_at))
    session.refresh(profile)
    previous = session.get(PracticeSession, body.attempt_id)
    if previous is not None:
        return saved_check(previous, body, account, chapter_id)
    if profile.status != "active":
        raise HTTPException(409, "Choose an active study profile to save this answer.")
    if session.scalar(select(Attempt.id).where(Attempt.device_attempt_id == body.attempt_id)):
        raise HTTPException(409, "Practice identity unavailable")
    snapshot = archive_question(request.app.state.storage, chapter_id, body.question_id)
    question = snapshot["questions"][0]
    answer = body.answer.strip()
    if not question["options"]:
        if not DECIMAL_INPUT.fullmatch(answer):
            raise HTTPException(422, "Enter a number, such as 12 or 0.5.")
    elif answer not in {option["key"] for option in question["options"]}:
        raise HTTPException(422, "Choose an answer option.")
    now = request.app.state.clock()
    started = now - timedelta(milliseconds=body.response_time_ms)
    # A fresh same-topic answer can also complete an eligible recovery/retention check.
    concepts, seen, _ = recovery_evidence(session, account, profile)
    key = concept_key(snapshot["set"], question)
    concept = concepts.get(key)
    if (concept and not seen.intersection(question_keys(snapshot["set"], question))
            and concept.check_due_at() is not None and started >= concept.check_due_at()):
        snapshot["recovery_concept"] = key
        snapshot["recovery_stage"] = concept.check_stage(key)
    pack = pinned_archive_pack(session, request.app.state.storage, snapshot, now)
    draft = new_draft(profile, pack, snapshot, body.attempt_id, started)
    draft.progress["responses"][0].update(selected_key=answer, confidence=body.confidence,
                                           response_time_ms=body.response_time_ms)
    draft.progress["phase"] = "submit_confirm"
    session.add(draft)
    try:
        session.flush()
        complete_practice(session, draft, 0, now)
        session.commit()
    except IntegrityError:
        session.rollback()
        previous = session.get(PracticeSession, body.attempt_id)
        if previous is None:
            raise HTTPException(409, "Practice identity unavailable") from None
        return saved_check(previous, body, account, chapter_id)
    return saved_check(draft, body, account, chapter_id)
