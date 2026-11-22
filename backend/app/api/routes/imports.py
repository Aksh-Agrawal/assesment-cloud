"""One import contract for desktop accounts and narrowly scoped QR sessions."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from backend.app.api.routes.student import DB, Student
from backend.app.db.models import ContentImportJob, SourceAsset
from backend.app.services import import_jobs as jobs
from backend.app.services.document_import import ALIASES, MAX_BYTES, ImportFailure

router = APIRouter(tags=["content imports"])
PREFIX = "/api/v1/student/profiles/{profile_id}/imports"
MOBILE = "/api/v1/mobile-upload/{token}/imports"


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", min_length=3, max_length=100)
    position: int = Field(default=1, ge=1, le=500)
    question_text: str = Field(default="", max_length=12000)
    question_type: Literal["mcq", "numeric", "descriptive"] = "mcq"
    options: list[dict[str, str]] = Field(default_factory=list, max_length=4)
    correct_key: str = Field(default="", max_length=64)
    explanation: str = Field(default="", max_length=12000)
    subject: str = Field(default="", max_length=64)
    chapter: str = Field(default="", max_length=200)
    topic: str = Field(default="", max_length=200)
    difficulty: int = Field(default=1, ge=1, le=5)
    source_filename: str = Field(default="", max_length=255)
    source_page: int | None = Field(default=None, ge=1)
    source_number: str = Field(default="", max_length=40)
    warnings: list[str] = Field(default_factory=list, max_length=30)
    reviewed: bool = False
    media_ids: list[str] = Field(default_factory=list, max_length=10)


class Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=200)
    subject: str = Field(default="", max_length=64)
    chapter: str = Field(default="", max_length=200)
    exam_context: str = Field(default="", max_length=100)
    language: str = Field(default="", max_length=64)
    source: str = Field(default="My upload", max_length=255)
    marking: dict[str, float] | None = None


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metadata: Metadata
    questions: list[Candidate] = Field(max_length=500)
    source_text: str = Field(default="", max_length=100000)
    headers: list[str] = Field(default_factory=list, max_length=128)


class SaveInput(BaseModel):
    revision: int = Field(ge=1)
    draft: Draft


class PublishInput(BaseModel):
    revision: int = Field(ge=1)
    mode: Literal["assessment", "resource"] = "assessment"


class RetryInput(BaseModel):
    revision: int = Field(ge=1)
    mapping: dict[str, str] | None = None


def mobile_context(request, session, token):
    from backend.app.api.routes.mobile_upload import _get_active_session_by_token

    return _get_active_session_by_token(request, session, token)


async def accept_files(files, answer_keys):
    result, total = [], 0
    if len(files) + len(answer_keys) > 10:
        raise HTTPException(413, "Choose at most 10 files")
    for role, selected in (("document", files), ("answer_key", answer_keys)):
        for file in selected:
            data = bytearray()
            while chunk := await file.read(64 * 1024):
                total += len(chunk)
                if total > MAX_BYTES:
                    raise HTTPException(413, "Choose files totaling 20 MB or less")
                data.extend(chunk)
            result.append((file.filename or "upload", bytes(data), role))
    return result


async def new_import(
    request, session, owner, profile_id, key, files, answer_keys, mapping, mobile_id=None
):
    try:
        columns = json.loads(mapping)
        if not isinstance(columns, dict) or any(
            k not in ALIASES or not isinstance(v, str) for k, v in columns.items()
        ):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Choose valid spreadsheet column mappings") from None
    try:
        job = jobs.create_job(
            session,
            request.app.state.storage,
            owner,
            profile_id,
            await accept_files(files, answer_keys),
            key,
            request.app.state.clock(),
            mobile_session_id=mobile_id,
            mapping=columns,
        )
    except ImportFailure as error:
        raise HTTPException(422, {"code": error.code, "message": error.message}) from None
    return jobs.view(session, job)


@router.post(PREFIX, status_code=201)
async def create_import(
    profile_id: UUID,
    request: Request,
    session: DB,
    account: Student,
    files: list[UploadFile] = File(default=[]),
    answer_keys: list[UploadFile] = File(default=[]),
    mapping: str = Form(default="{}"),
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    return await new_import(
        request, session, account.id, profile_id, idempotency_key, files, answer_keys, mapping
    )


@router.get(PREFIX)
def list_imports(
    profile_id: UUID,
    session: DB,
    account: Student,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
):
    jobs.profile_for(session, account.id, profile_id)
    return import_summaries(session, account.id, profile_id, offset, limit)


def import_summaries(session, owner_id, profile_id, offset, limit, mobile_session_id=None):
    query = select(ContentImportJob).where(
        ContentImportJob.owner_account_id == owner_id,
        ContentImportJob.study_profile_id == profile_id,
    )
    if mobile_session_id is not None:
        query = query.where(ContentImportJob.mobile_session_id == mobile_session_id)
    rows = session.scalars(
        query
        .order_by(ContentImportJob.created_at.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "items": [
            {
                "id": str(j.id),
                "title": j.draft["metadata"]["title"],
                "status": j.status,
                "question_count": len(j.draft["questions"]),
                "result_set_id": j.result_set_id,
            }
            for j in rows[:limit]
        ],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


@router.get(PREFIX + "/{job_id}")
def read_import(profile_id: UUID, job_id: UUID, session: DB, account: Student):
    return jobs.view(session, jobs.job_for(session, account.id, job_id, profile_id))


@router.put(PREFIX + "/{job_id}")
def save_import(
    profile_id: UUID, job_id: UUID, body: SaveInput, request: Request, session: DB, account: Student
):
    job = jobs.job_for(session, account.id, job_id, profile_id)
    jobs.update_draft(
        session, job, body.revision, body.draft.model_dump(), request.app.state.clock()
    )
    return jobs.view(session, job)


def publish(request, session, job, body):
    try:
        jobs.publish_job(
            session,
            request.app.state.storage,
            job,
            request.app.state.clock(),
            resource=body.mode == "resource",
            revision=body.revision,
        )
    except HTTPException:
        raise
    except Exception:
        session.rollback()
        raise HTTPException(
            503, "Publication could not finish. Your draft is safe. Retry saving."
        ) from None
    return jobs.view(session, job)


@router.post(PREFIX + "/{job_id}/publish")
def publish_import(
    profile_id: UUID,
    job_id: UUID,
    body: PublishInput,
    request: Request,
    session: DB,
    account: Student,
):
    return publish(request, session, jobs.job_for(session, account.id, job_id, profile_id), body)


def retry(session, job, body, now):
    if job.status not in {"failed", "needs_review"} or job.revision != body.revision:
        raise HTTPException(409, "This import cannot be retried in its current state")
    if job.correction_count:
        raise HTTPException(
            409,
            "This draft has saved corrections. Start another import to extract again; your corrections are preserved.",
        )
    if job.retry_count >= 3:
        raise HTTPException(
            409, "Three processing retries were used. Save a resource or start a new import."
        )
    if body.mapping is not None:
        if any(k not in ALIASES or len(v) > 200 for k, v in body.mapping.items()):
            raise HTTPException(422, "Invalid column mapping")
        job.settings = {**job.settings, "mapping": body.mapping}
    job.retry_count += 1
    job.status, job.error_code, job.error_message = "queued", None, None
    job.revision += 1
    job.updated_at = now
    session.commit()
    return jobs.view(session, job)


@router.post(PREFIX + "/{job_id}/retry")
def retry_import(
    profile_id: UUID,
    job_id: UUID,
    body: RetryInput,
    request: Request,
    session: DB,
    account: Student,
):
    return retry(
        session,
        jobs.job_for(session, account.id, job_id, profile_id),
        body,
        request.app.state.clock(),
    )


def cancel(session, job, now):
    if job.status in {"published", "resource"}:
        raise HTTPException(409, "Saved content cannot be cancelled")
    session.execute(
        update(ContentImportJob)
        .where(ContentImportJob.id == job.id)
        .values(
            status="cancelled",
            lease_token=None,
            updated_at=now,
            revision=ContentImportJob.revision + 1,
        )
    )
    session.commit()
    session.refresh(job)
    return jobs.view(session, job)


@router.post(PREFIX + "/{job_id}/cancel")
def cancel_import(profile_id: UUID, job_id: UUID, request: Request, session: DB, account: Student):
    return cancel(
        session, jobs.job_for(session, account.id, job_id, profile_id), request.app.state.clock()
    )


def download_asset(request, session, job, asset_id):
    import hashlib
    asset = session.scalar(
        select(SourceAsset).where(
            SourceAsset.id == asset_id,
            SourceAsset.job_id == job.id,
            SourceAsset.owner_account_id == job.owner_account_id,
            SourceAsset.retention_state == "retained",
        )
    )
    if asset is None:
        raise HTTPException(404, "Source file not found")
    try:
        data = request.app.state.storage.get(asset.storage_key)
        if hashlib.sha256(data).hexdigest() != asset.sha256:
            raise ValueError("Source hash mismatch")
    except Exception:
        raise HTTPException(503, "Source file is temporarily unavailable") from None
    return Response(
        data,
        media_type=asset.mime_type,
        headers={
            "Content-Disposition": 'attachment; filename="source.' + asset.format + '"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.get(PREFIX + "/{job_id}/assets/{asset_id}")
def source_asset(
    profile_id: UUID, job_id: UUID, asset_id: UUID, request: Request, session: DB, account: Student
):
    return download_asset(
        request, session, jobs.job_for(session, account.id, job_id, profile_id), asset_id
    )


@router.get("/api/v1/student/import-template.csv")
def sample_template(account: Student):
    return Response(
        "Question,Option A,Option B,Option C,Option D,Correct answer,Explanation,Subject,Chapter,Topic,Difficulty\r\nWhat is 2 + 2?,3,4,5,6,B,Add two and two.,Mathematics,Arithmetic,Addition,1\r\n",
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="questraa-question-template.csv"'},
    )


@router.get("/api/v1/student/profiles/{profile_id}/resources")
def resources(
    profile_id: UUID,
    session: DB,
    account: Student,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
):
    from backend.app.services.learning_resources import list_resources
    return list_resources(session, account.id, profile_id=profile_id, offset=offset, limit=limit)


@router.post(MOBILE, status_code=201)
async def create_mobile_import(
    token: str,
    request: Request,
    session: DB,
    files: list[UploadFile] = File(default=[]),
    answer_keys: list[UploadFile] = File(default=[]),
    mapping: str = Form(default="{}"),
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    row = mobile_context(request, session, token)
    return await new_import(
        request,
        session,
        row.student_account_id,
        row.study_profile_id,
        idempotency_key,
        files,
        answer_keys,
        mapping,
        row.id,
    )


@router.get(MOBILE)
def list_mobile_imports(
    token: str,
    request: Request,
    session: DB,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
):
    row = mobile_context(request, session, token)
    return import_summaries(
        session, row.student_account_id, row.study_profile_id, offset, limit, row.id
    )


def mobile_job(request, session, token, job_id):
    row = mobile_context(request, session, token)
    job = jobs.job_for(session, row.student_account_id, job_id, row.study_profile_id, row.id)
    return row, job


@router.get(MOBILE + "/{job_id}")
def read_mobile_import(token: str, job_id: UUID, request: Request, session: DB):
    _, job = mobile_job(request, session, token, job_id)
    return jobs.view(session, job)


@router.put(MOBILE + "/{job_id}")
def save_mobile_import(token: str, job_id: UUID, body: SaveInput, request: Request, session: DB):
    _, job = mobile_job(request, session, token, job_id)
    jobs.update_draft(
        session, job, body.revision, body.draft.model_dump(), request.app.state.clock()
    )
    return jobs.view(session, job)


@router.post(MOBILE + "/{job_id}/publish")
def publish_mobile_import(
    token: str, job_id: UUID, body: PublishInput, request: Request, session: DB
):
    row, job = mobile_job(request, session, token, job_id)
    result = publish(request, session, job, body)
    if job.result_set_id:
        row.result_set_id, row.status = job.result_set_id, "completed"
        row.completed_at = request.app.state.clock()
        session.commit()
    return result


@router.post(MOBILE + "/{job_id}/retry")
def retry_mobile_import(token: str, job_id: UUID, body: RetryInput, request: Request, session: DB):
    _, job = mobile_job(request, session, token, job_id)
    return retry(session, job, body, request.app.state.clock())


@router.post(MOBILE + "/{job_id}/cancel")
def cancel_mobile_import(token: str, job_id: UUID, request: Request, session: DB):
    _, job = mobile_job(request, session, token, job_id)
    return cancel(session, job, request.app.state.clock())


@router.get(MOBILE + "/{job_id}/assets/{asset_id}")
def mobile_asset(token: str, job_id: UUID, asset_id: UUID, request: Request, session: DB):
    _, job = mobile_job(request, session, token, job_id)
    return download_asset(request, session, job, asset_id)


@router.post(MOBILE + "/{job_id}/practice")
def mobile_practice(token: str, job_id: UUID, request: Request, session: DB):
    from backend.app.api.routes.library import select_content

    row, job = mobile_job(request, session, token, job_id)
    if job.status != "published" or not job.result_set_id:
        raise HTTPException(409, "Publish a validated assessment first")
    profile = jobs.profile_for(session, row.student_account_id, row.study_profile_id)
    selection = select_content(session, profile, job.result_set_id, request.app.state.clock())
    session.commit()
    return {"selection_id": str(selection.id), "status": "in_practice"}


@router.post(MOBILE + "/{job_id}/deliver")
def mobile_deliver(token: str, job_id: UUID, request: Request, session: DB):
    from backend.app.api.routes.library import queue_install, select_content
    from backend.app.db.models import ProfileDeviceLink

    row, job = mobile_job(request, session, token, job_id)
    if job.status != "published" or not job.result_set_id:
        raise HTTPException(409, "Learning resources cannot be sent as Pi tests")
    profile = jobs.profile_for(session, row.student_account_id, row.study_profile_id)
    selection = select_content(session, profile, job.result_set_id, request.app.state.clock())
    link = session.get(ProfileDeviceLink, row.link_id)
    queue_install(session, selection, link, request.app.state.clock())
    row.result_set_id, row.status = job.result_set_id, "syncing_to_device"
    session.commit()
    return {
        "status": "queued",
        "message": "Waiting for device. Ready on Pi requires installation acknowledgement.",
    }


async def attach_image(request, session, job, question_id, file):
    import hashlib
    from uuid import uuid4

    from backend.app.services.document_import import validate_file

    if job.status not in {"needs_review", "failed"}:
        raise HTTPException(409, "Open an editable draft first")
    questions = [dict(q) for q in job.draft["questions"]]
    target = next((q for q in questions if q["id"] == question_id), None)
    if target is None:
        raise HTTPException(404, "Question not found")
    if len(target.get("media_ids", [])) >= 10:
        raise HTTPException(413, "Use at most 10 images for one question")
    existing = jobs.assets_for(session, job)
    if len(existing) >= 20:
        raise HTTPException(413, "Use at most 20 source and attached files per import")
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024 or sum(a.byte_size for a in existing) + len(data) > MAX_BYTES:
        raise HTTPException(413, "Use an image under 5 MB and keep the import under 20 MB")
    try:
        fmt, mime = validate_file(file.filename or "image", data)
    except ImportFailure as error:
        raise HTTPException(422, error.message) from None
    if not mime.startswith("image/"):
        raise HTTPException(415, "Attach a PNG, JPEG or WEBP image")
    asset_id = uuid4()
    key = "source-" + asset_id.hex + "." + fmt
    try:
        request.app.state.storage.put(key, data)
        session.add(
            SourceAsset(
                id=asset_id,
                job_id=job.id,
                owner_account_id=job.owner_account_id,
                original_filename=file.filename,
                mime_type=mime,
                format=fmt,
                byte_size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                storage_key=key,
                position=len(existing),
                role="illustration",
                retention_state="retained",
                created_at=request.app.state.clock(),
            )
        )
        target["media_ids"] = [*target.get("media_ids", []), str(asset_id)]
        target["reviewed"] = False
        job.draft = {**job.draft, "questions": questions}
        job.revision += 1
        job.correction_count += 1
        session.commit()
    except Exception:
        session.rollback()
        try:
            request.app.state.storage.delete(key)
        except Exception:
            pass  # Private orphan requires operator inventory if storage is unavailable.
        raise HTTPException(
            503, "The attached image could not be saved. Your draft is safe."
        ) from None
    return jobs.view(session, job)


@router.post(PREFIX + "/{job_id}/questions/{question_id}/image")
async def attach_student_image(
    profile_id: UUID,
    job_id: UUID,
    question_id: str,
    request: Request,
    session: DB,
    account: Student,
    file: UploadFile = File(...),
):
    return await attach_image(
        request, session, jobs.job_for(session, account.id, job_id, profile_id), question_id, file
    )


@router.post(MOBILE + "/{job_id}/questions/{question_id}/image")
async def attach_mobile_image(
    token: str,
    job_id: UUID,
    question_id: str,
    request: Request,
    session: DB,
    file: UploadFile = File(...),
):
    _, job = mobile_job(request, session, token, job_id)
    return await attach_image(request, session, job, question_id, file)
