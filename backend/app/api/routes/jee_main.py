"""Read-only, account-authenticated access to the locally imported JEE Main bank."""

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Lock
from typing import Annotated

import httpx
from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from backend.app.api.routes.student import DB, Student
from backend.app.db.models import QuestionPack, SavedLibraryItem
from backend.app.services.library import (
    JEE_MAIN_INDEX_KEY,
    jee_main_catalog,
    latest_packs,
    pack_view,
)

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


@router.get("")
def catalog(request: Request, session: DB, account: Student):
    archive = jee_main_catalog(request.app.state.storage)
    storage = request.app.state.storage
    source_fingerprint = hashlib.sha256(json.dumps(
        archive.get("chapters", []), sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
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
        return sum(row["year"] >= MIN_JEE_YEAR for row in rows)

    def indexed_count(chapter):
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
            if isinstance(years, dict) and all(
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
        not count_cache or count_cache.get("fingerprint") != source_fingerprint
        or any(chapter_id not in count_cache.get("counts", {}) for chapter_id in chapters_missing_counts)
    ):
        with count_lock:
            count_cache = getattr(state, "jee_main_count_cache", None)
            cached_counts = (
                count_cache.get("counts", {})
                if count_cache and count_cache.get("fingerprint") == source_fingerprint
                else verified_counts()
            )
            missing = [chapter_id for chapter_id in chapters_missing_counts if chapter_id not in cached_counts]
            if missing:
                with ThreadPoolExecutor(max_workers=8) as executor:
                    cached_counts.update(zip(missing, executor.map(eligible_count, missing)))
            state.jee_main_count_cache = {
                "fingerprint": source_fingerprint,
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
        chapters.append({**chapter, "years": years, "count": count,
                         "library_packs": sorted(by_chapter.get(chapter["id"], []),
                                                 key=lambda item: item["set_id"])})
    # Older archives may have only aggregate counts, without per-year counts.
    # Return unknown instead of falsely reporting zero questions.
    total = (sum(chapter["count"] for chapter in chapters)
             if all(isinstance(chapter.get("count"), int) for chapter in chapters)
             else None)
    return {**archive, "chapters": chapters, "total": total, "min_year": MIN_JEE_YEAR}


def chapter_questions(request, chapter_id):
    try:
        rows = json.loads(request.app.state.storage.get(f"jee-main-{chapter_id}.json"))
        return [row for row in rows if row["year"] >= MIN_JEE_YEAR]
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
    return {
        "index": index,
        "total": len(rows),
        "question": {key: row[key] for key in ("id", "paper", "year", "kind", "prompt", "options")},
    }


@router.post("/chapters/{chapter_id}/check")
def check(chapter_id: ChapterId, body: AnswerInput, request: Request, _account: Student):
    row = next((row for row in chapter_questions(request, chapter_id)
                if row["id"] == body.question_id), None)
    if row is None:
        raise HTTPException(404, "JEE Main question not found")
    answer = body.answer.strip()
    if row["kind"] == "numeric":
        if not DECIMAL_INPUT.fullmatch(answer):
            raise HTTPException(422, "Enter a number, such as 12 or 0.5.")
        correct = Decimal(answer) == Decimal(row["answer"])
    else:
        if answer not in {option["key"] for option in row["options"]}:
            raise HTTPException(422, "Choose an answer option.")
        correct = answer == row["answer"]
    return {"correct": correct, "answer": row["answer"], "solution": row["solution"]}
