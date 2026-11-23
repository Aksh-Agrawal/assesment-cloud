"""Shared release scope. Missing or mixed chapters stay unavailable."""
import json
from pathlib import Path

CHAPTER_BRANCHES = json.loads((Path(__file__).resolve().parents[3] / "schemas" / "jee-release-scope.json").read_text())
EXCLUDED_BY_CHAPTER = json.loads((Path(__file__).resolve().parents[3] / "schemas" / "jee-excluded-questions.json").read_text())["chapters"]
EXCLUDED_QUESTION_IDS = frozenset(question_id for ids in EXCLUDED_BY_CHAPTER.values() for question_id in ids)
ANNOTATIONS_KEY = "jee-main-annotations.json"


def chapter_branch(chapter):
    if chapter.get("subject", "").casefold() not in {"chemistry", "jee main chemistry"}:
        return None
    return CHAPTER_BRANCHES.get(chapter.get("title", chapter.get("chapter", "")))
