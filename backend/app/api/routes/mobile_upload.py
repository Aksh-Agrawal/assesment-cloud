"""QR-based mobile question upload sessions, status polling, and canonical publishing."""

import json
import logging
import secrets
from collections import defaultdict
from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError, ProgrammingError

from backend.app.api.dependencies import AuthenticatedDevice, authenticate_device
from backend.app.api.routes.student import DB
from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import (
    AccountDeviceLink,
    Device,
    LibrarySelection,
    MobileUploadSession,
    ProfileContentDelivery,
    ProfileDeviceLink,
    QuestionPack,
    SavedLibraryItem,
    StudentAccount,
    StudyProfile,
)
from backend.app.services.auth import token_hash
from backend.app.services.pairing import _aware
from backend.app.services.pdf_parser import (
    PdfParseError,
    ScannedPdfError,
    parse_pdf_questions,
)
from shared.validator import PackValidationError, validate_pack_bytes

LOGGER = logging.getLogger("assessment.mobile_upload")

router = APIRouter(tags=["mobile upload"])
DeviceActor = Annotated[AuthenticatedDevice, Depends(authenticate_device)]

# In-memory sliding rate-limiter for session creation and upload validation
_RATE_LIMITS: dict[str, list[float]] = defaultdict(list)
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB max file size


def _check_rate_limit(key: str, max_calls: int, window_seconds: float, now_ts: float):
    calls = _RATE_LIMITS[key]
    cutoff = now_ts - window_seconds
    _RATE_LIMITS[key] = [t for t in calls if t > cutoff]
    if len(_RATE_LIMITS[key]) >= max_calls:
        raise HTTPException(429, "Too many requests. Please wait a moment.")
    _RATE_LIMITS[key].append(now_ts)


class CreateSessionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_profile_id: str = Field(min_length=1, max_length=255)


class CandidateOption(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=1)
    text: str = Field(min_length=1, max_length=1000)


class QuestionInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str | None = None
    question_text: str = Field(min_length=1, max_length=4000)
    options: list[CandidateOption] = Field(min_length=4, max_length=4)
    correct_key: str = Field(pattern=r"^[A-Da-d]$")
    explanation: str | None = Field(default="", max_length=4000)


class PublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    subject: str = Field(min_length=1, max_length=64)
    chapter: str = Field(min_length=1, max_length=200)
    questions: list[QuestionInput] = Field(min_length=1, max_length=500)
    add_to_practice: bool = True


class ManualQuestionsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    subject: str = Field(default="General Practice", max_length=64)
    chapter: str = Field(default="Quick Add Practice", max_length=200)
    questions: list[QuestionInput] = Field(min_length=1, max_length=500)


class ResolveCodeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=32)


# ==============================================================================
# Device-facing Endpoints (Authenticated with Pi DeviceCredential)
# ==============================================================================


@router.post("/api/v1/mobile-upload-sessions", status_code=201)
def create_session(
    body: CreateSessionInput,
    request: Request,
    session: DB,
    device: DeviceActor,
):
    now = request.app.state.clock()
    now_ts = now.timestamp()
    _check_rate_limit(f"device_session:{device.database_id}", max_calls=60, window_seconds=60, now_ts=now_ts)

    dev_row = session.get(Device, device.database_id)
    if dev_row is None or dev_row.status != "active":
        raise HTTPException(403, {"code": "DEVICE_NOT_ACTIVE", "message": "Device not active"})

    owner = session.scalar(
        select(AccountDeviceLink).where(
            AccountDeviceLink.device_id == device.database_id,
            AccountDeviceLink.status == "active",
        )
    )
    if owner is None:
        raise HTTPException(
            403,
            {"code": "DEVICE_NOT_LINKED", "message": "Connect this device to your student account first in Account & Devices."},
        )

    account = session.get(StudentAccount, owner.account_id)
    if account is None or account.status != "active":
        raise HTTPException(
            403,
            {"code": "DEVICE_NOT_LINKED", "message": "Connect this device to your student account first in Account & Devices."},
        )

    link = None
    profile = None

    if body.local_profile_id:
        # 1. Direct active link lookup using local_profile_id
        link = session.scalar(
            select(ProfileDeviceLink).where(
                ProfileDeviceLink.device_id == device.database_id,
                ProfileDeviceLink.local_profile_id == body.local_profile_id,
                ProfileDeviceLink.student_account_id == owner.account_id,
                ProfileDeviceLink.status == "active",
                ProfileDeviceLink.revoked_at.is_(None),
            )
        )
        if link:
            profile = session.scalar(
                select(StudyProfile).where(
                    StudyProfile.id == link.study_profile_id,
                    StudyProfile.account_id == owner.account_id,
                )
            )
            if profile is None or profile.status != "active":
                raise HTTPException(
                    404,
                    {"code": "PROFILE_NOT_ACTIVE", "message": "Study profile is archived or inactive."},
                )
        else:
            # 2. Check if local_profile_id is a UUID or "cloud-<UUID>"
            candidate_str = body.local_profile_id
            if candidate_str.startswith("cloud-"):
                candidate_str = candidate_str[6:]
            target_uuid = None
            try:
                target_uuid = UUID(candidate_str)
            except (ValueError, TypeError, AttributeError):
                pass

            if target_uuid:
                candidate_profile = session.scalar(
                    select(StudyProfile).where(
                        StudyProfile.id == target_uuid,
                        StudyProfile.account_id == owner.account_id,
                    )
                )
                if candidate_profile:
                    if candidate_profile.status != "active":
                        raise HTTPException(
                            404,
                            {"code": "PROFILE_NOT_ACTIVE", "message": "Study profile is archived or inactive."},
                        )
                    # Find active profile-device link for this active profile
                    link = session.scalar(
                        select(ProfileDeviceLink).where(
                            ProfileDeviceLink.device_id == device.database_id,
                            ProfileDeviceLink.student_account_id == owner.account_id,
                            ProfileDeviceLink.study_profile_id == candidate_profile.id,
                            ProfileDeviceLink.status == "active",
                            ProfileDeviceLink.revoked_at.is_(None),
                        )
                    )
                    if link:
                        profile = candidate_profile

            # 3. Check historical mapping on this device (e.g. stale legacy local_profile_id)
            if link is None:
                historical = session.scalar(
                    select(ProfileDeviceLink)
                    .where(
                        ProfileDeviceLink.device_id == device.database_id,
                        ProfileDeviceLink.student_account_id == owner.account_id,
                        ProfileDeviceLink.local_profile_id == body.local_profile_id,
                    )
                    .order_by(ProfileDeviceLink.created_at.desc())
                )
                if historical:
                    candidate_profile = session.scalar(
                        select(StudyProfile).where(
                            StudyProfile.id == historical.study_profile_id,
                            StudyProfile.account_id == owner.account_id,
                        )
                    )
                    if candidate_profile:
                        if candidate_profile.status != "active":
                            raise HTTPException(
                                404,
                                {"code": "PROFILE_NOT_ACTIVE", "message": "Study profile is archived or inactive."},
                            )
                        # Reconcile to canonical active link for that study profile
                        active_link = session.scalar(
                            select(ProfileDeviceLink).where(
                                ProfileDeviceLink.device_id == device.database_id,
                                ProfileDeviceLink.student_account_id == owner.account_id,
                                ProfileDeviceLink.study_profile_id == candidate_profile.id,
                                ProfileDeviceLink.status == "active",
                                ProfileDeviceLink.revoked_at.is_(None),
                            )
                        )
                        if active_link:
                            link = active_link
                            profile = candidate_profile

    else:
        # If no local_profile_id provided, resolve if there is a single active profile link
        active_links = session.scalars(
            select(ProfileDeviceLink)
            .join(StudyProfile, StudyProfile.id == ProfileDeviceLink.study_profile_id)
            .where(
                ProfileDeviceLink.device_id == device.database_id,
                ProfileDeviceLink.student_account_id == owner.account_id,
                ProfileDeviceLink.status == "active",
                ProfileDeviceLink.revoked_at.is_(None),
                StudyProfile.status == "active",
            )
        ).all()
        if len(active_links) == 1:
            link = active_links[0]
            profile = session.scalar(
                select(StudyProfile).where(
                    StudyProfile.id == link.study_profile_id,
                    StudyProfile.account_id == owner.account_id,
                    StudyProfile.status == "active",
                )
            )
        elif len(active_links) > 1:
            raise HTTPException(
                400,
                {
                    "code": "PROFILE_NOT_LINKED",
                    "message": "Multiple active profiles exist for this device. Please specify an active profile.",
                },
            )

    if link is None or profile is None:
        raise HTTPException(
            404,
            {
                "code": "PROFILE_NOT_LINKED",
                "message": "Current study profile is not linked to this device. Please link this profile in Account & Devices.",
            },
        )

    try:
        # Supersede older pending sessions for this device and profile
        session.execute(
            update(MobileUploadSession)
            .where(
                MobileUploadSession.device_id == device.database_id,
                MobileUploadSession.study_profile_id == profile.id,
                MobileUploadSession.status.in_(
                    ["creating", "waiting_for_phone", "phone_connected", "uploading", "processing", "needs_review"]
                ),
            )
            .values(status="cancelled", completed_at=now)
        )

        raw_token = secrets.token_urlsafe(32)
        t_hash = token_hash(request, "mobile-upload:" + raw_token)

        short_code_raw = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        short_code = f"{short_code_raw[:4]}-{short_code_raw[4:]}"
        c_hash = token_hash(request, "mobile-code:" + short_code_raw)

        expires_at = now + timedelta(seconds=600)  # 10 minutes

        row = MobileUploadSession(
            id=uuid4(),
            token_hash=t_hash,
            short_code_hash=c_hash,
            student_account_id=owner.account_id,
            study_profile_id=profile.id,
            device_id=device.database_id,
            link_id=link.id,
            status="waiting_for_phone",
            created_at=now,
            expires_at=expires_at,
        )
        session.add(row)
        session.commit()
    except (ProgrammingError, OperationalError) as err:
        session.rollback()
        LOGGER.error("QR session storage unavailable: %s", err)
        raise HTTPException(
            503,
            {"code": "QR_SESSION_STORAGE_UNAVAILABLE", "message": "QR session storage service is temporarily unavailable."},
        ) from err
    except Exception as err:
        session.rollback()
        LOGGER.error("Failed to create mobile upload session: %s", err)
        raise HTTPException(
            500,
            {"code": "SESSION_CREATE_FAILED", "message": "Failed to create mobile upload session."},
        ) from err

    settings = request.app.state.settings
    frontend_base = (getattr(settings, "public_frontend_url", None) or getattr(settings, "web_origin", None) or "").strip().rstrip("/")
    if not frontend_base:
        if getattr(settings, "environment", "") == "production":
            raise HTTPException(500, {"code": "CONFIG_ERROR", "message": "PUBLIC_FRONTEND_URL is not configured."})
        frontend_base = "http://localhost:3000"
    elif getattr(settings, "environment", "") == "production":
        if frontend_base.startswith("http://localhost") or any(h in frontend_base for h in ("localhost", "127.0.0.1", "0.0.0.0")):
            raise HTTPException(500, {"code": "CONFIG_ERROR", "message": "Production server cannot generate localhost QR URLs."})
    upload_url = f"{frontend_base}/quick-add/{raw_token}"

    return {
        "session_id": str(row.id),
        "token": raw_token,
        "upload_url": upload_url,
        "short_code": short_code,
        "expires_at": _aware(row.expires_at),
        "status": row.status.upper(),
        "profile_name": profile.name,
    }


@router.get("/api/v1/mobile-upload-sessions/{session_id}/status")
def session_status(
    session_id: UUID,
    request: Request,
    session: DB,
    device: DeviceActor,
):
    row = session.get(MobileUploadSession, session_id)
    if row is None or row.device_id != device.database_id:
        raise HTTPException(404, {"code": "SESSION_NOT_FOUND", "message": "Session not found"})
    _require_session_profile_authorization(session, row, request)

    now = request.app.state.clock()
    if _aware(row.expires_at) <= now and row.status in [
        "creating",
        "waiting_for_phone",
        "phone_connected",
        "uploading",
        "processing",
        "needs_review",
    ]:
        row.status = "expired"
        session.commit()

    # If syncing to device, check if installed
    if row.status == "syncing_to_device" and row.result_set_id:
        delivery = session.scalar(
            select(ProfileContentDelivery)
            .join(LibrarySelection, LibrarySelection.id == ProfileContentDelivery.selection_id)
            .where(
                LibrarySelection.set_id == row.result_set_id,
                ProfileContentDelivery.link_id == row.link_id,
                ProfileContentDelivery.status == "installed",
            )
        )
        if delivery is not None:
            row.status = "ready"
            session.commit()

    pack_title = None
    question_count = None
    if row.result_set_id:
        p = session.scalar(
            select(QuestionPack)
            .where(QuestionPack.set_id == row.result_set_id)
            .order_by(QuestionPack.version.desc())
            .limit(1)
        )
        if p:
            pack_title = p.title
            question_count = p.question_count

    # Universal imports persist independently; project their latest state into
    # the existing device protocol without granting the QR token broader access.
    display_status, error_code, error_message = row.status.upper(), row.error_code, row.error_message
    if row.status not in {"expired", "cancelled", "syncing_to_device", "ready", "completed"}:
        from backend.app.db.models import ContentImportJob

        job = session.scalar(select(ContentImportJob).where(
            ContentImportJob.mobile_session_id == row.id,
            ContentImportJob.owner_account_id == row.student_account_id,
            ContentImportJob.study_profile_id == row.study_profile_id,
        ).order_by(ContentImportJob.created_at.desc(), ContentImportJob.id.desc()).limit(1))
        if job:
            display_status = {"queued": "PROCESSING", "processing": "PROCESSING",
                              "needs_review": "NEEDS_REVIEW", "failed": "FAILED",
                              "cancelled": "CANCELLED", "resource": "COMPLETED",
                              "published": "COMPLETED"}[job.status]
            question_count = len(job.draft.get("questions", []))
            error_code, error_message = job.error_code, job.error_message

    return {
        "session_id": str(row.id),
        "status": display_status,
        "expires_at": _aware(row.expires_at),
        "result_set_id": row.result_set_id,
        "pack_title": pack_title,
        "question_count": question_count,
        "error_code": error_code,
        "error_message": error_message,
    }


@router.post("/api/v1/mobile-upload-sessions/{session_id}/cancel")
def cancel_session(
    session_id: UUID,
    request: Request,
    session: DB,
    device: DeviceActor,
):
    row = session.get(MobileUploadSession, session_id)
    if row is None or row.device_id != device.database_id:
        raise HTTPException(404, {"code": "SESSION_NOT_FOUND", "message": "Session not found"})
    _require_session_profile_authorization(session, row, request)

    if row.status not in ["completed", "syncing_to_device", "ready"]:
        row.status = "cancelled"
        row.completed_at = request.app.state.clock()
        session.commit()

    return {"status": row.status.upper()}


# ==============================================================================
# Mobile Browser Endpoints (Capability Token Authorization)
# ==============================================================================


@router.get("/api/v1/mobile-upload/sample-json")
def download_sample_json():
    """Download a canonical, minimal 3-question assessment pack conforming to schemas/pack.schema.json."""
    from fastapi.responses import Response

    sample_content = {
        "schema_version": 1,
        "content_status": "development_fixture",
        "content_notice": "Sample/testing content only. Not reviewed or licensed for production educational use.",
        "set": {
            "id": "sample-biology-cell-practice-01",
            "version": 1,
            "title": "Cell Practice — Sample Question Pack",
            "subject": "Biology",
            "chapter": "Cell: The Unit of Life",
            "marking": {
                "correct": 4,
                "wrong": -1,
                "skip": 0
            }
        },
        "questions": [
            {
                "id": "sample-bio-q0001",
                "position": 1,
                "topic": "Cell Theory",
                "difficulty": 1,
                "question_text": "Which statement is part of classical cell theory?",
                "options": [
                    { "key": "A", "text": "All living organisms are composed of one or more cells" },
                    { "key": "B", "text": "Every cell contains a cell wall" },
                    { "key": "C", "text": "Viruses are made of cells" },
                    { "key": "D", "text": "All cells contain chloroplasts" }
                ],
                "correct_key": "A",
                "explanation": "Classical cell theory states that organisms are composed of cells and that the cell is the basic unit of life.",
                "media_ref": None
            },
            {
                "id": "sample-bio-q0002",
                "position": 2,
                "topic": "Cell Organelles",
                "difficulty": 1,
                "question_text": "Which organelle is the main site of aerobic ATP production in a eukaryotic cell?",
                "options": [
                    { "key": "A", "text": "Golgi apparatus" },
                    { "key": "B", "text": "Mitochondrion" },
                    { "key": "C", "text": "Lysosome" },
                    { "key": "D", "text": "Nucleolus" }
                ],
                "correct_key": "B",
                "explanation": "Oxidative phosphorylation occurs on the inner mitochondrial membrane.",
                "media_ref": None
            },
            {
                "id": "sample-bio-q0003",
                "position": 3,
                "topic": "Ribosomes",
                "difficulty": 1,
                "question_text": "What is the primary function of ribosomes?",
                "options": [
                    { "key": "A", "text": "Lipid storage" },
                    { "key": "B", "text": "DNA replication" },
                    { "key": "C", "text": "Protein synthesis" },
                    { "key": "D", "text": "ATP storage" }
                ],
                "correct_key": "C",
                "explanation": "Ribosomes translate messenger RNA to form polypeptides.",
                "media_ref": None
            }
        ]
    }
    data_bytes = json.dumps(sample_content, indent=2, ensure_ascii=False).encode("utf-8")
    validate_pack_bytes(data_bytes)

    return Response(
        content=data_bytes,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="sample_question_pack.json"',
            "Cache-Control": "public, max-age=3600",
        },
    )


def _get_active_session_by_token(request: Request, session: DB, token: str) -> MobileUploadSession:
    t_hash = token_hash(request, "mobile-upload:" + token)
    row = session.scalar(select(MobileUploadSession).where(MobileUploadSession.token_hash == t_hash))
    if row is None:
        raise HTTPException(404, {"code": "INVALID_TOKEN", "message": "Invalid or unknown upload session."})

    _require_session_profile_authorization(session, row, request)

    now = request.app.state.clock()
    if _aware(row.expires_at) <= now:
        if row.status not in ["completed", "syncing_to_device", "ready"]:
            row.status = "expired"
            session.commit()
        raise HTTPException(410, {"code": "SESSION_EXPIRED", "message": "This upload link has expired. Generate a new QR from your Assessment Device."})

    if row.status == "cancelled":
        raise HTTPException(410, {"code": "SESSION_CANCELLED", "message": "This session was cancelled on the device."})

    return row


def _require_session_profile_authorization(session: DB, row: MobileUploadSession, request: Request):
    """Recheck the original device/profile grant for every QR capability use."""
    authorized = session.scalar(
        select(ProfileDeviceLink.id)
        .join(StudyProfile, StudyProfile.id == ProfileDeviceLink.study_profile_id)
        .join(StudentAccount, StudentAccount.id == StudyProfile.account_id)
        .join(Device, Device.id == ProfileDeviceLink.device_id)
        .join(AccountDeviceLink, AccountDeviceLink.device_id == Device.id)
        .where(
            ProfileDeviceLink.id == row.link_id,
            ProfileDeviceLink.device_id == row.device_id,
            ProfileDeviceLink.study_profile_id == row.study_profile_id,
            ProfileDeviceLink.student_account_id == row.student_account_id,
            ProfileDeviceLink.status == "active",
            ProfileDeviceLink.revoked_at.is_(None),
            StudyProfile.status == "active",
            StudentAccount.status == "active",
            Device.status == "active",
            AccountDeviceLink.account_id == row.student_account_id,
            AccountDeviceLink.status == "active",
        )
    )
    if authorized is None:
        if row.status not in {"cancelled", "expired"}:
            row.status = "cancelled"
            row.completed_at = request.app.state.clock()
            session.commit()
        raise HTTPException(410, {
            "code": "SESSION_AUTHORIZATION_REVOKED",
            "message": "The linked profile is no longer available. Start a new upload session from the device.",
        })


@router.get("/api/v1/mobile-upload/{token}")
def get_mobile_context(token: str, request: Request, session: DB):
    _check_rate_limit(f"token_val:{token[:16]}", max_calls=30, window_seconds=60, now_ts=request.app.state.clock().timestamp())
    row = _get_active_session_by_token(request, session, token)
    now = request.app.state.clock()

    if row.status == "waiting_for_phone":
        row.status = "phone_connected"
        row.phone_connected_at = now
        session.commit()

    account = session.get(StudentAccount, row.student_account_id)
    profile = session.get(StudyProfile, row.study_profile_id)

    default_meta = row.metadata_suggestion or {
        "title": f"{profile.name} Practice" if profile else "Quick Add Questions",
        "subject": "General Practice",
        "chapter": "Imported Questions",
    }

    return {
        "status": row.status.upper(),
        "student_name": account.display_name if account else "Student",
        "profile_name": profile.name if profile else "Study Profile",
        "exam_context": profile.exam_context if profile else "",
        "expires_at": _aware(row.expires_at),
        "candidate_questions": row.candidate_questions or [],
        "metadata_suggestion": default_meta,
        "result_set_id": row.result_set_id,
        "error_code": row.error_code,
        "error_message": row.error_message,
    }


@router.post("/api/v1/mobile-upload/{token}/upload")
async def upload_file(
    token: str,
    request: Request,
    session: DB,
    file: UploadFile = File(...),
):
    row = _get_active_session_by_token(request, session, token)
    now = request.app.state.clock()

    if row.status in ["syncing_to_device", "ready", "completed"]:
        raise HTTPException(409, {"code": "ALREADY_COMPLETED", "message": "Questions already added."})

    content_bytes = await file.read()
    if len(content_bytes) > MAX_FILE_BYTES:
        raise HTTPException(413, {"code": "FILE_TOO_LARGE", "message": "Uploaded file exceeds 20 MB limit."})

    filename = file.filename or "upload"
    # Basic server-side MIME / signature validation
    is_pdf = content_bytes.startswith(b"%PDF-") or filename.lower().endswith(".pdf")
    is_json = filename.lower().endswith(".json")

    if not is_pdf and not is_json:
        raise HTTPException(
            415,
            {"code": "UNSUPPORTED_MEDIA_TYPE", "message": "Upload a PDF document or a JSON question set."},
        )

    # Store file in storage backend under temporary mobile namespace
    storage_key = f"mobile-imports-{row.id.hex[:12]}.bin"
    try:
        request.app.state.storage.put(storage_key, content_bytes)
    except Exception:
        raise HTTPException(503, {"code": "SOURCE_STORAGE_FAILED", "message": "Your original file could not be saved. Please retry."}) from None

    row.status = "processing"
    row.uploaded_at = now
    row.processing_started_at = now
    row.source_filename = filename
    row.source_file_path = storage_key
    session.commit()

    if is_pdf:
        try:
            parsed = parse_pdf_questions(content_bytes, fallback_title=filename)
        except ScannedPdfError as err:
            row.status = "failed"
            row.error_code = "SCANNED_PDF_NO_OCR"
            row.error_message = str(err)
            session.commit()
            raise HTTPException(422, {"code": "SCANNED_PDF_NO_OCR", "message": str(err)}) from None
        except PdfParseError as err:
            row.status = "failed"
            row.error_code = "PDF_PARSE_FAILED"
            row.error_message = str(err)
            session.commit()
            raise HTTPException(422, {"code": "PDF_PARSE_FAILED", "message": str(err)}) from None

        candidates = parsed["candidate_questions"]
        if not candidates:
            row.status = "failed"
            row.error_code = "ZERO_QUESTIONS_DETECTED"
            row.error_message = "No multiple-choice questions with 4 options could be detected in this PDF."
            session.commit()
            raise HTTPException(
                422,
                {"code": "ZERO_QUESTIONS_DETECTED", "message": row.error_message},
            )

        row.candidate_questions = candidates
        row.metadata_suggestion = parsed["metadata"]
        row.status = "needs_review"
        session.commit()

        return {
            "status": "NEEDS_REVIEW",
            "candidate_questions": candidates,
            "metadata_suggestion": parsed["metadata"],
            "warnings": parsed["warnings"],
        }

    else:
        # JSON upload: validate syntax first
        try:
            raw_text = content_bytes.decode("utf-8")
            parsed_data = json.loads(raw_text)
        except UnicodeDecodeError:
            row.status = "failed"
            row.error_code = "JSON_INVALID"
            row.error_message = "File is not valid UTF-8 text."
            session.commit()
            raise HTTPException(422, {"code": "JSON_INVALID", "message": "File is not valid UTF-8 text."})
        except json.JSONDecodeError as err:
            row.status = "failed"
            row.error_code = "JSON_INVALID"
            row.error_message = f"We couldn't read this JSON file. Check that the file contains valid JSON and try again. (Syntax error at line {err.lineno}, column {err.colno})"
            session.commit()
            raise HTTPException(422, {"code": "JSON_INVALID", "message": row.error_message})
        except Exception:
            row.status = "failed"
            row.error_code = "JSON_INVALID"
            row.error_message = "We couldn't read this JSON file. Check that the file contains valid JSON and try again."
            session.commit()
            raise HTTPException(422, {"code": "JSON_INVALID", "message": row.error_message})

        if not isinstance(parsed_data, dict):
            row.status = "failed"
            row.error_code = "PACK_SCHEMA_INVALID"
            row.error_message = "Question pack must be a JSON object."
            session.commit()
            raise HTTPException(422, {"code": "PACK_SCHEMA_INVALID", "message": "Question pack must be a JSON object."})

        # Run canonical pack validator on exact uploaded bytes
        try:
            validated = validate_pack_bytes(content_bytes)
        except PackValidationError as err:
            row.status = "failed"
            row.error_code = "PACK_SCHEMA_INVALID"
            formatted_issues = [f"• {i.path}: {i.message}" if i.path != "$" else f"• {i.message}" for i in err.issues]
            bullet_summary = "\n".join(formatted_issues)
            row.error_message = f"This question pack needs a few fixes:\n{bullet_summary}"
            session.commit()
            raise HTTPException(
                422,
                {
                    "code": "PACK_SCHEMA_INVALID",
                    "message": "This question pack needs a few fixes:",
                    "errors": [
                        {"code": i.code.value if hasattr(i.code, "value") else str(i.code), "path": i.path, "message": i.message}
                        for i in err.issues
                    ],
                    "formatted_errors": formatted_issues,
                },
            ) from None

        qset = validated.question_set
        cands = [
            {
                "id": q.id,
                "position": q.position,
                "question_text": q.question_text,
                "options": [{"key": opt.key, "text": opt.text} for opt in q.options],
                "correct_key": q.correct_key,
                "explanation": q.explanation or "",
                "needs_answer": False,
                "confidence": "high",
                "topic": q.topic or qset.chapter,
                "difficulty": q.difficulty or 1,
            }
            for q in qset.questions
        ]
        meta = {
            "title": qset.title,
            "subject": qset.subject,
            "chapter": qset.chapter,
            "question_count": len(cands),
            "pack_id": qset.id,
            "version": qset.version,
            "sha256": validated.sha256,
            "format": "json_pack",
        }

        row.candidate_questions = cands
        row.metadata_suggestion = meta
        row.status = "needs_review"
        session.commit()

        return {
            "status": "NEEDS_REVIEW",
            "format": "json_pack",
            "candidate_questions": cands,
            "metadata_suggestion": meta,
            "is_valid_pack": True,
            "summary": {
                "title": qset.title,
                "subject": qset.subject,
                "chapter": qset.chapter,
                "question_count": len(cands),
                "schema_version": validated.schema_version,
                "sha256": validated.sha256,
            },
            "warnings": [],
        }


@router.post("/api/v1/mobile-upload/{token}/manual")
def submit_manual_questions(
    token: str,
    body: ManualQuestionsInput,
    request: Request,
    session: DB,
):
    row = _get_active_session_by_token(request, session, token)
    if row.status in ["syncing_to_device", "ready", "completed"]:
        raise HTTPException(409, {"code": "ALREADY_COMPLETED", "message": "Questions already added."})

    cands = []
    for idx, q in enumerate(body.questions):
        cands.append(
            {
                "id": q.id or f"q-{idx + 1}-{uuid4().hex[:6]}",
                "position": idx + 1,
                "question_text": q.question_text.strip(),
                "options": [{"key": opt.key.upper(), "text": opt.text.strip()} for opt in q.options],
                "correct_key": q.correct_key.upper(),
                "explanation": q.explanation.strip() if q.explanation else "",
                "needs_answer": False,
                "confidence": "high",
            }
        )

    meta = {
        "title": body.title.strip(),
        "subject": body.subject.strip(),
        "chapter": body.chapter.strip(),
        "question_count": len(cands),
    }

    row.candidate_questions = cands
    row.metadata_suggestion = meta
    row.status = "needs_review"
    session.commit()

    return {"status": "NEEDS_REVIEW", "candidate_questions": cands, "metadata_suggestion": meta}


@router.post("/api/v1/mobile-upload/{token}/publish")
def publish_reviewed_questions(
    token: str,
    body: PublishInput,
    request: Request,
    session: DB,
):
    row = _get_active_session_by_token(request, session, token)
    now = request.app.state.clock()

    # Idempotency check: if already completed, return existing set
    if row.status in ["syncing_to_device", "ready", "completed"] and row.result_set_id:
        p = session.scalar(
            select(QuestionPack).where(QuestionPack.set_id == row.result_set_id).order_by(QuestionPack.version.desc()).limit(1)
        )
        if p:
            return {
                "status": row.status.upper(),
                "set_id": p.set_id,
                "title": p.title,
                "question_count": p.question_count,
                "already_published": True,
            }

    # Verify answers for all candidate questions
    for idx, q in enumerate(body.questions):
        if not q.correct_key or q.correct_key.upper() not in ("A", "B", "C", "D"):
            raise HTTPException(
                422,
                {"code": "MISSING_CORRECT_ANSWER", "message": f"Question {idx + 1} requires a valid correct answer (A, B, C, or D)."},
            )

    set_id = "student-" + uuid4().hex
    raw_pack_content = {
        "schema_version": 1,
        "set": {
            "id": set_id,
            "version": 1,
            "title": body.title.strip(),
            "subject": body.subject.strip(),
            "chapter": body.chapter.strip(),
            "marking": {"correct": 4, "wrong": -1, "skip": 0},
        },
        "questions": [
            {
                "id": f"q-{idx + 1}-{uuid4().hex[:8]}",
                "position": idx + 1,
                "question_text": q.question_text.strip(),
                "options": [{"key": opt.key.upper(), "text": opt.text.strip()} for opt in q.options],
                "correct_key": q.correct_key.upper(),
                "explanation": q.explanation.strip() if q.explanation else "",
                "topic": body.chapter.strip(),
                "difficulty": 1,
                "media_ref": None,
            }
            for idx, q in enumerate(body.questions)
        ],
    }

    # Canonical validation
    pack_bytes = json.dumps(raw_pack_content, ensure_ascii=False, allow_nan=False).encode("utf-8")
    try:
        validate_pack_bytes(pack_bytes)
    except PackValidationError as err:
        raise HTTPException(
            422,
            {
                "message": "Invalid question set",
                "errors": [{"code": i.code, "path": i.path, "message": i.message} for i in err.issues],
            },
        ) from None

    # Canonical save through uploads.save_pack
    pack = save_pack(
        session,
        request.app.state.storage,
        raw_pack_content,
        now,
        owner_id=row.student_account_id,
    )

    # 1. Automatically add to "My Library" (saved_library_items)
    saved_item = session.get(SavedLibraryItem, (row.student_account_id, pack.set_id))
    if saved_item is None:
        session.add(
            SavedLibraryItem(
                account_id=row.student_account_id,
                set_id=pack.set_id,
                status="saved",
                created_at=now,
                updated_at=now,
            )
        )
    else:
        saved_item.status = "saved"
        saved_item.updated_at = now

    # 2. Add to Practice for the session's StudyProfile and queue delivery for the Pi
    if body.add_to_practice:
        selection = session.scalar(
            select(LibrarySelection)
            .where(
                LibrarySelection.study_profile_id == row.study_profile_id,
                LibrarySelection.student_account_id == row.student_account_id,
                LibrarySelection.set_id == pack.set_id,
            )
            .with_for_update()
        )
        if selection is None:
            selection = LibrarySelection(
                id=uuid4(),
                student_account_id=row.student_account_id,
                study_profile_id=row.study_profile_id,
                set_id=pack.set_id,
                version_policy="latest_available",
                status="active",
                created_at=now,
                updated_at=now,
            )
            session.add(selection)
            session.flush()
        else:
            selection.status = "active"
            selection.updated_at = now

        delivery = session.scalar(
            select(ProfileContentDelivery)
            .where(
                ProfileContentDelivery.selection_id == selection.id,
                ProfileContentDelivery.link_id == row.link_id,
            )
            .with_for_update()
        )
        if delivery is None:
            delivery = ProfileContentDelivery(
                id=uuid4(),
                selection_id=selection.id,
                link_id=row.link_id,
                status="queued",
                operation="install",
                revision=1,
                created_at=now,
                updated_at=now,
            )
            session.add(delivery)
        else:
            delivery.operation = "install"
            delivery.status = "queued"
            delivery.revision += 1
            delivery.error_code = None
            delivery.acknowledged_pack_id = None
            delivery.updated_at = now

    # Mark session as syncing_to_device (completed from phone perspective)
    row.status = "syncing_to_device"
    row.result_set_id = pack.set_id
    row.completed_at = now
    row.consumed_at = now
    session.commit()

    return {
        "status": "SYNCING_TO_DEVICE",
        "set_id": pack.set_id,
        "title": pack.title,
        "question_count": pack.question_count,
        "already_published": False,
    }


@router.post("/api/v1/mobile-upload/resolve-code")
def resolve_code(body: ResolveCodeInput, request: Request, session: DB):
    # The short code is only a fallback to exchange a 40-bit display code for
    # the high-entropy capability token. Rate-limit by the direct peer address;
    # do not trust user-supplied forwarded headers here.
    peer = request.client.host if request.client else "unknown"
    _check_rate_limit(
        f"resolve_code_ip:{peer}", max_calls=30, window_seconds=60,
        now_ts=request.app.state.clock().timestamp(),
    )
    cleaned = body.code.replace(" ", "").replace("-", "").strip().upper()
    c_hash = token_hash(request, "mobile-code:" + cleaned)
    row = session.scalar(select(MobileUploadSession).where(MobileUploadSession.short_code_hash == c_hash))
    if row is None:
        raise HTTPException(404, {"code": "CODE_NOT_FOUND", "message": "Code not found or invalid."})

    _require_session_profile_authorization(session, row, request)

    now = request.app.state.clock()
    if _aware(row.expires_at) <= now:
        raise HTTPException(410, {"code": "CODE_EXPIRED", "message": "This code has expired. Generate a new QR on your Assessment Device."})

    # Issue a fresh capability token for this session
    fresh_token = secrets.token_urlsafe(32)
    row.token_hash = token_hash(request, "mobile-upload:" + fresh_token)
    session.commit()

    return {"session_id": str(row.id), "token": fresh_token, "status": row.status.upper()}


