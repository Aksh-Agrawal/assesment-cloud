"""Read-only, account-authenticated access to the locally imported JEE Main bank."""

import json
import re
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Request
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field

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
ChapterId = Annotated[str, Path(pattern=r"^[a-f0-9]{24}$")]
DECIMAL_INPUT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    answer: str = Field(min_length=1, max_length=64)


@router.get("")
def catalog(request: Request, session: DB, account: Student):
    archive = jee_main_catalog(request.app.state.storage)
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
        by_year = chapter.get("year_counts")
        if isinstance(by_year, dict):
            count = sum(int(count) for year, count in by_year.items() if int(year) >= MIN_JEE_YEAR)
        else:
            count = chapter.get("count") if len(years) == len(original_years) else None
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
