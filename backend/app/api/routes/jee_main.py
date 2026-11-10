"""Read-only, account-authenticated access to the locally imported JEE Main bank."""

import json
import re
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.app.api.routes.student import Student
from backend.app.services.library import JEE_MAIN_INDEX_KEY, jee_main_catalog

router = APIRouter(prefix="/api/v1/student/jee-main", tags=["JEE Main"])
INDEX_KEY = JEE_MAIN_INDEX_KEY
ChapterId = Annotated[str, Path(pattern=r"^[a-f0-9]{24}$")]
DECIMAL_INPUT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    answer: str = Field(min_length=1, max_length=64)


@router.get("")
def catalog(request: Request, _account: Student):
    return jee_main_catalog(request.app.state.storage)


def chapter_questions(request, chapter_id):
    try:
        return json.loads(request.app.state.storage.get(f"jee-main-{chapter_id}.json"))
    except FileNotFoundError:
        raise HTTPException(404, "JEE Main chapter not found") from None


@router.get("/chapters/{chapter_id}/question")
def question(chapter_id: ChapterId, request: Request, _account: Student,
             year: int | None = Query(default=None, ge=1900, le=2100),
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
