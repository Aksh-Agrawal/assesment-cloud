"""Private student MCQs reuse immutable validated packs and existing delivery."""

import json
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from backend.app.api.routes.student import DB, Student
from backend.app.db.models import Chapter, ContentVersion, QuestionPack, QuestionSet, Subject
from backend.app.services.library import latest, pack_view
from shared.validator import PackValidationError, validate_pack_bytes

router = APIRouter(prefix="/api/v1/student/uploads", tags=["student uploads"])


def owned_set(session, account, set_id):
    row = session.scalar(
        select(QuestionSet)
        .where(QuestionSet.set_id == set_id, QuestionSet.owner_account_id == account.id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Question set not found")
    return row


async def validated_input(request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Upload a JSON question set (application/json).")
    data = await request.body()
    try:
        validate_pack_bytes(data)
        return json.loads(data)
    except PackValidationError as error:
        raise HTTPException(
            422,
            {
                "message": "Invalid question set",
                "errors": [
                    {"code": i.code, "path": i.path, "message": i.message} for i in error.issues
                ],
            },
        ) from None


def save_pack(session, storage, content, now, *, owner_id=None, existing=None):
    # Never accept a client-provided storage key or identity for new content.
    if existing is None:
        # Taxonomy is shared with staff; private titles/topics stay in private pack metadata.
        subject_name = "Student Practice" if owner_id is not None else content["set"]["subject"]
        chapter_name = (
            "Private Question Sets" if owner_id is not None else content["set"]["chapter"]
        )
        subject = session.scalar(select(Subject).where(Subject.name == subject_name))
        if subject is None:
            subject = Subject(name=subject_name)
            session.add(subject)
            session.flush()
        chapter = session.scalar(
            select(Chapter).where(Chapter.subject_id == subject.id, Chapter.name == chapter_name)
        )
        if chapter is None:
            chapter = Chapter(subject_id=subject.id, name=chapter_name)
            session.add(chapter)
            session.flush()
        existing = QuestionSet(
            set_id=content["set"]["id"],
            chapter_id=chapter.id,
            title=content["set"]["title"],
            owner_account_id=owner_id,
            archived=False,
        )
        session.add(existing)
        session.flush()
    data = json.dumps(content, ensure_ascii=False, allow_nan=False).encode()
    valid = validate_pack_bytes(data)
    meta = valid.question_set
    key = "pack-" + valid.sha256 + ".json"
    storage.put(key, data)
    pack = QuestionPack(
        set_id=meta.id,
        version=meta.version,
        title=meta.title,
        subject=meta.subject,
        chapter=meta.chapter,
        schema_version=valid.schema_version,
        question_count=len(meta.questions),
        sha256=valid.sha256,
        size_bytes=len(data),
        storage_path=key,
        is_active=True,
        created_at=now,
        published_at=now,
    )
    session.add(pack)
    session.flush()
    session.add(
        ContentVersion(
            set_id=meta.id,
            version=meta.version,
            state="PUBLISHED",
            data=data,
            pack_id=pack.id,
            created_at=now,
        )
    )
    existing.title = meta.title
    session.flush()
    return pack


@router.post("/preview")
async def preview(request: Request, account: Student):
    content = await validated_input(request)
    return {
        "title": content["set"]["title"],
        "questions": content["questions"],
        "visibility": "private",
    }


@router.post("", status_code=201)
async def create(request: Request, session: DB, account: Student):
    content = await validated_input(request)
    content["set"].update(id="student-" + uuid4().hex, version=1)
    pack = save_pack(
        session, request.app.state.storage, content, request.app.state.clock(), owner_id=account.id
    )
    session.commit()
    return {**pack_view(pack), "visibility": "private"}


@router.get("")
def list_uploads(session: DB, account: Student):
    from backend.app.db.models import LibrarySelection, ProfileContentDelivery
    from backend.app.services.library import selection_view
    rows = session.scalars(select(QuestionSet).where(QuestionSet.owner_account_id == account.id)).all()
    result = []
    for row in rows:
        selections = session.scalars(select(LibrarySelection).where(
            LibrarySelection.student_account_id == account.id, LibrarySelection.set_id == row.set_id)).all()
        pending = any(session.scalar(select(ProfileContentDelivery.id).where(
            ProfileContentDelivery.selection_id == selection.id,
            ProfileContentDelivery.operation == "remove", ProfileContentDelivery.status != "removed").limit(1))
            for selection in selections)
        if row.archived and not pending:
            continue
        pack = latest(session, row.set_id, account.id)
        if pack is None:
            pack = session.scalar(select(QuestionPack).where(QuestionPack.set_id == row.set_id)
                                  .order_by(QuestionPack.version.desc()).limit(1))
        if pack:
            result.append({**pack_view(pack), "visibility": "private", "removing": row.archived,
                           "operations": [selection_view(session, selection) for selection in selections]})
    return result



@router.get("/{set_id}")
def read(set_id: str, session: DB, account: Student):
    owned_set(session, account, set_id)
    version = session.scalar(
        select(ContentVersion)
        .where(ContentVersion.set_id == set_id)
        .order_by(ContentVersion.version.desc())
        .limit(1)
    )
    return json.loads(version.data)


@router.put("/{set_id}")
async def edit(set_id: str, request: Request, session: DB, account: Student):
    row = owned_set(session, account, set_id)
    if row.archived:
        raise HTTPException(409, "Archived question sets cannot be edited")
    content = await validated_input(request)
    previous = session.scalar(
        select(ContentVersion.version)
        .where(ContentVersion.set_id == set_id)
        .order_by(ContentVersion.version.desc())
        .limit(1)
    )
    content["set"].update(id=set_id, version=previous + 1)
    pack = save_pack(
        session, request.app.state.storage, content, request.app.state.clock(), existing=row
    )
    session.commit()
    return pack_view(pack)


@router.delete("/{set_id}")
def archive(set_id: str, request: Request, session: DB, account: Student):
    row = owned_set(session, account, set_id)
    row.archived = True
    from backend.app.services.device_operations import archive_selections
    archive_selections(session, account.id, set_id, request.app.state.clock())
    session.commit()
    return {"status": "archived", "message": "History and immutable versions retained."}
