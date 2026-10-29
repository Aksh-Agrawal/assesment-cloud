"""Protected cloud administration API. Teachers can inspect and manage learning content."""

import base64
import hashlib
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError as SchemaValidationError
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.api.dependencies import database_session
from backend.app.db.models import (
    AdminSession,
    AdminUser,
    Assignment,
    Attempt,
    Chapter,
    ContentVersion,
    Device,
    PairingSession,
    QuestionPack,
    QuestionSet,
    SoftwareRelease,
    Subject,
)
from backend.app.services.auth import (
    COOKIE,
    administrator,
    current_user,
    password_hash,
    start_session,
    token_hash,
    verify_password,
)
from backend.app.services.pairing import PairingRejected, _aware, approve_pairing, revoke_device
from shared.validator import PackValidationError, validate_pack_bytes

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
DB = Annotated[Session, Depends(database_session)]
User = Annotated[AdminUser, Depends(current_user)]
Admin = Annotated[AdminUser, Depends(administrator)]


def required(session, model, key):
    row = session.get(model, key)
    if row is None:
        raise HTTPException(404, "Record not found")
    if isinstance(row, (QuestionPack, ContentVersion, QuestionSet)):
        owner = row if isinstance(row, QuestionSet) else session.get(QuestionSet, row.set_id)
        if owner is not None and owner.owner_account_id is not None:
            raise HTTPException(404, "Record not found")
    return row


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, session: DB):
    user = session.scalar(select(AdminUser).where(AdminUser.email == body.email.lower().strip()))
    # Equal-cost dummy hash for unknown users.
    encoded = user.password_hash if user else request.app.state.dummy_password_hash
    if not verify_password(body.password, encoded) or user is None or not user.active:
        raise HTTPException(401, "Invalid email or password")
    token = start_session(request, session, user)
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=request.app.state.settings.environment == "production",
        samesite="lax",
        max_age=43200,
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"id": user.id, "email": user.email, "role": user.role}


@router.get("/auth/me")
def me(user: User):
    return {"id": user.id, "email": user.email, "role": user.role}


@router.post("/auth/logout")
def logout(request: Request, response: Response, session: DB, user: User):
    session.execute(
        delete(AdminSession).where(
            AdminSession.token_hash == token_hash(request, request.cookies.get(COOKIE, ""))
        )
    )
    session.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"status": "signed_out"}


class NewUser(Login):
    role: Literal["admin", "teacher"] = "teacher"


@router.post("/users", status_code=201)
def create_user(body: NewUser, session: DB, user: Admin):
    if session.scalar(select(AdminUser.id).where(AdminUser.email == body.email.lower().strip())):
        raise HTTPException(409, "Email already registered")
    try:
        encoded = password_hash(body.password)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    row = AdminUser(email=body.email.lower().strip(), password_hash=encoded, role=body.role)
    session.add(row)
    session.commit()
    return {"id": row.id, "email": row.email, "role": row.role}


def device_json(row, request):
    return {
        "id": row.id,
        "device_id": str(row.device_id),
        "display_name": row.display_name,
        "status": row.status,
        "paired_at": row.paired_at,
        "last_seen": row.last_seen_at,
        "last_heartbeat": row.last_heartbeat_at,
        "online": row.status == "active"
        and row.last_seen_at is not None
        and _aware(row.last_seen_at)
        > request.app.state.clock() - timedelta(seconds=request.app.state.settings.online_seconds),
        "software_version": row.software_version,
        "installed_pack_count": row.installed_pack_count,
        "pending_attempt_count": row.pending_attempt_count,
        "free_storage_bytes": row.free_storage_bytes,
        "diagnostic_summary": row.diagnostic_summary,
    }


@router.get("/devices")
def devices(request: Request, session: DB, user: Admin):
    return [
        device_json(row, request) for row in session.scalars(select(Device).order_by(Device.id))
    ]


@router.get("/devices/{device_id}")
def device_detail(device_id: int, request: Request, session: DB, user: Admin):
    row = required(session, Device, device_id)
    result = device_json(row, request)
    result["assignments"] = [
        assignment_json(a)
        for a in session.scalars(
            select(Assignment).where(
                (Assignment.device_id == device_id) | Assignment.device_id.is_(None)
            )
        )
    ]
    result["pairing_sessions"] = [
        {"id": p.id, "status": p.status, "expires_at": p.expires_at}
        for p in session.scalars(
            select(PairingSession).where(PairingSession.device_id == device_id)
        )
    ]
    return result


class Code(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/pairing/approve")
def approve(body: Code, request: Request, session: DB, user: Admin):
    try:
        identity = approve_pairing(session, body.code, now=request.app.state.clock())
    except PairingRejected as error:
        raise HTTPException(409, str(error)) from error
    return {"session_id": identity, "status": "approved"}


@router.post("/devices/{device_id}/revoke")
def revoke(device_id: int, request: Request, session: DB, user: Admin):
    row = required(session, Device, device_id)
    revoke_device(session, row.device_id, now=request.app.state.clock())
    return {"status": "revoked"}


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r"\S")


class ChapterBody(BaseModel):
    subject_id: int
    name: str = Field(min_length=1, max_length=200, pattern=r"\S")


@router.get("/content/subjects")
def subjects(session: DB, user: User):
    return [
        {
            "id": s.id,
            "name": s.name,
            "chapters": [
                {"id": c.id, "name": c.name}
                for c in session.scalars(select(Chapter).where(Chapter.subject_id == s.id))
            ],
        }
        for s in session.scalars(select(Subject).order_by(Subject.name))
    ]


@router.post("/content/subjects", status_code=201)
def create_subject(body: Name, session: DB, user: User):
    row = Subject(name=body.name.strip())
    session.add(row)
    session.commit()
    return {"id": row.id, "name": row.name}


@router.post("/content/chapters", status_code=201)
def create_chapter(body: ChapterBody, session: DB, user: User):
    required(session, Subject, body.subject_id)
    row = Chapter(subject_id=body.subject_id, name=body.name.strip())
    session.add(row)
    session.commit()
    return {"id": row.id, "name": row.name}


def version_json(row, session):
    parsed = json.loads(row.data)
    return {
        "id": row.id,
        "set_id": row.set_id,
        "version": row.version,
        "state": row.state,
        "pack_id": row.pack_id,
        "title": parsed["set"]["title"],
        "subject": parsed["set"]["subject"],
        "chapter": parsed["set"]["chapter"],
        "question_count": len(parsed["questions"]),
        "sha256": hashlib.sha256(row.data).hexdigest(),
        "size_bytes": len(row.data),
        "published_at": session.get(QuestionPack, row.pack_id).published_at
        if row.pack_id
        else None,
    }


@router.get("/content")
def content(session: DB, user: User):
    return [
        version_json(row, session)
        for row in session.scalars(select(ContentVersion).join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id).where(QuestionSet.owner_account_id.is_(None)).order_by(ContentVersion.id.desc()))
    ]


async def bounded_body(request: Request, *, limit: int | None = None) -> bytes:
    maximum = limit or request.app.state.settings.max_upload_bytes
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > maximum:
            raise HTTPException(413, "Upload exceeds configured byte limit")
    return bytes(data)


def validate(data: bytes):
    try:
        return validate_pack_bytes(data)
    except PackValidationError as error:
        raise HTTPException(
            422,
            {
                "valid": False,
                "issues": [
                    {"code": i.code, "path": i.path, "message": i.message} for i in error.issues
                ],
            },
        ) from error


@router.post("/content/validate")
async def validation_report(request: Request, user: User):
    data = await bounded_body(request)
    pack = validate(data)
    return {
        "valid": True,
        "sha256": pack.sha256,
        "question_count": len(pack.question_set.questions),
        "issues": [],
    }


@router.post("/content/upload", status_code=201)
async def upload(request: Request, session: DB, user: User):
    data = await bounded_body(request)
    pack = validate(data)
    metadata = pack.question_set
    if session.scalar(
        select(ContentVersion.id).where(
            ContentVersion.set_id == metadata.id, ContentVersion.version == metadata.version
        )
    ) or session.scalar(
        select(QuestionPack.id).where(
            QuestionPack.set_id == metadata.id, QuestionPack.version == metadata.version
        )
    ):
        raise HTTPException(409, "Version exists; upload a new version number")
    subject = session.scalar(select(Subject).where(Subject.name == metadata.subject))
    if subject is None:
        subject = Subject(name=metadata.subject)
        session.add(subject)
        session.flush()
    chapter = session.scalar(
        select(Chapter).where(Chapter.subject_id == subject.id, Chapter.name == metadata.chapter)
    )
    if chapter is None:
        chapter = Chapter(subject_id=subject.id, name=metadata.chapter)
        session.add(chapter)
        session.flush()
    question_set = session.get(QuestionSet, metadata.id)
    if question_set is None:
        question_set = QuestionSet(set_id=metadata.id, chapter_id=chapter.id, title=metadata.title)
        session.add(question_set)
        session.flush()
    elif question_set.owner_account_id is not None:
        raise HTTPException(404, "Content not found")
    elif question_set.chapter_id != chapter.id:
        raise HTTPException(409, "A question set cannot change its subject/chapter")
    row = ContentVersion(
        set_id=metadata.id,
        version=metadata.version,
        state="DRAFT",
        data=data,
        created_at=request.app.state.clock(),
    )
    session.add(row)
    session.commit()
    return version_json(row, session)


@router.get("/content/versions/{version_id}")
def version_detail(version_id: int, session: DB, user: User):
    row = required(session, ContentVersion, version_id)
    return {**version_json(row, session), "pack": json.loads(row.data)}


@router.post("/content/versions/{version_id}/validate")
def validate_version(version_id: int, session: DB, user: User):
    row = required(session, ContentVersion, version_id)
    if row.state != "DRAFT":
        raise HTTPException(409, "Only draft versions can be validated")
    validate(row.data)
    row.state = "VALIDATED"
    session.commit()
    return version_json(row, session)


@router.post("/content/versions/{version_id}/publish")
def publish(version_id: int, request: Request, session: DB, user: User):
    row = session.scalar(
        select(ContentVersion).where(ContentVersion.id == version_id).with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Version not found")
    if row.state != "VALIDATED":
        raise HTTPException(409, "Validate a draft before publication")
    pack = validate(row.data)
    metadata = pack.question_set
    key = f"pack-{pack.sha256}.json"
    # Durable object write precedes database publication. Failed DB commits may leave
    # a harmless unreferenced hash object; never delete an object another commit uses.
    request.app.state.storage.put(key, row.data)
    now = request.app.state.clock()
    published = QuestionPack(
        set_id=metadata.id,
        version=metadata.version,
        title=metadata.title,
        subject=metadata.subject,
        chapter=metadata.chapter,
        schema_version=pack.schema_version,
        question_count=len(metadata.questions),
        sha256=pack.sha256,
        size_bytes=len(row.data),
        storage_path=key,
        is_active=True,
        published_at=now,
        created_at=now,
    )
    session.add(published)
    session.flush()
    row.pack_id = published.id
    row.state = "PUBLISHED"
    session.commit()
    return version_json(row, session)


@router.post("/content/versions/{version_id}/archive")
def archive(version_id: int, session: DB, user: User):
    row = required(session, ContentVersion, version_id)
    if row.state != "PUBLISHED":
        raise HTTPException(409, "Only published versions can be archived")
    row.state = "ARCHIVED"
    required(session, QuestionPack, row.pack_id).is_active = False
    session.commit()
    return version_json(row, session)


def assignment_json(row):
    return {
        "id": row.id,
        "pack_id": row.pack_id,
        "device_id": row.device_id,
        "created_at": row.created_at,
    }


class Assign(BaseModel):
    pack_id: int
    all_devices: bool = False
    device_ids: list[int] = Field(default_factory=list, max_length=1000)


@router.get("/assignments")
def assignments(session: DB, user: Admin):
    return [
        assignment_json(row)
        for row in session.scalars(select(Assignment).order_by(Assignment.id.desc()))
    ]


@router.post("/assignments", status_code=201)
def assign(body: Assign, request: Request, session: DB, user: Admin):
    pack = required(session, QuestionPack, body.pack_id)
    if not pack.is_active:
        raise HTTPException(409, "Only published content can be assigned")
    if (body.all_devices and body.device_ids) or (not body.all_devices and not body.device_ids):
        raise HTTPException(422, "Choose all devices or selected devices")
    targets = [None] if body.all_devices else sorted(set(body.device_ids))
    for target in targets:
        if target is not None:
            required(session, Device, target)
        if (
            session.scalar(
                select(Assignment).where(
                    Assignment.pack_id == body.pack_id, Assignment.device_id == target
                )
            )
            is None
        ):
            session.add(
                Assignment(
                    pack_id=body.pack_id, device_id=target, created_at=request.app.state.clock()
                )
            )
    session.commit()
    return {"status": "assigned", "target_count": len(targets)}


@router.delete("/assignments/{assignment_id}")
def remove_assignment(assignment_id: int, session: DB, user: Admin):
    session.delete(required(session, Assignment, assignment_id))
    session.commit()
    return {"status": "removed"}


def result_json(row, session, *, detail=False):
    counts = Counter(
        "skipped" if r.selected_key is None else "correct" if r.is_correct else "wrong"
        for r in row.responses
    )
    confidence = Counter(r.confidence for r in row.responses if r.confidence)
    pack = session.scalar(
        select(QuestionPack).where(
            QuestionPack.set_id == row.question_set_id,
            QuestionPack.version == row.question_set_version,
        )
    )
    result = {
        "attempt_id": str(row.device_attempt_id),
        "profile": row.profile_id,
        "device_id": row.device_id,
        "set_id": row.question_set_id,
        "version": row.question_set_version,
        "subject": pack.subject if pack else None,
        "title": pack.title if pack else None,
        "score": row.score,
        "accuracy": counts["correct"] / len(row.responses) if row.responses else 0,
        "duration_ms": row.duration_ms,
        "submitted_at": row.created_at,
        "completed_at": row.completed_at,
        "correct": counts["correct"],
        "wrong": counts["wrong"],
        "skipped": counts["skipped"],
        "confidence": dict(confidence),
        "sure_but_wrong": sum(
            r.confidence == "sure" and r.is_correct is False for r in row.responses
        ),
        "guessed_right": sum(
            r.confidence == "guessing" and r.is_correct is True for r in row.responses
        ),
    }
    if detail:
        result["responses"] = [
            {
                "question_id": r.question_id,
                "selected_key": r.selected_key,
                "confidence": r.confidence,
                "is_correct": r.is_correct,
                "response_time_ms": r.response_time_ms,
                "marked_review": r.marked_review,
            }
            for r in row.responses
        ]
    return result


@router.get("/results")
def results(session: DB, user: Admin, offset: int = 0, limit: int = 100):
    rows = session.scalars(
        select(Attempt)
        .options(selectinload(Attempt.responses))
        .order_by(Attempt.created_at.desc())
        .offset(max(0, offset))
        .limit(max(1, min(limit, 500)))
    )
    return [result_json(row, session) for row in rows]


@router.get("/results/{attempt_id}")
def result_detail(attempt_id: UUID, session: DB, user: Admin):
    row = session.scalar(
        select(Attempt)
        .options(selectinload(Attempt.responses))
        .where(Attempt.device_attempt_id == attempt_id)
    )
    if row is None:
        raise HTTPException(404, "Attempt not found")
    return result_json(row, session, detail=True)


@router.get("/dashboard")
def dashboard(request: Request, session: DB, user: Admin):
    rows = list(session.scalars(select(Device)))
    online = sum(device_json(row, request)["online"] for row in rows)
    return {
        "total_devices": len(rows),
        "online_devices": online,
        "offline_devices": len(rows) - online,
        "published_packs": session.scalar(
            select(func.count()).select_from(QuestionPack).where(QuestionPack.is_active.is_(True))
        ),
        "recent_attempts": session.scalar(
            select(func.count())
            .select_from(Attempt)
            .where(Attempt.created_at >= request.app.state.clock() - timedelta(days=7))
        ),
        "pending_attempts": sum(row.pending_attempt_count or 0 for row in rows),
        "devices_needing_attention": sum(
            row.diagnostic_summary in {"DEGRADED", "ACTION_REQUIRED", "ERROR"} for row in rows
        ),
        "sync_information": "Pending/failed counts are device-reported together; unknown before first heartbeat.",
    }


@router.get("/releases")
def releases(session: DB, user: User):
    return [
        {
            "version": r.version,
            "manifest": r.manifest,
            "signature": r.signature,
            "published_at": r.published_at,
        }
        for r in session.scalars(
            select(SoftwareRelease).order_by(SoftwareRelease.published_at.desc())
        )
    ]


class ReleaseBody(BaseModel):
    manifest: dict
    signature: str = Field(max_length=256)
    artifact_base64: str


@router.post("/releases", status_code=201)
async def publish_release(request: Request, session: DB, user: Admin):
    raw = await bounded_body(request)
    try:
        body = ReleaseBody.model_validate_json(raw)
        schema = json.loads(
            (
                Path(__file__).resolve().parents[4] / "schemas" / "update_manifest.schema.json"
            ).read_text()
        )
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(body.manifest)
        manifest = body.manifest
        key_bytes = base64.b64decode(
            json.loads(request.app.state.settings.release_public_keys)[manifest["signing_key_id"]],
            validate=True,
        )
        canonical = json.dumps(
            manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
        Ed25519PublicKey.from_public_bytes(key_bytes).verify(
            base64.b64decode(body.signature, validate=True), canonical
        )
        artifact = base64.b64decode(body.artifact_base64, validate=True)
        if (
            len(artifact) != manifest["artifact"]["size_bytes"]
            or hashlib.sha256(artifact).hexdigest() != manifest["artifact"]["sha256"]
        ):
            raise ValueError("Artifact integrity mismatch")
    except (ValueError, KeyError, InvalidSignature, SchemaValidationError) as error:
        # JSON/schema/crypto errors are deliberately collapsed; no configured key is returned.
        raise HTTPException(422, "Invalid manifest, trusted signature, or artifact") from error
    version = manifest["release"]["version"]
    if session.get(SoftwareRelease, version):
        raise HTTPException(409, "Release versions are immutable")
    key = f"release-{manifest['artifact']['sha256']}.tar.gz"
    request.app.state.storage.put(key, artifact)
    session.add(
        SoftwareRelease(
            version=version,
            manifest=manifest,
            signature=body.signature,
            storage_key=key,
            published_at=request.app.state.clock(),
        )
    )
    session.commit()
    return {"version": version, "status": "published"}


@router.get("/settings")
def settings(request: Request, user: Admin):
    config = request.app.state.settings
    return {
        "environment": config.environment,
        "storage_backend": config.storage_backend,
        "online_threshold_seconds": config.online_seconds,
        "max_upload_bytes": config.max_upload_bytes,
        "role": user.role,
    }
