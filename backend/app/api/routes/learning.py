"""Owner-scoped resources/tasks and recipient-scoped submission APIs."""

import hashlib
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, select, update

from backend.app.api.routes.admin import DB, User
from backend.app.api.routes.student import Student, owned
from backend.app.db.models import (
    AssignmentSubmission,
    InstituteAssignment,
    PersonalStudyTask,
    ResourceCollection,
    ResourceCollectionItem,
    SourceAsset,
    SubmissionRevisionAsset,
)
from backend.app.services import assignment_work as work
from backend.app.services import learning_resources as resources
from backend.app.services.document_import import MAX_BYTES
from backend.app.services.import_jobs import profile_for
from backend.app.services.import_jobs import view as import_view
from backend.app.services.institutes import require_staff
from backend.app.services.library import latest
from backend.app.services.pairing import _aware

router = APIRouter(tags=["resources and assignments"])
S = "/api/v1/student"
T = "/api/v1/admin/institutes/{institute_id}"
P = S + "/profiles/{profile_id}/work/{assignment_id}"
A = T + "/assignments/{assignment_id}"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @field_validator("title", "name", check_fields=False)
    @classmethod
    def meaningful_name(cls, value):
        if not value.strip():
            raise ValueError("Enter a name or title")
        return value.strip()


class ResourceInput(Input):
    request_key: str | None = Field(default=None, min_length=8, max_length=100)
    revision: int = Field(default=1, ge=1)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    notes: str = Field(default="", max_length=100000)
    resource_type: Literal["document", "notes", "worksheet", "formula_sheet", "reference", "image", "spreadsheet"] = "document"
    profile_ids: list[UUID] = Field(default_factory=list, max_length=20)
    asset_ids: list[UUID] = Field(default_factory=list, max_length=20)
    metadata: dict[str, str] = Field(default_factory=dict, max_length=10)
    status: Literal["active", "archived"] = "active"

    @field_validator("metadata")
    @classmethod
    def metadata_fields(cls, value):
        if any(k not in {"exam", "subject", "chapter", "topic", "language", "tags"} or len(v) > 255 for k, v in value.items()):
            raise ValueError("Use educational metadata up to 255 characters per field")
        return value


class TaskInput(Input):
    revision: int = Field(default=1, ge=1)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    study_profile_id: UUID | None = None
    resource_id: UUID | None = None
    set_id: str | None = Field(default=None, max_length=100)
    due_at: datetime | None = None
    priority: Literal["low", "normal", "high"] = "normal"
    status: Literal["not_started", "in_progress", "completed", "archived"] = "not_started"

    @field_validator("due_at")
    @classmethod
    def timezone(cls, value):
        if value and value.utcoffset() is None:
            raise ValueError("Include a timezone")
        return value


class SubmissionDraft(Input):
    text: str = Field(default="", max_length=50000)
    asset_ids: list[UUID] = Field(default_factory=list, max_length=10)
    resource_ids: list[UUID] = Field(default_factory=list, max_length=10)


class SaveSubmission(Input):
    revision: int = Field(ge=1)
    draft: SubmissionDraft


class Submit(Input):
    revision: int = Field(ge=1)
    request_key: str = Field(min_length=8, max_length=100)


class Review(Input):
    revision_id: UUID
    request_key: str = Field(min_length=8, max_length=100)
    action: Literal["under_review", "reviewed", "returned"]
    notes: str = Field(default="", max_length=10000)
    score: float | None = Field(default=None, ge=0)


async def upload_source(request, session, file, key, *, owner_id=None, staff_id=None):
    data = bytearray()
    while chunk := await file.read(64 * 1024):
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Choose a file under 20 MB")
        data.extend(chunk)
    asset = resources.store_source(session, request.app.state.storage, file.filename or "upload",
        bytes(data), key, request.app.state.clock(), owner_id=owner_id, staff_id=staff_id)
    return resources.asset_view(asset)


@router.get(S + "/learning-contract")
def contract(account: Student):
    return resources.CONTRACT


@router.post(S + "/resource-files", status_code=201)
async def resource_file(request: Request, session: DB, account: Student,
    file: UploadFile = File(...), idempotency_key: str = Header(alias="Idempotency-Key")):
    return await upload_source(request, session, file, idempotency_key, owner_id=account.id)


@router.post(T + "/assignment-files", status_code=201)
async def teaching_file(institute_id: UUID, request: Request, session: DB, user: User,
    file: UploadFile = File(...), idempotency_key: str = Header(alias="Idempotency-Key")):
    require_staff(session, user, institute_id)
    return await upload_source(request, session, file, idempotency_key, staff_id=user.id)


@router.get(T + "/assignment-files")
def teaching_files(institute_id: UUID, session: DB, user: User, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    require_staff(session, user, institute_id)
    rows = session.scalars(select(SourceAsset).where(SourceAsset.owner_staff_id == user.id,
        SourceAsset.retention_state == "retained").order_by(SourceAsset.created_at.desc()).offset(offset).limit(limit+1)).all()
    return dict(items=[resources.asset_view(a) for a in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None)


@router.get(T + "/work")
def teaching_assignments(institute_id: UUID, session: DB, user: User, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    require_staff(session, user, institute_id)
    rows = session.scalars(select(InstituteAssignment).where(InstituteAssignment.institute_id == institute_id)
                          .order_by(InstituteAssignment.created_at.desc(), InstituteAssignment.id).offset(offset).limit(limit+1)).all()
    ids = [a.id for a in rows[:limit]]
    counts = {}
    if ids:
        for aid, state, count in session.execute(work.recipient_query().with_only_columns(
            InstituteAssignment.id, AssignmentSubmission.status, func.count()).outerjoin(AssignmentSubmission,
            (AssignmentSubmission.assignment_id == InstituteAssignment.id) & (AssignmentSubmission.study_profile_id == work.StudyProfile.id))
            .where(InstituteAssignment.id.in_(ids)).group_by(InstituteAssignment.id, AssignmentSubmission.status)):
            counts.setdefault(aid, {})[state or "not_submitted"] = count
    return dict(items=[{**work.assignment_view(a), "submission_counts": counts.get(a.id, {})} for a in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None)


@router.get(S + "/resources")
def resource_list(session: DB, account: Student, profile_id: UUID | None = None,
    search: str = Query("", max_length=200), subject: str = Query("", max_length=64),
    resource_type: str = Query("", max_length=32), status: Literal["active", "archived"] = "active",
    collection_id: UUID | None = None, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    return resources.list_resources(session, account.id, profile_id=profile_id, search=search,
        subject=subject, kind=resource_type, status=status, collection_id=collection_id, offset=offset, limit=limit)


@router.post(S + "/resources", status_code=201)
def create_resource(body: ResourceInput, request: Request, session: DB, account: Student):
    if not body.asset_ids and not body.notes.strip():
        raise HTTPException(422, "Attach a file or write study notes")
    return resources.save_resource(session, account.id, body, request.app.state.clock())


@router.get(S + "/resources/{resource_id}")
def read_resource(resource_id: UUID, session: DB, account: Student):
    return resources.resource_view(session, resources.resource_for(session, account.id, resource_id), detail=True)


@router.put(S + "/resources/{resource_id}")
def edit_resource(resource_id: UUID, body: ResourceInput, request: Request, session: DB, account: Student):
    return resources.save_resource(session, account.id, body, request.app.state.clock(),
                                   resources.resource_for(session, account.id, resource_id))


@router.post(S + "/resources/{resource_id}/convert")
def convert_resource(resource_id: UUID, request: Request, session: DB, account: Student,
                     idempotency_key: str = Header(alias="Idempotency-Key")):
    row = resources.resource_for(session, account.id, resource_id, active=True)
    job = resources.convert_resource(session, account.id, row, idempotency_key, request.app.state.clock())
    return import_view(session, job)


def file_response(request, asset, preview=False):
    try:
        data = request.app.state.storage.get(asset.storage_key)
        if hashlib.sha256(data).hexdigest() != asset.sha256:
            raise ValueError()
    except Exception:
        raise HTTPException(503, "This file could not be verified. Try downloading later.") from None
    inline = preview and asset.mime_type in {"application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain"}
    return Response(data, media_type=asset.mime_type, headers={
        "Content-Disposition": ("inline" if inline else "attachment") + '; filename="document.' + asset.format + '"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


@router.get(S + "/resources/{resource_id}/files/{asset_id}")
def resource_download(resource_id: UUID, asset_id: UUID, request: Request, session: DB, account: Student, preview: bool = False):
    row = resources.resource_for(session, account.id, resource_id)
    asset = next((a for a in resources.resource_sources(session, row) if a.id == asset_id), None)
    if not asset:
        raise HTTPException(404, "Resource file not found")
    return file_response(request, asset, preview)


class CollectionInput(Input):
    name: str = Field(min_length=1, max_length=100)


@router.get(S + "/resource-collections")
def collections(session: DB, account: Student, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    rows = session.scalars(select(ResourceCollection).where(ResourceCollection.owner_account_id == account.id)
                           .order_by(ResourceCollection.name, ResourceCollection.id).offset(offset).limit(limit+1)).all()
    return dict(items=[dict(id=str(c.id), name=c.name) for c in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None)


@router.post(S + "/resource-collections", status_code=201)
def create_collection(body: CollectionInput, request: Request, session: DB, account: Student):
    row = session.scalar(select(ResourceCollection).where(ResourceCollection.owner_account_id == account.id, ResourceCollection.name == body.name))
    if not row:
        row = ResourceCollection(id=uuid4(), owner_account_id=account.id, name=body.name, created_at=request.app.state.clock())
        session.add(row)
        session.commit()
    return dict(id=str(row.id), name=row.name)


@router.put(S + "/resource-collections/{collection_id}/items/{resource_id}")
def collect(collection_id: UUID, resource_id: UUID, session: DB, account: Student):
    resources.collection_for(session, account.id, collection_id)
    resources.resource_for(session, account.id, resource_id)
    if not session.get(ResourceCollectionItem, (collection_id, resource_id)):
        session.add(ResourceCollectionItem(collection_id=collection_id, resource_id=resource_id))
        session.commit()
    return {"status": "saved"}


@router.delete(S + "/resource-collections/{collection_id}/items/{resource_id}")
def uncollect(collection_id: UUID, resource_id: UUID, session: DB, account: Student):
    resources.collection_for(session, account.id, collection_id)
    resources.resource_for(session, account.id, resource_id)
    session.execute(delete(ResourceCollectionItem).where(ResourceCollectionItem.collection_id == collection_id,
                                                        ResourceCollectionItem.resource_id == resource_id))
    session.commit()
    return {"status": "removed"}


def task_view(row):
    value = {key: getattr(row, key) for key in ("id", "title", "description", "priority", "status", "study_profile_id",
            "resource_id", "set_id", "due_at", "completed_at", "revision", "created_at", "updated_at")}
    for key in ("due_at", "completed_at", "created_at", "updated_at"):
        if value[key] is not None:
            value[key] = _aware(value[key])
    return value


@router.get(S + "/study-tasks")
def tasks(session: DB, account: Student, profile_id: UUID | None = None, status: str | None = None,
          offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    query = select(PersonalStudyTask).where(PersonalStudyTask.owner_account_id == account.id)
    if profile_id:
        profile_for(session, account.id, profile_id)
        query = query.where(PersonalStudyTask.study_profile_id == profile_id)
    if status:
        query = query.where(PersonalStudyTask.status == status)
    rows = session.scalars(query.order_by(PersonalStudyTask.created_at.desc(), PersonalStudyTask.id).offset(offset).limit(limit+1)).all()
    return dict(items=[task_view(r) for r in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None)


def save_task(session, account, body, now, task_id=None):
    if body.study_profile_id:
        profile_for(session, account.id, body.study_profile_id)
    if body.resource_id:
        resources.resource_for(session, account.id, body.resource_id, active=True)
    if body.set_id and latest(session, body.set_id, account.id) is None:
        raise HTTPException(404, "Question set unavailable")
    values = body.model_dump(exclude={"revision"})
    if task_id:
        row = session.scalar(select(PersonalStudyTask).where(PersonalStudyTask.id == task_id,
                             PersonalStudyTask.owner_account_id == account.id).with_for_update())
        if row is None:
            raise HTTPException(404, "Study task not found")
        values["completed_at"] = (row.completed_at or now) if body.status == "completed" else row.completed_at if body.status == "archived" else None
        changed = session.execute(update(PersonalStudyTask).where(PersonalStudyTask.id == row.id,
            PersonalStudyTask.revision == body.revision).values(**values, revision=body.revision+1, updated_at=now))
        if changed.rowcount != 1:
            raise HTTPException(409, "Task changed elsewhere. Reload before saving.")
    else:
        row = PersonalStudyTask(id=uuid4(), owner_account_id=account.id, **values, revision=1,
            completed_at=now if body.status == "completed" else None, created_at=now, updated_at=now)
        session.add(row)
    session.commit()
    session.refresh(row)
    return task_view(row)


@router.post(S + "/study-tasks", status_code=201)
def create_task(body: TaskInput, request: Request, session: DB, account: Student):
    return save_task(session, account, body, request.app.state.clock())


@router.put(S + "/study-tasks/{task_id}")
def edit_task(task_id: UUID, body: TaskInput, request: Request, session: DB, account: Student):
    return save_task(session, account, body, request.app.state.clock(), task_id)


@router.get(S + "/profiles/{profile_id}/work")
def assignment_list(profile_id: UUID, request: Request, session: DB, account: Student,
    status: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    return work.student_work(session, account.id, profile_id, request.app.state.clock(), status=status, offset=offset, limit=limit)


@router.get(P)
def assignment_detail(profile_id: UUID, assignment_id: UUID, request: Request, session: DB, account: Student):
    a, _, _, institute = work.student_assignment(session, account.id, profile_id, assignment_id, request.app.state.clock(), available=False)
    value = work.assignment_view(a, institute.name)
    value["available"] = _aware(a.available_from) <= request.app.state.clock()
    value["files"] = [resources.asset_view(f) for f in work.assignment_files(session, a.id)] if value["available"] else []
    if a.pack_id:
        from backend.app.db.models import QuestionPack
        pack = session.get(QuestionPack, a.pack_id)
        value.update(set_id=pack.set_id, version=pack.version)
    sub = session.scalar(select(AssignmentSubmission).where(AssignmentSubmission.assignment_id == a.id,
                         AssignmentSubmission.owner_account_id == account.id, AssignmentSubmission.study_profile_id == profile_id))
    value["submission"] = work.submission_view(session, sub)
    return value


@router.get(P + "/files/{asset_id}")
def assignment_download(profile_id: UUID, assignment_id: UUID, asset_id: UUID, request: Request, session: DB, account: Student, preview: bool = False):
    work.student_assignment(session, account.id, profile_id, assignment_id, request.app.state.clock())
    asset = next((a for a in work.assignment_files(session, assignment_id) if a.id == asset_id), None)
    if asset is None:
        raise HTTPException(404, "Assignment file not found")
    return file_response(request, asset, preview)


@router.put(P + "/submission")
def save_submission(profile_id: UUID, assignment_id: UUID, body: SaveSubmission, request: Request, session: DB, account: Student):
    row = work.save_draft(session, account.id, profile_id, assignment_id, body, request.app.state.clock())
    return work.submission_view(session, row)


@router.post(P + "/submission/submit")
def submit_work(profile_id: UUID, assignment_id: UUID, body: Submit, request: Request, session: DB, account: Student):
    row = work.submit(session, account.id, profile_id, assignment_id, body, request.app.state.clock())
    return work.submission_view(session, row)


@router.get(S + "/profiles/{profile_id}/submissions")
def submission_history(profile_id: UUID, session: DB, account: Student, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    owned(session, account, profile_id)
    rows = session.execute(select(AssignmentSubmission, InstituteAssignment.title).join(InstituteAssignment,
        InstituteAssignment.id == AssignmentSubmission.assignment_id).where(AssignmentSubmission.owner_account_id == account.id,
        AssignmentSubmission.study_profile_id == profile_id, AssignmentSubmission.latest_number > 0)
        .order_by(AssignmentSubmission.updated_at.desc()).offset(offset).limit(limit+1)).all()
    return dict(items=[dict(id=str(s.id), title=title, assignment_id=str(s.assignment_id), status=s.status,
                revision=s.revision) for s, title in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None)


def owned_submission(session, owner_id, submission_id):
    row = session.scalar(select(AssignmentSubmission).where(AssignmentSubmission.id == submission_id,
                         AssignmentSubmission.owner_account_id == owner_id))
    if row is None:
        raise HTTPException(404, "Submission not found")
    return row


@router.get(S + "/submissions/{submission_id}")
def historical_submission(submission_id: UUID, session: DB, account: Student, revision_offset: int = Query(0, ge=0), revision_limit: int = Query(10, ge=1, le=50)):
    return work.submission_view(session, owned_submission(session, account.id, submission_id), revision_offset=revision_offset, revision_limit=revision_limit)


@router.get(S + "/submissions/{submission_id}/files/{asset_id}")
def student_submission_file(submission_id: UUID, asset_id: UUID, request: Request, session: DB, account: Student, preview: bool = False):
    row = owned_submission(session, account.id, submission_id)
    return submitted_file(request, session, row, asset_id, preview)


def submitted_file(request, session, submission, asset_id, preview=False):
    from backend.app.db.models import SubmissionRevision
    asset = session.scalar(select(SourceAsset).join(SubmissionRevisionAsset, SubmissionRevisionAsset.asset_id == SourceAsset.id)
        .join(SubmissionRevision, SubmissionRevision.id == SubmissionRevisionAsset.revision_id)
        .where(SubmissionRevision.submission_id == submission.id, SourceAsset.id == asset_id, SourceAsset.retention_state == "retained").limit(1))
    if asset is None:
        raise HTTPException(404, "Submitted file not found")
    return file_response(request, asset, preview)


@router.post(A + "/publish")
def publish_assignment(institute_id: UUID, assignment_id: UUID, session: DB, user: User):
    row = work.staff_assignment(session, user, institute_id, assignment_id)
    if row.status not in {"draft", "active"}:
        raise HTTPException(409, "Assignment cannot be published")
    row.status = "active"
    session.commit()
    return work.assignment_view(row)


@router.get(A + "/work")
def teacher_assignment(institute_id: UUID, assignment_id: UUID, session: DB, user: User):
    row = work.staff_assignment(session, user, institute_id, assignment_id)
    return {**work.assignment_view(row), "files": [resources.asset_view(f) for f in work.assignment_files(session, row.id)]}


@router.get(A + "/files/{asset_id}")
def teacher_assignment_file(institute_id: UUID, assignment_id: UUID, asset_id: UUID, request: Request, session: DB, user: User, preview: bool = False):
    work.staff_assignment(session, user, institute_id, assignment_id)
    asset = next((a for a in work.assignment_files(session, assignment_id) if a.id == asset_id), None)
    if asset is None:
        raise HTTPException(404, "Assignment file not found")
    return file_response(request, asset, preview)


@router.get(A + "/submissions")
def teacher_submissions(institute_id: UUID, assignment_id: UUID, session: DB, user: User, status: str | None = None,
    offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
    return work.teacher_queue(session, user, institute_id, assignment_id, status=status, offset=offset, limit=limit)


@router.get(A + "/submissions/{submission_id}")
def teacher_submission(institute_id: UUID, assignment_id: UUID, submission_id: UUID, session: DB, user: User, revision_offset: int = Query(0, ge=0), revision_limit: int = Query(10, ge=1, le=50)):
    _, row = work.staff_submission(session, user, institute_id, assignment_id, submission_id)
    return work.submission_view(session, row, staff=True, revision_offset=revision_offset, revision_limit=revision_limit)


@router.get(A + "/submissions/{submission_id}/files/{asset_id}")
def teacher_submission_file(institute_id: UUID, assignment_id: UUID, submission_id: UUID, asset_id: UUID, request: Request,
    session: DB, user: User, preview: bool = False):
    _, row = work.staff_submission(session, user, institute_id, assignment_id, submission_id)
    return submitted_file(request, session, row, asset_id, preview)


@router.post(A + "/submissions/{submission_id}/feedback")
def teacher_feedback(institute_id: UUID, assignment_id: UUID, submission_id: UUID, body: Review, request: Request, session: DB, user: User):
    row = work.review(session, user, institute_id, assignment_id, submission_id, body, request.app.state.clock())
    return work.submission_view(session, row, staff=True)
