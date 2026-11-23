"""Pin JEE question labels and archive questions into the normal practice domain."""

import json
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.app.db.models import QuestionPack
from backend.app.services.jee_scope import (
    ANNOTATIONS_KEY,
    EXCLUDED_QUESTION_IDS,
    chapter_branch,
)
from shared.validator import validate_pack_bytes

ARCHIVE_PREFIX = "jee-archive:"


def annotations(storage):
    try:
        return json.loads(storage.get(ANNOTATIONS_KEY)).get("questions", {})
    except FileNotFoundError:
        return {}


def labels(row, chapter, metadata=None):
    metadata = metadata or {}
    topic = (metadata.get("subtopic") or row.get("subtopic") or row.get("topic")
             or row.get("concept") or chapter["title"])
    difficulty = metadata.get("difficulty", row.get("difficulty", 3))
    if (not isinstance(topic, str) or not topic.strip() or len(topic.strip()) > 200
            or type(difficulty) is not int or not 1 <= difficulty <= 5):
        raise ValueError("Invalid JEE learning labels")
    return {"topic": topic.strip(), "difficulty": difficulty,
            "status": metadata.get("status", row.get("annotation_status", "source"))}


def enrich_snapshot(snapshot, mapping):
    """Apply current annotations only to a newly created practice snapshot."""
    if not snapshot["set"]["subject"].casefold().startswith("jee main "):
        return snapshot
    chapter = {"title": snapshot["set"]["chapter"]}
    pinned = {}
    enriched = []
    for question in snapshot["questions"]:
        metadata = mapping.get(question["id"])
        if metadata:
            tag = labels(question, chapter, metadata)
            pinned[question["id"]] = tag
            question = {**question, "topic": tag["topic"], "difficulty": tag["difficulty"]}
        enriched.append(question)
    return {**snapshot, "questions": enriched, "jee_labels": pinned} if pinned else snapshot


def archive_rows(storage, chapter_id):
    try:
        index = json.loads(storage.get("jee-main-index.json"))
        chapter = next((item for item in index.get("chapters", []) if item["id"] == chapter_id), None)
        if chapter is None:
            raise HTTPException(404, "JEE Main chapter not found")
        if not chapter_branch(chapter):
            raise HTTPException(403, "Currently available: JEE Main organic and inorganic chemistry.")
        rows = json.loads(storage.get(f"jee-main-{chapter_id}.json"))
    except FileNotFoundError:
        raise HTTPException(404, "JEE Main chapter not found") from None
    return chapter, [row for row in rows if row["year"] >= 2018 and row["id"] not in EXCLUDED_QUESTION_IDS]


def archive_snapshot(chapter, row, mapping):
    tag = labels(row, chapter, mapping.get(row["id"]))
    question = {
        "id": row["id"], "position": 1, "topic": tag["topic"], "difficulty": tag["difficulty"],
        "question_text": row["prompt"], "options": row["options"],
        "correct_key": format(Decimal(row["answer"]), "f") if row["kind"] == "numeric" else row["answer"],
        "media_ref": None,
    }
    if row.get("solution"):
        question["explanation"] = row["solution"]
    return {
        "schema_version": 2,
        "set": {"id": "jee-main-archive-" + chapter["id"], "version": 1,
                "title": ("JEE Main - " + chapter["title"])[:200],
                "subject": "JEE Main " + chapter["subject"], "chapter": chapter["title"],
                "marking": {"correct": 4, "wrong": -1, "skip": 0}},
        "questions": [question],
        "jee_archive": {"chapter_id": chapter["id"], "paper": row["paper"], "year": row["year"]},
        "jee_labels": {row["id"]: tag},
    }


def archive_question(storage, chapter_id, question_id):
    chapter, rows = archive_rows(storage, chapter_id)
    row = next((row for row in rows if row["id"] == question_id), None)
    if row is None:
        raise HTTPException(404, "JEE Main question not found")
    return archive_snapshot(chapter, row, annotations(storage))


def pinned_archive_pack(session, storage, snapshot, now):
    """Deduplicate private archive pins without publishing them to the Library.

    QuestionPack supplies the existing non-null practice FK. These pins have no
    QuestionSet/ContentVersion/publication, so discovery cannot expose them.
    Learner history retains its own complete snapshot.
    """
    content = {key: value for key, value in snapshot.items() if key not in {"jee_archive", "jee_labels", "recovery_concept", "recovery_stage"}}
    raw = json.dumps(content, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()
    digest = sha256(raw).hexdigest()
    key = f"jee-archive-pin-{digest}.json"
    pack = session.scalar(select(QuestionPack).where(QuestionPack.storage_path == key))
    if pack is not None:
        return pack
    validate_pack_bytes(raw)
    storage.put(key, raw)
    pack = QuestionPack(
        set_id="jee-main-web-" + digest[:48], version=1,
        title=content["set"]["title"], subject=content["set"]["subject"], chapter=content["set"]["chapter"],
        schema_version=2, question_count=1, sha256=digest, size_bytes=len(raw), storage_path=key,
        is_active=True, published_at=now, created_at=now,
    )
    try:
        with session.begin_nested():
            session.add(pack)
            session.flush()
    except IntegrityError:
        pack = session.scalar(select(QuestionPack).where(QuestionPack.storage_path == key))
        if pack is None:
            raise
    return pack
